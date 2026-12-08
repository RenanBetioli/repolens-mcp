import itertools
import os
import subprocess

import pytest


def test_empty_directories_also_count_toward_scan_budget(tmp_path, monkeypatch):
    import repolens.policy as module

    for name in ["a", "b", "c"]:
        (tmp_path / name).mkdir()
    monkeypatch.setattr(module, "MAX_SCAN_ENTRIES", 2, raising=False)
    with module.SafeRepo(tmp_path) as repo:
        with pytest.raises(ValueError, match="scan limit"):
            list(repo.paths())


@pytest.mark.parametrize(
    "content",
    [
        'TOKEN = "synthetic-only"\n',
        'SETTINGS = {"password": "synthetic-only"}\n',
        'CLIENT_SECRET = "synthetic-only"\n',
        'PRIVATE = "-----BEGIN PRIVATE KEY-----synthetic-only"\n',
    ],
)
def test_credential_like_literals_are_never_served(tmp_path, content):
    from repolens.policy import PolicyError, SafeRepo

    (tmp_path / "settings.py").write_text(content)
    with SafeRepo(tmp_path) as repo:
        with pytest.raises(PolicyError):
            repo.read("settings.py")


def test_safe_read_is_confined_and_checks_live_policy(tmp_path):
    from repolens.policy import PolicyError, SafeRepo

    root = tmp_path / "repo"
    root.mkdir()
    (root / "ok.py").write_text("def visible():\n    return 1\n")
    (root / "outside.py").write_text("def hidden(): pass\n")
    (root / ".gitignore").write_text("outside.py\nignored/\n")
    (root / ".env").write_text("DUMMY=not-a-real-secret")
    (root / "secret.py").write_text("def hidden(): pass")
    (root / "inline.py").write_text('API_KEY = "synthetic-value-only"')
    (root / "large.py").write_bytes(b"x" * 131073)
    (root / "binary.py").write_bytes(b"\x00bad")
    (root / "link.py").symlink_to(tmp_path / "outside.py")
    (root / "dirlink").symlink_to(tmp_path, target_is_directory=True)
    os.link(root / "ok.py", root / "hard.py")
    (root / "plain.py").write_text("value = 3\n")
    with SafeRepo(root) as repo:
        assert repo.read("plain.py") == "value = 3\n"
        for path in [
            "../escape.py",
            "/etc/passwd",
            "a/../../escape.py",
            ".env",
            "outside.py",
            "secret.py",
            "inline.py",
            "large.py",
            "binary.py",
            "link.py",
            "dirlink/anything.py",
            "hard.py",
            "ok.py",
            "a\\b.py",
        ]:
            with pytest.raises(PolicyError):
                repo.read(path)
        assert list(repo.paths()) == ["plain.py"]
        (root / ".gitignore").write_text("plain.py\n")
        with pytest.raises(PolicyError):
            repo.read("plain.py")


def test_nested_gitignore_and_negation(tmp_path):
    from repolens.policy import PolicyError, SafeRepo

    root = tmp_path / "repo"
    (root / "pkg").mkdir(parents=True)
    (root / ".gitignore").write_text("*.py\n!pkg/\n!pkg/keep.py\n")
    (root / "pkg" / ".gitignore").write_text("local.py\n")
    for name in ["keep.py", "local.py", "gone.py"]:
        (root / "pkg" / name).write_text("value = 1\n")
    with SafeRepo(root) as repo:
        assert list(repo.paths()) == ["pkg/keep.py"]
        with pytest.raises(PolicyError):
            repo.read("pkg/local.py")


def test_root_symlink_and_non_regular_files_fail_closed(tmp_path):
    from repolens.policy import PolicyError, SafeRepo

    root = tmp_path / "repo"
    root.mkdir()
    os.mkfifo(root / "pipe.py")
    (tmp_path / "alias").symlink_to(root, target_is_directory=True)
    with pytest.raises(PolicyError):
        SafeRepo(tmp_path / "alias")
    with SafeRepo(root) as repo:
        with pytest.raises(PolicyError):
            repo.read("pipe.py")
        assert list(repo.paths()) == []


def test_unreadable_ignore_policy_is_fail_closed(tmp_path):
    from repolens.policy import PolicyError, SafeRepo

    (tmp_path / "ok.py").write_text("def visible(): pass\n")
    (tmp_path / ".gitignore").symlink_to(tmp_path / "missing")
    with SafeRepo(tmp_path) as repo:
        with pytest.raises(PolicyError, match="gitignore"):
            repo.read("ok.py")


