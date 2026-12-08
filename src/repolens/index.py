"""Python symbol snapshots persisted in SQLite; repository code is never imported."""

import ast
import hashlib
import os
import sqlite3
import stat
from pathlib import Path

from .policy import MAX_FILES, MAX_TOTAL_BYTES, PolicyError, SafeRepo
from .ranking import rank
from .source import source_lines

MAX_INDEX_TEXT_BYTES = 16 * 1024 * 1024
MAX_REFERENCES = 100000


def references(path, source):
    lines = source_lines(source)
    rows = []
    for node in ast.walk(ast.parse(source)):
        name = kind = None
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            name, kind = node.id, "name"
        elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
            name, kind = node.attr, "attribute"
        elif isinstance(node, ast.alias):
            name, kind = node.name.split(".")[-1], "import"
        if name:
            rows.append((path, name, node.lineno, kind, lines[node.lineno - 1][:2000]))
    return rows


def digest(source):
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def extract(path, source):
    tree = ast.parse(source)
    lines = source_lines(source)
    rows = []

    def visit(node, parents=()):
        for child in ast.iter_child_nodes(node):
            scope = parents
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                scope = (*parents, child.name)
                start = min([child.lineno] + [d.lineno for d in child.decorator_list])
                rows.append(
                    (
                        path,
                        ".".join(scope),
                        "class" if isinstance(child, ast.ClassDef) else "function",
                        start,
                        child.end_lineno,
                        "\n".join(lines[start - 1 : child.end_lineno])[:16000],
                    )
                )
            visit(child, scope)

    visit(tree)
    return rows


class RepoIndex:
    def __init__(self, root: Path, database: Path):
        self.repo = SafeRepo(root)
        self.root = self.repo.root
        try:
            database = Path(database).absolute()
            if database.suffix not in {".sqlite", ".sqlite3", ".db"} or any(
                p.is_symlink() for p in (database, *database.parents)
            ):
                raise PolicyError("Use a non-symlink local .sqlite3 database path.")
            database.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            parent_stat = database.parent.stat()
            if parent_stat.st_uid != os.getuid() or parent_stat.st_mode & 0o022:
                raise PolicyError(
                    "Database directory must be owned by you and not writable by other users."
                )
            fd = os.open(database, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
            try:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise PolicyError("Database must be a regular non-hardlinked local file.")
                os.fchmod(fd, 0o600)
            finally:
                os.close(fd)
            self.db = sqlite3.connect(database)
            self.db.row_factory = sqlite3.Row
            self.db.execute("PRAGMA secure_delete=ON")
            with self.db:
                self.db.execute(
                    "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)"
                )
                bound = self.db.execute("SELECT value FROM meta WHERE key='root'").fetchone()
                if bound and bound["value"] != str(self.root):
                    raise PolicyError(
                        "Database belongs to a different root; select a fresh database."
                    )
                self.db.execute("INSERT OR IGNORE INTO meta VALUES ('root', ?)", (str(self.root),))
                self.db.execute(
                    "CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, digest TEXT)"
                )
                self.db.execute(
                    "CREATE TABLE IF NOT EXISTS symbols (path TEXT, symbol TEXT, kind TEXT, start_line INTEGER, end_line INTEGER, text TEXT)"
                )
                self.db.execute(
                    "CREATE TABLE IF NOT EXISTS refs (path TEXT, name TEXT, line INTEGER, kind TEXT, text TEXT)"
                )
                self.db.execute("CREATE INDEX IF NOT EXISTS refs_name ON refs(name)")
        except BaseException:
            if hasattr(self, "db"):
                self.db.close()
            self.repo.__exit__()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()
        self.repo.__exit__()

    def reindex(self):
        count = errors = size = symbol_count = indexed_text = ref_count = 0
        with self.db:
            self.db.execute("DELETE FROM symbols")
            self.db.execute("DELETE FROM files")
            self.db.execute("DELETE FROM refs")
            for relative in self.repo.paths():
                try:
                    source = self.repo.read(relative)
                except PolicyError:
                    continue
                size += len(source.encode("utf-8"))
                if count >= MAX_FILES or size > MAX_TOTAL_BYTES:
                    raise PolicyError("Index budget exceeded; select a smaller repository root.")
                try:
                    rows = extract(relative, source)
                except (SyntaxError, RecursionError, ValueError):
                    errors += 1
                    continue
                symbol_count += len(rows)
                refs = references(relative, source)
                ref_count += len(refs)
                indexed_text += sum(len(r[-1].encode("utf-8")) for r in (*rows, *refs))
                if indexed_text > MAX_INDEX_TEXT_BYTES or ref_count > MAX_REFERENCES:
                    raise PolicyError(
                        "Snapshot text/reference budget exceeded; select a smaller root."
                    )
                if symbol_count > 20000:
                    raise PolicyError("Symbol budget exceeded; select a smaller root.")
                self.db.execute("INSERT INTO files VALUES (?,?)", (relative, digest(source)))
                self.db.executemany("INSERT INTO symbols VALUES (?,?,?,?,?,?)", rows)
                self.db.executemany("INSERT INTO refs VALUES (?,?,?,?,?)", refs)
                count += 1
        return {"files": count, "symbols": symbol_count, "syntax_errors": errors}

    def _live_paths(self):
        live = set()
        for row in self.db.execute("SELECT * FROM files"):
            try:
                if digest(self.repo.read(row["path"])) == row["digest"]:
                    live.add(row["path"])
            except PolicyError:
                pass
        return live

    def symbols(self):
        live = self._live_paths()
        return [
            dict(row)
            for row in self.db.execute(
                "SELECT * FROM symbols ORDER BY path, start_line, end_line DESC"
            )
            if row["path"] in live
        ]

    def search(self, query, limit=5):
        return rank(self.symbols(), query, limit)

    def read_file(self, path, start_line=1, end_line=80):
        if (
            not isinstance(start_line, int)
            or isinstance(start_line, bool)
            or not isinstance(end_line, int)
            or isinstance(end_line, bool)
            or not 1 <= start_line <= end_line
            or end_line - start_line >= 200
        ):
            raise ValueError(
                "Use positive inclusive line numbers and a window of at most 200 lines."
            )
        lines = source_lines(self.repo.read(path), keepends=True)
        if start_line > len(lines):
            raise ValueError("Start line is past end of file.")
        text = "".join(lines[start_line - 1 : end_line])
        return {
            "path": path,
            "start_line": start_line,
            "end_line": min(end_line, len(lines)),
            "text": text[:24000],
            "truncated": len(text) > 24000,
        }

    def find_references(self, name, limit=20):
        import re

        if (
            not isinstance(name, str)
            or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]{0,127}", name)
            or not isinstance(limit, int)
            or isinstance(limit, bool)
            or not 1 <= limit <= 100
        ):
            raise ValueError(
                "Use one ASCII Python identifier (max 128 characters) and limit 1–100."
            )
        live = self._live_paths()
        return [
            dict(row)
            for row in self.db.execute(
                "SELECT * FROM refs WHERE name=? ORDER BY path, line, kind", (name,)
            )
            if row["path"] in live
        ][:limit]
