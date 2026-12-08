"""Fail-closed Python-file access policy, shared by indexing and all tools."""

import os
import re
import stat
from pathlib import Path

from pathspec.patterns.gitignore.spec import GitIgnoreSpecPattern

MAX_FILE_BYTES = 128 * 1024
MAX_FILES = 5000
MAX_TOTAL_BYTES = 16 * 1024 * 1024
MAX_SCAN_ENTRIES = 20000
RUNTIME = {"node_modules", "venv", "build", "dist", "vendor", "__pycache__"}
SECRET_NAME = re.compile(r"(^|[_.-])(secrets?|credentials?|id_rsa|id_ed25519)([_.-]|$)", re.I)
SECRET_CONTENT = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"(?im:(?:\b\w*(?:password|passwd|api_?key|token|secret|private_?key)\w*|[\"\'](?:password|passwd|api_?key|token|secret|private_?key)[\"\'])\s*[:=]\s*[\"\'][^\"\'\n]+)|"
    r"\b(?:AKIA[A-Z0-9]{16}|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,})\b"
)
_PLACEHOLDER = "\x00"


class PolicyError(ValueError):
    """The requested path or content is outside the readable policy."""


class _GitPattern(GitIgnoreSpecPattern):
    """Pinned Git compiler with conservative unsupported-syntax boundaries.

    Git only strips unescaped trailing ASCII spaces, but the pinned compiler
    ``rstrip()``s every Unicode whitespace character. Rewriting the glob (for
    example into a bracket class) can change how an earlier ``[`` parses, so
    instead the pattern is compiled with a NUL placeholder in place of its
    final character and the escaped literal is substituted into the regex.

    Brackets and question marks are unsupported, including escaped literals.
    Git and the compiler can disagree, including on Unicode negated rules.
    """

    __slots__ = ()

    @classmethod
    def pattern_to_regex(cls, pattern):
        if not pattern:
            return super().pattern_to_regex(pattern)
        if ("[" in pattern or "?" in pattern) and not pattern.startswith("#"):
            raise ValueError("Bracket and question mark syntax is unsupported in ignore rules.")
        return cls._compile(pattern)

    @classmethod
    def _compile(cls, pattern):
        if pattern.endswith("\\ ") or not pattern[-1].isspace():
            return super().pattern_to_regex(pattern)
        regex, include = super().pattern_to_regex(pattern[:-1] + _PLACEHOLDER)
        if regex is not None:
            if regex.count(_PLACEHOLDER) != 1:
                raise ValueError("Compiler did not preserve the separator placeholder.")
            regex = regex.replace(_PLACEHOLDER, re.escape(pattern[-1]))
        return regex, include