@pytest.mark.parametrize(
    "rules,nested,path,ignored",
    [
        ("pkg/\n!pkg/**\n", {}, "pkg/hidden.py", True),
        ("pkg/\n!pkg/hidden.py\n", {}, "pkg/hidden.py", True),
        ("pkg/\n!pkg/**/hidden.py\n", {}, "pkg/sub/hidden.py", True),
        ("pkg/\n!pkg/\n!pkg/**\n", {}, "pkg/sub/hidden.py", False),
        ("*\n!pkg/\n!pkg/hidden.py\n", {}, "pkg/hidden.py", False),
        ("*\n!pkg/\n!pkg/sub/\n!pkg/sub/hidden.py\n", {}, "pkg/sub/hidden.py", False),
        ("*.py\n", {"pkg/sub/.gitignore": "!hidden.py\n"}, "pkg/sub/hidden.py", False),
        ("*.py\n", {"pkg/.gitignore": "!sub/hidden.py\n"}, "pkg/sub/hidden.py", False),
        ("pkg/\n", {"pkg/.gitignore": "!hidden.py\n"}, "pkg/hidden.py", True),
        ("*\n!pkg/\n", {"pkg/.gitignore": "!hidden.py\n"}, "pkg/hidden.py", False),
        ("**/\n!pkg/\n", {}, "pkg/sub/hidden.py", True),
        ("pkg/**\n!pkg/sub/\n!pkg/sub/hidden.py\n", {}, "pkg/sub/hidden.py", False),
    ],
)
def test_git_parent_and_nested_negations_match_git(tmp_path, rules, nested, path, ignored):
    from repolens.index import RepoIndex
    from repolens.policy import PolicyError

    root = tmp_path / "repo"
    (root / path).parent.mkdir(parents=True)
    (root / path).write_text("def hidden():\n    return target()\n")
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)
    with RepoIndex(root, tmp_path / "db.sqlite3") as index:
        assert index.reindex()["files"] == 1
        for relative, text in {".gitignore": rules, **nested}.items():
            (root / relative).write_text(text)
        oracle = subprocess.run(
            ["git", "-C", str(root), "check-ignore", "--no-index", "--quiet", path],
            timeout=5,
        )
        assert oracle.returncode in {0, 1}
        assert (oracle.returncode == 0) == ignored
        if ignored:
            with pytest.raises(PolicyError):
                index.read_file(path)
        else:
            assert "def hidden()" in index.read_file(path)["text"]
        assert bool(index.search("hidden")) == (not ignored)
        assert bool(index.find_references("target")) == (not ignored)
        assert index.reindex()["files"] == (0 if ignored else 1)
        assert bool(index.search("hidden")) == (not ignored)
        assert bool(index.find_references("target")) == (not ignored)


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize(
    "separator", ["\u2028", "\u2029", "\x85", "\v", "\f", "\x1c", "\x1d", "\x1e", "\r"]
)
def test_gitignore_splits_only_physical_lines(tmp_path, newline, separator):
    from repolens.index import RepoIndex
    from repolens.policy import PolicyError

    root = tmp_path / "repo"
    root.mkdir()
    path = f"private{separator}notes.py"
    (root / path).write_text("def hidden():\n    return target()\n")
    (root / ".gitignore").write_bytes((path + newline).encode("utf-8"))
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)
    oracle = subprocess.run(
        ["git", "-C", str(root), "check-ignore", "--no-index", "--quiet", path], timeout=5
    )
    assert oracle.returncode == 0
    with RepoIndex(root, tmp_path / "db.sqlite3") as index:
        with pytest.raises(PolicyError):
            index.read_file(path)
        assert index.reindex()["files"] == 0
        assert index.search("hidden") == []
        assert index.find_references("target") == []


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("suffix", ["", "/"])
@pytest.mark.parametrize("escape", ["", "\\"])
def test_gitignore_preserves_separator_at_directory_name_end(tmp_path, newline, suffix, escape):
    from repolens.policy import PolicyError, SafeRepo

    root = tmp_path / "repo"
    directory = "private\u2028"
    path = f"{directory}/notes.py"
    (root / directory).mkdir(parents=True)
    (root / path).write_text("value = 1\n")
    (root / "other.py").write_text("value = 2\n")
    rule = "private" + escape + "\u2028" + suffix + newline
    (root / ".gitignore").write_bytes(rule.encode("utf-8"))
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)
    oracle = subprocess.run(
        ["git", "-C", str(root), "check-ignore", "--no-index", "--quiet", path], timeout=5
    )
    assert oracle.returncode == 0
    with SafeRepo(root) as repo:
        with pytest.raises(PolicyError):
            repo.read(path)
        assert repo.read("other.py") == "value = 2\n"


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("operation", ["read", "search", "references", "rebuild"])
def test_trailing_unicode_nonmatching_negation_never_reopens_ignored_source(
    tmp_path, newline, operation
):
    from repolens.index import RepoIndex
    from repolens.policy import PolicyError

    root = tmp_path / "repo"
    directory = "private\u2028"
    path = f"{directory}/notes.py"
    (root / directory).mkdir(parents=True)
    (root / path).write_text("def hidden():\n    return target()\n")
    sibling = "def visible():\n    return harmless()\n"
    (root / "sibling.py").write_text(sibling)
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)
    with RepoIndex(root, tmp_path / "db.sqlite3") as index:
        assert index.reindex()["files"] == 2
        positive = directory + "/" + newline
        (root / ".gitignore").write_bytes(positive.encode())
        assert index.search("hidden") == []
        assert index.find_references("target") == []
        # This unmatched '[' must not acquire a closing bracket during parsing.
        rules = positive + "!private[\u2028/" + newline
        (root / ".gitignore").write_bytes(rules.encode())
        for relative, status in ((path, 0), ("sibling.py", 1)):
            oracle = subprocess.run(
                ["git", "-C", str(root), "check-ignore", "--no-index", "--quiet", relative],
                timeout=5,
            )
            assert oracle.returncode == status
        if operation == "read":
            with pytest.raises(PolicyError):
                index.read_file(path)
        elif operation == "search":
            assert index.search("hidden") == []
        elif operation == "references":
            assert index.find_references("target") == []
        else:
            assert index.reindex()["files"] == 0
            assert index.search("hidden") == []
            assert index.find_references("target") == []
        with pytest.raises(PolicyError):
            index.read_file("sibling.py")
        assert index.search("visible") == []
        assert index.find_references("harmless") == []


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_trailing_unicode_positive_glob_fails_closed_for_siblings(tmp_path, newline):
    from repolens.index import RepoIndex
    from repolens.policy import PolicyError

    root = tmp_path / "repo"
    visible = "private\u2028/notes.py"
    for relative, source in (
        (visible, "def visible():\n    return harmless()\n"),
        ("sibling.py", "def sibling(): pass\n"),
    ):
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text(source)
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)
    with RepoIndex(root, tmp_path / "db.sqlite3") as index:
        assert index.reindex()["files"] == 2
        (root / ".gitignore").write_bytes(("private[\u2028/" + newline).encode())
        for relative in (visible, "sibling.py"):
            oracle = subprocess.run(
                ["git", "-C", str(root), "check-ignore", "--no-index", "--quiet", relative],
                timeout=5,
            )
            assert oracle.returncode == 1
        for rebuilt in (False, True):
            if rebuilt:
                assert index.reindex()["files"] == 0
            with pytest.raises(PolicyError):
                index.read_file(visible)
            assert index.search("visible") == []
            assert index.find_references("harmless") == []
            with pytest.raises(PolicyError):
                index.read_file("sibling.py")


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_trailing_unicode_unmatched_bracket_fails_closed_even_literally(tmp_path, newline):
    from repolens.index import RepoIndex
    from repolens.policy import PolicyError

    root = tmp_path / "repo"
    # Git never matches an unterminated "[", not even against this literal name,
    # so the rule neither excludes the directory nor re-includes it under "*".
    literal = "private[\u2028"
    hidden = f"{literal}/notes.py"
    (root / literal).mkdir(parents=True)
    (root / hidden).write_text("def hidden():\n    return target()\n")
    (root / "sibling.py").write_text("def visible(): pass\n")
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)
    with RepoIndex(root, tmp_path / "db.sqlite3") as index:
        assert index.reindex()["files"] == 2
        for rules, ignored in ((literal + "/", False), ("*\n!" + literal + "/", True)):
            (root / ".gitignore").write_bytes((rules + newline).encode("utf-8"))
            for relative in (hidden, "sibling.py"):
                oracle = subprocess.run(
                    ["git", "-C", str(root), "check-ignore", "--no-index", "--quiet", relative],
                    timeout=5,
                )
                assert (oracle.returncode == 0) == ignored
                assert index.reindex()["files"] == 0
                assert index.search("hidden") == []
                assert index.search("visible") == []
                assert index.find_references("target") == []
                with pytest.raises(PolicyError):
                    index.read_file(relative)


