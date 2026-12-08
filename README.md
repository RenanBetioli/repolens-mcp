# RepoLens MCP

![RepoLens MCP: local Python code to bounded, cited context](docs/overview.svg)

### Give a coding assistant a map, not a repository dump.

RepoLens indexes **Python functions and classes**, ranks code with lexical and symbol signals, and returns **file-and-line citations** through a local CLI or three read-only MCP tools. SQLite keeps the snapshot between runs. No model, API key, embedding service, Docker, or network listener is needed.

[Português](README.pt-BR.md) · [Worked demo](docs/DEMO.md) · [Architecture](docs/ARCHITECTURE.md) · [Security boundary](docs/SECURITY.md) · [Evaluation](evaluation/README.md)

## Why it is useful

A developer investigating an unfamiliar codebase needs a small, verifiable piece of context: the function that enforces a rule, its current implementation, and the places its name occurs. RepoLens makes that loop available to both humans and MCP-capable coding assistants without building another chat application.

**Where it fits commercially:** a context layer for Python maintenance teams, internal developer platforms, and consulting handoffs. Deploy it per repository, connect an existing MCP host, and adapt the access policy to the team's code-handling rules. The value proposition is inspectable context without operating another hosted AI service; productivity and ROI still require validation in the adopting team's workflow.

## What V1 does

| Capability | Implemented behavior |
| --- | --- |
| Structural index | Python AST functions, async functions, classes, methods, nested definitions, decorators, qualified names, inclusive line ranges |
| Retrieval | Tokenized lexical scoring with BM25-style length normalization and term coverage; symbol-name and path boosts; deterministic ordering |
| Citations | Repository-relative paths and one-based line ranges; bounded snippets, explicit truncation flags |
| References | AST name loads, attribute loads, import occurrences; not text hits in comments or string literals |
| Persistence | SQLite snapshot bound to one root, atomic full rebuild, removal of deleted and excluded records |
| Freshness | Recheck content digests and access policy before returning stored context; suppress changed/deleted files until reindex |
| Interface | `index`, `inspect`, `search`, `read`, `references`, and MCP `serve` over stdio |
| Local control | Explicit operator-selected root; tools cannot select another root, database, command, or network endpoint |

This is **lexical + structural retrieval**, not neural or semantic search. The model, if any, belongs to the MCP host, not RepoLens. A host can send returned context to its own provider: local retrieval alone does not guarantee end-to-end privacy.

## Quickstart

Python **3.13+** and a POSIX system are required; Linux is the verified platform. Commands below run from the project directory.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .

# Use only the bundled synthetic repository for the first run.
.venv/bin/repolens --root examples/parcel_orchard index
.venv/bin/repolens --root examples/parcel_orchard inspect
.venv/bin/repolens --root examples/parcel_orchard search "coupon percentage capped"
.venv/bin/repolens --root examples/parcel_orchard read pricing.py --start 9 --end 13
.venv/bin/repolens --root examples/parcel_orchard references reserve_stock
```

The example contains six fictitious application files and 38 functions/classes/methods. It does not contact payment providers, shipping services, or a model. RepoLens parses these files; it never imports or executes them.

`--root` is required. To use your own repository, choose it explicitly. The default database is `ROOT/.repolens/index.sqlite3`; use `--db /your/private/path/index.sqlite3` before the subcommand to override it. New database files have mode `0600`. Database directories must be owned by the current user and not writable by other users. Keep snapshots private: they contain source snippets.

## Connect an MCP host

Configure your host with **your own absolute paths**. A typical stdio host configuration is:

```json
{
  "mcpServers": {
    "repolens": {
      "command": "/absolute/path/repolens-mcp/.venv/bin/repolens",
      "args": ["--root", "/absolute/path/selected-repository", "serve"]
    }
  }
}
```

`serve` rebuilds once before accepting requests. stdout is reserved for the protocol; diagnostics go to stderr. Stop the server before rebuilding with the CLI, or restart it after edits. There is no background watcher or remote transport.

| MCP tool | Inputs and bounds | Returns |
| --- | --- | --- |
| `search_code` | `query`: 1–256 characters; `limit`: 1–20, default 5 | Ranked symbols, scores, snippets, paths and line ranges |
| `read_file` | `path`: visible relative `.py` path, max 1,024 characters; positive inclusive `start_line` / `end_line`, at most 200 lines | Current permitted source, max 24,000 characters, truncation flag |
| `find_references` | `symbol`: one ASCII identifier, max 128 characters; `limit`: 1–100, default 20 | Syntactic occurrences with path, line, kind and bounded source line |

All tools have generated constrained input schemas, typed output schemas, read-only annotations, and a closed-world hint. Results are bounded lists, not paginated exhaustive answers. Source text is untrusted context: a comment or docstring never grants an agent permission to act.

## Architecture

```mermaid
flowchart LR
    A[Explicit local Python root] --> B[Shared no-follow access policy]
    B --> C[AST definitions and occurrences]
    C --> D[(SQLite snapshot)]
    D --> E[Live policy and digest checks]
    E --> F[Lexical and symbol ranking]
    F --> G[CLI / MCP stdio]
    B --> H[Bounded live file read]
    H --> G