class SafeRepo:
    def __init__(self, root: Path):
        root = Path(root).absolute()
        if (
            root == Path("/")
            or root == Path.home()
            or ".." in root.parts
            or any(p.is_symlink() for p in (root, *root.parents))
        ):
            raise PolicyError(
                "Select a real project directory, not a home, filesystem root or symlink."
            )
        try:
            self.fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except OSError:
            raise PolicyError("Selected root must be an accessible real directory.") from None
        self.root = root

    def __enter__(self):
        return self

    def __exit__(self, *_):
        os.close(self.fd)

    @staticmethod
    def parts(path: str):
        if (
            not isinstance(path, str)
            or not path
            or len(path) > 1024
            or "\\" in path
            or "\x00" in path
        ):
            raise PolicyError("Use a repository-relative Python path.")
        parts = path.split("/")
        if len(parts) > 64 or any(p in {"", ".", ".."} for p in parts):
            raise PolicyError("Absolute paths, traversal and empty components are denied.")
        return parts

    def _raw(self, parts, limit, *, missing_ok=False):
        fd = os.dup(self.fd)
        try:
            for part in parts[:-1]:
                nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = nxt
            try:
                leaf = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            except FileNotFoundError:
                # Only an absent leaf in this opened parent is an optional policy.
                # Missing/unsafe parents and every other read failure stay closed.
                if missing_ok:
                    return None
                raise
            try:
                before = os.fstat(leaf)
                if (
                    not stat.S_ISREG(before.st_mode)
                    or before.st_nlink != 1
                    or before.st_size > limit
                ):
                    raise PolicyError("Only bounded regular non-hardlinked files are allowed.")
                data = bytearray()
                while len(data) <= limit:
                    block = os.read(leaf, min(65536, limit + 1 - len(data)))
                    if not block:
                        break
                    data.extend(block)
                after = os.fstat(leaf)
                if len(data) > limit or (
                    before.st_size,
                    before.st_mtime_ns,
                    before.st_ctime_ns,
                ) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                    raise PolicyError("File exceeded its bound or changed during reading; retry.")
                return bytes(data)
            finally:
                os.close(leaf)
        except OSError:
            raise PolicyError(
                "File unavailable, symlinked, or outside the selected root."
            ) from None
        finally:
            os.close(fd)

    def _ignored(self, parts):
        rules = []
        for depth in range(len(parts)):
            try:
                raw = self._raw([*parts[:depth], ".gitignore"], 8192, missing_ok=True)
            except PolicyError:
                raise PolicyError("Cannot safely load .gitignore.") from None
            if raw is None:
                raw = b""
            try:
                # Git separates rules at LF (optionally preceded by CR), not at
                # Unicode separators or embedded CR characters in POSIX filenames.
                for line in raw.decode("utf-8").split("\n"):
                    if "\x00" in line:
                        raise ValueError("NUL in ignore rule")
                    line = line.removesuffix("\r")
                    line = line if line.endswith("\\ ") else line.rstrip(" ")
                    directory_only = line.endswith("/")
                    # The compiler keeps a literal final separator itself; the
                    # glob text is never rewritten here.
                    pattern = _GitPattern(line[:-1] if directory_only else line)
                    rules.append((depth, directory_only, pattern))
            except (UnicodeError, ValueError):
                raise PolicyError("Cannot parse .gitignore safely.") from None
            ignored = False
            for base, directory_only, pattern in rules:
                if pattern.include is None or (directory_only and depth == len(parts) - 1):
                    continue
                match = pattern.match_file("/".join(parts[base : depth + 1]))
                # Check the entry itself, not a match inherited from an ancestor.
                # pathspec's pinned compiler marks those ancestor matches with ps_d.
                if match and not match.match.groupdict().get("ps_d"):
                    ignored = pattern.include
            # Git never descends into an excluded parent, even for later negations.
            if ignored:
                return True
        return False

    def read(self, path: str):
        parts = self.parts(path)
        if any(
            p.startswith(".") or p in RUNTIME or SECRET_NAME.search(p) for p in parts
        ) or not parts[-1].endswith(".py"):
            raise PolicyError(
                "Only visible, non-secret Python files outside runtime directories are allowed."
            )
        if self._ignored(parts):
            raise PolicyError("Path is excluded by repository .gitignore rules.")
        raw = self._raw(parts, MAX_FILE_BYTES)
        try:
            text = raw.decode("utf-8")
        except UnicodeError:
            raise PolicyError("Only UTF-8 Python source is supported.") from None
        if "\x00" in text or SECRET_CONTENT.search(text):
            raise PolicyError("Binary or credential-like content is excluded.")
        return text

    def paths(self):
        inspected = 0
        for base, dirs, files in os.walk(self.root, followlinks=False):
            inspected += 1 + len(files)
            if inspected > MAX_SCAN_ENTRIES:
                raise PolicyError("Repository scan limit exceeded; select a smaller root.")
            if len(Path(base).relative_to(self.root).parts) >= 63:
                dirs[:] = []
            dirs[:] = sorted(
                d
                for d in dirs
                if not d.startswith(".")
                and d not in RUNTIME
                and not SECRET_NAME.search(d)
                and not (Path(base) / d).is_symlink()
            )
            for name in sorted(files):
                relative = (Path(base) / name).relative_to(self.root).as_posix()
                try:
                    self.read(relative)
                except PolicyError:
                    continue
                yield relative
