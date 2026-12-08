"""Operator CLI. No network listener, shell execution or repository imports."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from .index import RepoIndex


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="RepoLens: local Python code context via CLI and MCP stdio."
    )
    parser.add_argument(
        "--root",
        type=Path,
        required=True,
        help="Explicit repository directory; never inferred from the home directory.",
    )
    parser.add_argument(
        "--db",
        type=Path,
        help="Local SQLite snapshot (default ROOT/.repolens/index.sqlite3). Keep private.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("index", help="Atomically rebuild the snapshot, removing stale records.")
    sub.add_parser(
        "inspect", help="List current indexed functions/classes and exact source ranges."
    )
    search = sub.add_parser("search", help="Search the current snapshot (run index first).")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=5)
    read = sub.add_parser("read", help="Read allowed current Python source.")
    read.add_argument("path")
    read.add_argument("--start", type=int, default=1)
    read.add_argument("--end", type=int, default=80)
    refs = sub.add_parser("references", help="Find syntactic AST occurrences of an identifier.")
    refs.add_argument("symbol")
    refs.add_argument("--limit", type=int, default=20)
    sub.add_parser("serve", help="Rebuild once, then serve three read-only tools over stdio.")
    args = parser.parse_args(argv)
    database = args.db or args.root / ".repolens" / "index.sqlite3"
    try:
        with RepoIndex(args.root, database) as index:
            match args.command:
                case "index":
                    result = index.reindex()
                case "inspect":
                    result = {"symbols": index.symbols()}
                case "search":
                    result = {"results": index.search(args.query, args.limit)}
                case "read":
                    result = index.read_file(args.path, args.start, args.end)
                case "references":
                    result = {"results": index.find_references(args.symbol, args.limit)}
                case "serve":
                    from .server import create_server

                    index.reindex()
                    create_server(index).run(transport="stdio")
                    return 0
            print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    except (ValueError, OSError, sqlite3.Error) as exc:
        # OS/DB errors may contain absolute operator paths; never dump those.
        message = (
            str(exc)
            if isinstance(exc, ValueError)
            else "Local root/database unavailable; check paths and permissions."
        )
        print(f"RepoLens: {message}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