def git_ignores(root, relative):
    oracle = subprocess.run(
        ["git", "-C", str(root), "check-ignore", "--no-index", "--quiet", relative], timeout=5
    )
    assert oracle.returncode in {0, 1}
    return oracle.returncode == 0


@pytest.mark.parametrize("name", ["aé.py", "a中.py", "a😀.py"])
@pytest.mark.parametrize("operation", ["read", "search", "references", "reindex"])
def test_question_negation_cannot_disclose_unicode_source(tmp_path, name, operation):
    from repolens.index import RepoIndex
    from repolens.policy import PolicyError

    root = tmp_path / "repo"
    root.mkdir()
    (root / name).write_text("def hidden():\n    return target()\n")
    (root / "sibling.py").write_text("def visible(): pass\n")
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)
    with RepoIndex(root, tmp_path / "db.sqlite3") as index:
        assert index.reindex()["files"] == 2
        (root / ".gitignore").write_text("*.py\n!a?.py\n")
        assert git_ignores(root, name)
        if operation == "read":
            with pytest.raises(PolicyError, match="parse .gitignore"):
                index.read_file(name)
        elif operation == "search":
            assert index.search("hidden") == []
        elif operation == "references":
            assert index.find_references("target") == []
        else:
            assert index.reindex()["files"] == 0
            assert index.search("hidden") == []
            assert index.find_references("target") == []
        with pytest.raises(PolicyError, match="parse .gitignore"):
            index.read_file("sibling.py")


