import pytest

from repolens.index import RepoIndex


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_unicode_line_separators_do_not_corrupt_python_citations(tmp_path, newline):
    root = tmp_path / "repo"
    root.mkdir()
    source = newline.join(
        [
            "def first():",
            '    return "hello\u2028world"',
            "",
            "def second():",
            "    return first()",
            "",
        ]
    )
    (root / "unicode.py").write_bytes(source.encode("utf-8"))
    with RepoIndex(root, tmp_path / "db.sqlite3") as index:
        index.reindex()
        second = index.search("second")[0]
        assert (second["start_line"], second["end_line"]) == (4, 5)
        assert second["text"] == "def second():\n    return first()"
        assert (
            index.read_file("unicode.py", 4, 5)["text"]
            == f"def second():{newline}    return first(){newline}"
        )
        assert index.find_references("first")[0]["text"] == "    return first()"


@pytest.fixture
def indexed(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "billing.py").write_text(
        'def charge_card(amount):\n    """Capture a card payment in cents."""\n    return amount\n\ndef finish():\n    charge_card(30)\n    gateway.charge_card(50)\n    text = "charge_card"  # charge_card\n    return text\n'
    )
    (root / "usage.py").write_text(
        "from billing import charge_card\n\ndef retry_payment():\n    return charge_card(20)\n"
    )
    with RepoIndex(root, tmp_path / "db.sqlite3") as index:
        index.reindex()
        yield index, root


def test_lexical_symbol_search_and_source_read(indexed):
    index, _ = indexed
    hits = index.search("charge_card", limit=5)
    assert hits[0]["symbol"] == "charge_card"
    assert hits[0]["path"] == "billing.py"
    assert (hits[0]["start_line"], hits[0]["end_line"]) == (1, 3)
    assert hits[0]["score"] > hits[-1]["score"]
    assert index.search("capture payment cents")[0]["symbol"] == "charge_card"
    assert index.search("unmatchablezz") == []
    result = index.read_file("billing.py", start_line=5, end_line=7)
    assert result["text"] == "def finish():\n    charge_card(30)\n    gateway.charge_card(50)\n"
    assert not result["truncated"]


def test_references_are_ast_occurrences_not_comments_or_strings(indexed):
    index, root = indexed
    refs = index.find_references("charge_card")
    assert [(r["path"], r["line"], r["kind"]) for r in refs] == [
        ("billing.py", 6, "name"),
        ("billing.py", 7, "attribute"),
        ("usage.py", 1, "import"),
        ("usage.py", 4, "name"),
    ]
    (root / "usage.py").unlink()
    assert len(index.find_references("charge_card")) == 2
    index.reindex()
    assert len(index.find_references("charge_card")) == 2
    (root / ".gitignore").write_text("billing.py\n")
    assert index.search("charge_card") == []
    assert index.find_references("charge_card") == []


@pytest.mark.parametrize(
    "query,limit", [("", 5), (" " * 4, 5), ("x" * 257, 5), ("x", 0), ("x", 21)]
)
def test_invalid_search_is_rejected(indexed, query, limit):
    with pytest.raises(ValueError):
        indexed[0].search(query, limit)


@pytest.mark.parametrize("start,end", [(0, 5), (5, 4), (1, 201), (999, 999)])
def test_invalid_line_range_is_rejected(indexed, start, end):
    with pytest.raises(ValueError):
        indexed[0].read_file("billing.py", start, end)


@pytest.mark.parametrize("value", [True, False])
@pytest.mark.parametrize("argument", ["start", "end", "references", "search"])
def test_booleans_are_not_core_integer_arguments(indexed, argument, value):
    index, _ = indexed
    with pytest.raises(ValueError):
        if argument == "start":
            index.read_file("billing.py", value, 1)
        elif argument == "end":
            index.read_file("billing.py", 1, value)
        elif argument == "references":
            index.find_references("charge_card", value)
        else:
            index.search("charge_card", value)


@pytest.mark.parametrize("name", ["", "a.b", "bad-name", "x" * 129])
def test_invalid_reference_symbol_is_rejected(indexed, name):
    with pytest.raises(ValueError):
        indexed[0].find_references(name)