```

## Verification and measured limits

```sh
# Portable developer check: one Linux-sandbox test is skipped outside the runner.
.venv/bin/python -m pytest -q
.venv/bin/python -m ruff check src tests
.venv/bin/python -m ruff format --check src tests

# Linux hardened check: requires bubblewrap, prlimit and timeout already installed.
sh tools/check.sh -m pytest -q -p no:cacheprovider

# Deterministic evaluation; create the private runtime directory first.
mkdir -p .local
chmod 700 .local
.venv/bin/python -m repolens.evaluate \
  --root examples/parcel_orchard --questions evaluation/questions.json \
  --db .local/evaluation.sqlite3 --output evaluation/results.json
```

Verified locally: **162 tests passed**, including real MCP SDK client subprocesses using automatic negotiation and the legacy initialize handshake, tool discovery, all three tools, schema failures, traversal/symlink/secret/size boundaries, stale/deleted index behavior, and Unicode/CRLF citation accuracy. Regressions compare supported ignore decisions with local Git (1,200 root-rule cases plus parent/nested negations), preserve physical lines and literal trailing separators, and fail closed on unsupported bracket and question-mark rules. They deny unsafe policy after root renames and reject parent-traversal roots and boolean integer arguments. The hardened runner confines ordinary file writes to 64 MiB scratch; code/toolchain are read-only, networking is denied, and no unrelated home data is mounted. A focused independent review compared ignore-policy corrections against synthetic Git cases; it was not a full audit.

**18 hand-authored synthetic retrieval questions, top 5:**

| Method | Hit@5 | MRR@5 | Mean returned context characters |
| --- | ---: | ---: | ---: |
| Symbol chunks + lexical/structural ranking | 0.888889 | 0.888889 | 735.06 |
| Symbol chunks + lexical-only control | 0.888889 | 0.888889 | 720.06 |
| Fixed 16-line blocks + lexical-only baseline | 0.833333 | 0.763889 | 1613.94 |

These are citation-retrieval measurements on a small, self-authored fixture, **not** answer-quality, model, speed, or real-world productivity results. The lexical-only symbol control ties the structural method here; this fixture does not establish an incremental benefit from symbol boosts. Two deliberate vocabulary-gap questions fail for every method. Full ranks, hashes and failure cases are in [evaluation/results.json](evaluation/results.json).

## Boundaries and tradeoffs

- **Python only.** No TypeScript parser or cross-language claims. UTF-8 `.py` files only. Syntax-invalid files are skipped and counted.
- Search indexes definitions, not standalone module constants or module-only prose. References can still include permitted imports and name occurrences. `read_file` reads allowed source even if not indexed.
- References are syntactic occurrences, **not** a resolved call graph, alias analysis, type inference, or proof that two same-named methods are related. Queries use unqualified ASCII identifiers.
- Files over **128 KiB**, hidden paths, common runtime/vendor directories, secret-like filenames/content, symlinks, hardlinks, nonregular files, and `.gitignore` matches are denied. Root and nested `.gitignore` are supported with a conservative restriction: any `[` or `?` in a non-comment rule, including escaped literals and valid or invalid classes (positive or negated), makes files governed by that policy unavailable, even unrelated ones. Global Git excludes and `.git/info/exclude` are not loaded.
- Credential detection is deliberately conservative and heuristic: false positives and undetected secrets are possible. Only select repositories you are authorized to expose to the host. This is not a secret-scanning or DLP product.
- Small-repository budgets: 5,000 indexed files; 16 MiB input; 20,000 symbols; 100,000 references; 16 MiB indexed text; 20,000 scanned directory/file entries. Over-budget rebuilds fail and roll back. See [details](docs/ARCHITECTURE.md).
- Full rebuilds favor simplicity and deletion correctness over large-repository throughput. Each retrieval validates indexed files again; no latency or scale promise is made.
- Snapshots are trusted, operator-owned local state. Do not load databases supplied by a repository or another user. Revoked/changed content is hidden immediately, but old stored snippets remain until a successful rebuild. No backup or physical-erasure guarantee.
- No production authentication, multi-user service, HTTP listener, LLM integration, or browser UI. Those are not needed for the implemented CLI/MCP retrieval loop.

## License

Original project code and synthetic examples: **MIT**, copyright 2026 Renan Betioli. Dependencies retain their own licenses. See [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