@pytest.mark.parametrize("rule", ["other?.py", "!other?.py", r"other\?.py", r"!other\?.py"])
def test_question_rule_rejects_unrelated_source(tmp_path, rule):
    from repolens.policy import PolicyError, SafeRepo

    root = tmp_path / "repo"
    root.mkdir()
    (root / "sibling.py").write_text("value = 1\n")
    (root / ".gitignore").write_text(rule + "\n")
    with SafeRepo(root) as repo, pytest.raises(PolicyError, match="parse .gitignore"):
        repo.read("sibling.py")


def test_nested_question_rule_is_scoped_and_comment_allowed(tmp_path):
    from repolens.index import RepoIndex
    from repolens.policy import PolicyError

    root = tmp_path / "repo"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg/aé.py").write_text("def hidden(): return target()\n")
    (root / "sibling.py").write_text("def visible(): pass\n")
    (root / ".gitignore").write_text("# question? is a comment\n")
    with RepoIndex(root, tmp_path / "db.sqlite3") as index:
        assert index.reindex()["files"] == 2
        (root / "pkg/.gitignore").write_text("*.py\n!a?.py\n")
        with pytest.raises(PolicyError, match="parse .gitignore"):
            index.read_file("pkg/aé.py")
        assert index.search("hidden") == []
        assert index.find_references("target") == []
        assert index.read_file("sibling.py")["path"] == "sibling.py"
        assert index.reindex()["files"] == 1


@pytest.mark.parametrize("operation", ["read", "search", "references", "reindex"])
def test_posix_character_class_fails_closed_for_stored_and_direct_access(tmp_path, operation):
    from repolens.index import RepoIndex
    from repolens.policy import PolicyError

    root = tmp_path / "repo"
    root.mkdir()
    (root / "aa.py").write_text("def hidden():\n    return target()\n")
    (root / "sibling.py").write_text("def visible(): pass\n")
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)
    with RepoIndex(root, tmp_path / "db.sqlite3") as index:
        assert index.reindex()["files"] == 2
        (root / ".gitignore").write_text("a[[:alpha:]].py\n")
        assert git_ignores(root, "aa.py")
        if operation == "read":
            with pytest.raises(PolicyError):
                index.read_file("aa.py")
        elif operation == "search":
            assert index.search("hidden") == []
        elif operation == "references":
            assert index.find_references("target") == []
        else:
            assert index.reindex()["files"] == 0
            assert index.search("hidden") == []
            assert index.find_references("target") == []


