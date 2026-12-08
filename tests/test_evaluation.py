import ast
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_evaluation_uses_hand_written_gold_and_all_questions(tmp_path):
    from repolens.evaluate import evaluate

    questions = json.loads((ROOT / "evaluation/questions.json").read_text())
    assert len(questions) >= 15
    assert len({q["id"] for q in questions}) == len(questions)
    # Independently validate manually authored anchors; never generate gold from rankings.
    for question in questions:
        source = (ROOT / "examples/parcel_orchard" / question["path"]).read_text()
        line = source.splitlines()[question["line"] - 1]
        assert line.strip(), question["id"]
        assert 1 <= question["line"] <= len(source.splitlines())
        assert any(
            isinstance(node, (ast.FunctionDef, ast.ClassDef))
            and node.name == question["symbol"].split(".")[-1]
            and node.lineno <= question["line"] <= node.end_lineno
            for node in ast.walk(ast.parse(source))
        )
    result = evaluate(ROOT / "examples/parcel_orchard", questions, tmp_path / "eval.sqlite3")
    assert result["question_count"] == len(questions)
    assert set(result["methods"]) == {"symbol_structural", "symbol_lexical", "fixed_16_lexical"}
    for metrics in result["methods"].values():
        assert metrics["queries"] == len(questions)
        assert 0 <= metrics["hit_at_5"] <= 1
        assert 0 <= metrics["mrr_at_5"] <= 1
        assert metrics["failures"]  # Deliberate lexical vocabulary-gap questions.
    assert result == evaluate(
        ROOT / "examples/parcel_orchard", questions, tmp_path / "eval.sqlite3"
    )


def test_metrics_rank_and_failure_are_computed_not_constant(tmp_path):
    from repolens.evaluate import evaluate

    root = tmp_path / "repo"
    root.mkdir()
    (root / "one.py").write_text("def apple():\n    return 1\n")
    questions = [
        {"id": "hit", "question": "apple", "path": "one.py", "line": 2, "symbol": "apple"},
        {
            "id": "miss",
            "question": "completelyunmatched",
            "path": "one.py",
            "line": 2,
            "symbol": "apple",
        },
    ]
    result = evaluate(root, questions, tmp_path / "eval.sqlite3")
    for metrics in result["methods"].values():
        assert metrics["hit_at_5"] == 0.5
        assert metrics["mrr_at_5"] == 0.5
        assert metrics["failures"] == ["miss"]
    with pytest.raises(ValueError):
        evaluate(root, [], tmp_path / "eval.sqlite3")


def test_eval_cli_can_emit_machine_readable_stdout(tmp_path):
    import subprocess
    import sys

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "repolens.evaluate",
            "--root",
            str(ROOT / "examples/parcel_orchard"),
            "--questions",
            str(ROOT / "evaluation/questions.json"),
            "--db",
            str(tmp_path / "db.sqlite3"),
            "--output",
            "-",
        ],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["question_count"] == 18
