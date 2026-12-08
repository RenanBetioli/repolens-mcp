"""Reproducible citation retrieval evaluation against independently authored gold."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from .index import RepoIndex
from .ranking import rank
from .source import source_lines


def fixed_blocks(repo, size=16):
    chunks = []
    for path in repo.paths():
        lines = source_lines(repo.read(path))
        for start in range(0, len(lines), size):
            chunks.append(
                {
                    "path": path,
                    "symbol": "",
                    "kind": "block",
                    "start_line": start + 1,
                    "end_line": min(start + size, len(lines)),
                    "text": "\n".join(lines[start : start + size]),
                }
            )
    return chunks


def evaluate(root, questions, database):
    if not questions or len({q["id"] for q in questions}) != len(questions):
        raise ValueError("Supply nonempty questions with distinct IDs and hand-authored anchors.")
    with RepoIndex(root, database) as index:
        indexed = index.reindex()
        symbols = index.symbols()
        blocks = fixed_blocks(index.repo)
        sources = {
            path: hashlib.sha256(index.repo.read(path).encode()).hexdigest()
            for path in index.repo.paths()
        }
        methods = {}
        for method, chunks, structural in [
            ("symbol_structural", symbols, True),
            ("symbol_lexical", symbols, False),
            ("fixed_16_lexical", blocks, False),
        ]:
            cases = []
            for question in questions:
                hits = rank(chunks, question["question"], 5, structural=structural)
                ranks = [
                    i
                    for i, hit in enumerate(hits, 1)
                    if hit["path"] == question["path"]
                    and hit["start_line"] <= question["line"] <= hit["end_line"]
                ]
                cases.append(
                    {
                        "id": question["id"],
                        "rank": min(ranks) if ranks else None,
                        "context_chars": sum(len(h["text"]) for h in hits),
                        "top5": [
                            {k: h[k] for k in ("path", "symbol", "start_line", "end_line", "score")}
                            for h in hits
                        ],
                    }
                )
            methods[method] = {
                "queries": len(cases),
                "chunks": len(chunks),
                "hit_at_5": round(sum(c["rank"] is not None for c in cases) / len(cases), 6),
                "mrr_at_5": round(
                    sum(1 / c["rank"] if c["rank"] else 0 for c in cases) / len(cases), 6
                ),
                "mean_context_chars_at_5": round(
                    sum(c["context_chars"] for c in cases) / len(cases), 2
                ),
                "failures": [c["id"] for c in cases if c["rank"] is None],
                "cases": cases,
            }
        return {
            "schema_version": 1,
            "dataset": "parcel_orchard_synthetic",
            "question_count": len(questions),
            "k": 5,
            "relevance": "same path and contains hand-authored anchor line",
            "indexed": indexed,
            "source_sha256": sources,
            "questions_sha256": hashlib.sha256(
                json.dumps(questions, sort_keys=True).encode()
            ).hexdigest(),
            "methods": methods,
        }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Evaluate symbol retrieval versus fixed 16-line blocks, without model calls."
    )
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    questions = json.loads(args.questions.read_text())
    result = evaluate(args.root, questions, args.db)
    encoded = json.dumps(result, indent=2) + "\n"
    if str(args.output) == "-":
        print(encoded, end="")
    else:
        args.output.write_text(encoded)
    print(
        json.dumps(
            {
                name: {k: v for k, v in metrics.items() if k != "cases"}
                for name, metrics in result["methods"].items()
            },
            indent=2,
        ),
        file=sys.stderr if str(args.output) == "-" else sys.stdout,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