@pytest.mark.parametrize("operation", ["read", "search", "references", "reindex"])
def test_escaped_bracket_negation_never_reopens_ignored_source(tmp_path, operation):
    from repolens.index import RepoIndex
    from repolens.policy import PolicyError

    root = tmp_path / "repo"
    root.mkdir()
    (root / "aa.py").write_text("def hidden():\n    return target()\n")
    (root / "sibling.py").write_text("def visible():\n    return harmless()\n")
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)
    with RepoIndex(root, tmp_path / "db.sqlite3") as index:
        assert index.reindex()["files"] == 2
        # A valid negation is a control: it must continue to work normally.
        (root / ".gitignore").write_text("*\n!sibling.py\n")
        assert index.read_file("sibling.py")["path"] == "sibling.py"
        (root / ".gitignore").write_text("*\n!a[a\\].py\n!sibling.py\n")
        assert git_ignores(root, "aa.py")
        assert not git_ignores(root, "sibling.py")
        if operation == "read":
            with pytest.raises(PolicyError):
                index.read_file("aa.py")
        elif operation == "search":
            assert index.search("hidden") == []
        elif operation == "references":
            assert index.find_references("target") == []
        else:
            assert index.reindex()["files"] == 0
            assert index.search("hidden") == []
            assert index.find_references("target") == []
        # Ambiguous policies fail closed globally, not just on the bad rule.
        with pytest.raises(PolicyError):
            index.read_file("sibling.py")


@pytest.mark.parametrize("rule", [r"a[a\].py", r"a[a\]b].py", r"a[a\\].py"])
@pytest.mark.parametrize("negated", [False, True])
def test_bracket_expression_with_escape_rejects_entire_policy(tmp_path, rule, negated):
    from repolens.policy import PolicyError, SafeRepo

    root = tmp_path / "repo"
    root.mkdir()
    (root / "sibling.py").write_text("value = 1\n")
    (root / ".gitignore").write_text(("!" if negated else "") + rule + "\n")
    with SafeRepo(root) as repo, pytest.raises(PolicyError, match="parse .gitignore"):
        repo.read("sibling.py")


@pytest.mark.parametrize("rule", [r"other\[a.py", "other[ab].py", "a[[:alpha:]].py", "a[b.py"])
@pytest.mark.parametrize("negated", [False, True])
def test_all_bracket_rules_reject_sibling(tmp_path, rule, negated):
    from repolens.policy import PolicyError, SafeRepo

    root = tmp_path / "repo"
    root.mkdir()
    (root / "sibling.py").write_text("value = 1\n")
    (root / ".gitignore").write_text(("!" if negated else "") + rule + "\n")
    with SafeRepo(root) as repo, pytest.raises(PolicyError, match="parse .gitignore"):
        repo.read("sibling.py")


def test_nested_unsupported_rule_denies_only_its_subtree_and_comments_are_allowed(tmp_path):
    from repolens.index import RepoIndex
    from repolens.policy import PolicyError

    root = tmp_path / "repo"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg/aa.py").write_text("def hidden(): return target()\n")
    (root / "sibling.py").write_text("def visible(): return harmless()\n")
    (root / ".gitignore").write_text("# comment with [\n")
    with RepoIndex(root, tmp_path / "db.sqlite3") as index:
        assert index.reindex()["files"] == 2
        (root / "pkg/.gitignore").write_text("a[[:alpha:]].py\n")
        with pytest.raises(PolicyError):
            index.read_file("pkg/aa.py")
        assert index.search("hidden") == []
        assert index.find_references("target") == []
        assert index.read_file("sibling.py")["path"] == "sibling.py"
        assert index.reindex()["files"] == 1
        assert [hit["path"] for hit in index.search("visible")] == ["sibling.py"]


def test_unterminated_bracket_rule_fails_closed_even_literally(tmp_path):
    from repolens.index import RepoIndex
    from repolens.policy import PolicyError

    root = tmp_path / "repo"
    root.mkdir()
    path = "a[b.py"
    (root / path).write_text("def hidden():\n    return target()\n")
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)
    with RepoIndex(root, tmp_path / "db.sqlite3") as index:
        # Positive form: Git ignores nothing, but RepoLens conservatively denies.
        (root / ".gitignore").write_text("a[b.py\n")
        assert git_ignores(root, path) is False
        assert index.reindex()["files"] == 0
        with pytest.raises(PolicyError):
            index.read_file(path)
        # Negative form: a rule Git cannot match must not re-include ignored source.
        (root / ".gitignore").write_text("*\n!a[b.py\n")
        assert git_ignores(root, path) is True
        with pytest.raises(PolicyError):
            index.read_file(path)
        assert index.reindex()["files"] == 0
        assert index.search("hidden") == []
        assert index.find_references("target") == []


