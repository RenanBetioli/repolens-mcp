import pytest


@pytest.mark.parametrize("budget", ["MAX_INDEX_TEXT_BYTES", "MAX_REFERENCES"])
def test_index_snapshot_budgets_fail_closed(tmp_path, monkeypatch, budget):
    import repolens.index as module

    root = tmp_path / "repo"
    root.mkdir()
    (root / "app.py").write_text("def caller():\n    return target()\n")
    monkeypatch.setattr(module, budget, 0, raising=False)
    with module.RepoIndex(root, tmp_path / "db.sqlite3") as index:
        with pytest.raises(ValueError, match="budget"):
            index.reindex()
        assert index.symbols() == []


def test_database_rejects_symlinks_hardlinks_and_has_private_mode(tmp_path):
    import os

    from repolens.index import RepoIndex
    from repolens.policy import PolicyError

    root = tmp_path / "repo"
    root.mkdir()
    target = tmp_path / "target.sqlite3"
    with RepoIndex(root, target):
        pass
    assert target.stat().st_mode & 0o777 == 0o600
    alias = tmp_path / "alias.sqlite3"
    alias.symlink_to(target)
    with pytest.raises(PolicyError):
        RepoIndex(root, alias)
    alias.unlink()
    os.link(target, alias)
    with pytest.raises(PolicyError):
        RepoIndex(root, alias)


def test_rebuild_budget_failure_rolls_back_snapshot(tmp_path, monkeypatch):
    import repolens.index as module

    root = tmp_path / "repo"
    root.mkdir()
    (root / "one.py").write_text("def first(): pass\n")
    with module.RepoIndex(root, tmp_path / "db.sqlite3") as index:
        index.reindex()
        (root / "two.py").write_text("def second(): pass\n")
        monkeypatch.setattr(module, "MAX_FILES", 1)
        with pytest.raises(ValueError, match="budget"):
            index.reindex()
        assert [s["symbol"] for s in index.symbols()] == ["first"]


def test_reindex_removes_deleted_changed_ignored_and_invalid_sources(tmp_path):
    from repolens.index import RepoIndex

    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("def alpha():\n    return 1\n")
    (root / "b.py").write_text("def beta():\n    return 2\n")
    with RepoIndex(root, tmp_path / "db.sqlite3") as index:
        index.reindex()
        (root / "a.py").unlink()
        (root / "b.py").write_text("def gamma():\n    return 3\n")
        assert index.symbols() == []  # Never serve stale stored snippets.
        index.reindex()
        assert [s["symbol"] for s in index.symbols()] == ["gamma"]
        (root / ".gitignore").write_text("b.py\n")
        assert index.symbols() == []  # Policy changes apply without a rebuild.
        assert index.reindex()["files"] == 0
        (root / "broken.py").write_text("def syntax error")
        assert index.reindex()["syntax_errors"] == 1
        assert index.symbols() == []


def test_database_is_bound_to_one_selected_root(tmp_path):
    from repolens.index import RepoIndex
    from repolens.policy import PolicyError

    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    with RepoIndex(a, tmp_path / "db.sqlite3"):
        pass
    with pytest.raises(PolicyError, match="root"):
        RepoIndex(b, tmp_path / "db.sqlite3")


def test_ast_symbols_have_exact_decorated_and_nested_ranges(tmp_path):
    from repolens.index import RepoIndex

    root = tmp_path / "repo"
    root.mkdir()
    (root / "maths.py").write_text(
        "@decorator\ndef total(items):\n    return sum(items)\n\nclass Cart:\n    async def checkout(self):\n        return total([])\n"
    )
    with RepoIndex(root, tmp_path / "index.sqlite3") as index:
        assert index.reindex()["files"] == 1
        symbols = index.symbols()
        assert [(s["symbol"], s["start_line"], s["end_line"]) for s in symbols] == [
            ("total", 1, 3),
            ("Cart", 5, 7),
            ("Cart.checkout", 6, 7),
        ]
        assert all(s["path"] == "maths.py" for s in symbols)
    with RepoIndex(root, tmp_path / "index.sqlite3") as reopened:
        assert len(reopened.symbols()) == 3