@pytest.mark.parametrize("parent", ["", "pkg"])
@pytest.mark.parametrize(
    "kind", ["symlink", "directory", "fifo", "hardlink", "oversize", "unreadable", "invalid_utf8"]
)
def test_unsafe_ignore_stays_denied_after_root_rename(tmp_path, parent, kind):
    from repolens.index import RepoIndex
    from repolens.policy import PolicyError

    root = tmp_path / "before"
    (root / parent).mkdir(parents=True)
    path = f"{parent}/hidden.py" if parent else "hidden.py"
    (root / path).write_text("def hidden():\n    return target()\n")
    with RepoIndex(root, tmp_path / "db.sqlite3") as index:
        assert index.reindex()["files"] == 1
        policy = root / parent / ".gitignore"
        if kind == "symlink":
            policy.symlink_to("missing-policy")
        elif kind == "directory":
            policy.mkdir()
        elif kind == "fifo":
            os.mkfifo(policy)
        elif kind == "hardlink":
            other = tmp_path / "policy"
            other.write_text("hidden.py\n")
            os.link(other, policy)
        else:
            policy.write_bytes(
                b"x" * 8193
                if kind == "oversize"
                else b"\xff"
                if kind == "invalid_utf8"
                else b"hidden.py\n"
            )
            if kind == "unreadable":
                policy.chmod(0)
        for moved in (False, True):
            if moved:
                root.rename(tmp_path / "after")
                # A new directory at the old pathname is not the selected root.
                (root / parent).mkdir(parents=True)
            with pytest.raises(PolicyError):
                index.read_file(path)
            assert index.search("hidden") == []
            assert index.find_references("target") == []


def test_missing_ignore_is_allowed_after_root_rename(tmp_path):
    from repolens.policy import SafeRepo

    root = tmp_path / "before"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg/ok.py").write_text("value = 1\n")
    with SafeRepo(root) as repo:
        root.rename(tmp_path / "after")
        assert repo.read("pkg/ok.py") == "value = 1\n"


@pytest.mark.parametrize("kind", ["home", "filesystem"])
def test_parent_traversal_operator_roots_are_rejected(tmp_path, monkeypatch, kind):
    from pathlib import Path

    from repolens.policy import PolicyError, SafeRepo

    if kind == "home":
        monkeypatch.setenv("HOME", str(tmp_path / "home"))
        child = Path.home() / "child"
        child.mkdir(parents=True)
        root = child / ".."
    else:
        root = Path("/usr/..")
    with pytest.raises(PolicyError):
        with SafeRepo(root):
            pass


def test_gitignore_root_rule_matrix_matches_git(tmp_path):
    from repolens.policy import PolicyError, SafeRepo

    paths = ["top.py", "pkg/hidden.py", "pkg/sub/hidden.py", "other/hidden.py", "box.py/keep.py"]
    patterns = [
        "*",
        "*.py",
        "pkg/",
        "pkg/**",
        "pkg/*",
        "pkg/sub/",
        "**/",
        "**/*.py",
        "!pkg/",
        "!pkg/**",
        "!pkg/*",
        "!pkg/sub/",
        "!pkg/hidden.py",
        "!pkg/sub/hidden.py",
        "!*.py",
    ]
    root = tmp_path / "repo"
    for path in paths:
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text("value = 1\n")
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)
    checked = 0
    with SafeRepo(root) as repo:
        for length in (1, 2):
            for rules in itertools.product(patterns, repeat=length):
                (root / ".gitignore").write_text("\n".join(rules) + "\n")
                for path in paths:
                    oracle = subprocess.run(
                        ["git", "-C", str(root), "check-ignore", "--no-index", "--quiet", path],
                        timeout=5,
                    )
                    assert oracle.returncode in {0, 1}
                    try:
                        repo.read(path)
                        ignored = False
                    except PolicyError:
                        ignored = True
                    assert ignored == (oracle.returncode == 0), (rules, path)
                    checked += 1
    assert checked == len(paths) * (len(patterns) + len(patterns) ** 2)
    print(f"Git root-rule parity: {checked} cases, no differences")


def test_descriptor_read_rejects_directory_replaced_by_symlink(tmp_path):
    from repolens.policy import PolicyError, SafeRepo

    root = tmp_path / "repo"
    (root / "pkg").mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "module.py").write_text("def outside_only(): pass\n")
    with SafeRepo(root) as repo:
        (root / "pkg").rmdir()
        (root / "pkg").symlink_to(outside, target_is_directory=True)
        with pytest.raises(PolicyError):
            repo.read("pkg/module.py")
