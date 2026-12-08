# Architecture and operational model

## Data path

1. An operator selects one local root explicitly. `SafeRepo` retains a directory descriptor for that root.
2. The same policy gates indexing, live reads and snapshot-result validation. Child directories/files are opened relative to the retained descriptor with `O_NOFOLLOW`; nonregular and hardlinked files are denied.
3. The indexer parses permitted UTF-8 Python bytes with the standard AST parser. It records qualified function/class definitions, decorated inclusive ranges, source snippets, and syntactic name/attribute/import occurrences. It never imports the target code.
4. A transaction replaces SQLite `files`, `symbols` and `refs` tables together. A `meta` table binds the database to its selected root. Budget failure rolls back the transaction rather than silently leaving a partial snapshot.
5. Retrieval checks every indexed file against the current policy and SHA-256 digest. Deleted, changed or newly denied files cannot return stored snippets. A subsequent rebuild adds new definitions and removes stale records.
6. The ranking function splits snake_case/camelCase and lowercases tokens, removes a small fixed stop-word set, scores lexical coverage with BM25-style term frequency/length normalization, then optionally adds qualified-symbol and path signals. It does not run an embedding model, expand synonyms, infer intent or resolve types.
7. The CLI and async MCP handlers share the index API. Async handlers do bounded synchronous local work on the owning event-loop thread, keeping the SQLite connection on its creation thread. There are no repository worker processes or shell commands in the runtime.

## Persistence

| Table | Purpose |
| --- | --- |
| `meta` | Operator-selected root binding |
| `files` | Relative path and content digest |
| `symbols` | Path, qualified name, kind, inclusive range, bounded text |
| `refs` | Path, unqualified occurrence name, line, syntactic kind, bounded line text |

SQLite is a persistence layer, not an embedding/vector database. Ranking is an in-process lexical scan of the live symbol set; no FTS extension is required. Simple whole-snapshot rebuilds prioritize understandable deletion behavior over incremental throughput.

Databases contain source snippets and the local root path. New files are `0600`; containing directories cannot be writable by other users. Database paths are operator configuration, never MCP inputs. Do not place the database in an untrusted or shared-writable directory. The database and owning account are trusted; this is not a hardened loader for malicious SQLite files or a defense against another process controlling the same account.

## Budgets and output limits

| Boundary | V1 limit |
| --- | ---: |
| Source file | 128 KiB UTF-8 bytes |
| Root/nested `.gitignore` | 8 KiB each; unreadable/invalid policy denies affected reads |
| Indexed source | 16 MiB per rebuild |
| Indexed files | 5,000 |
| Symbols | 20,000 |
| Reference rows | 100,000 |
| Stored symbol/reference text | 16 MiB total UTF-8 text |
| Scan | 20,000 visited directories/file entries; depth limited by path policy |
| Input relative path | 1,024 characters, at most 64 components |
| Stored symbol text | First 16,000 characters per symbol |
| Search | At most 20 hits, first 4,000 characters per hit; truncation flag |
| Source read | At most 200 inclusive lines and 24,000 characters; truncation flag |
| References | At most 100 rows, first 2,000 characters per source line |

Stored symbol line ranges describe the complete definition even when snippet text is truncated. Read a targeted allowed line window for more detail. Python physical lines use CR, LF or CRLF, not Unicode paragraph/line separators inside literals; live reads preserve original line endings. Empty/invalid queries and invalid/reversed/oversized line windows are rejected. Definition-free modules are not search chunks in V1, but their permitted source can be read and their AST occurrences indexed.

## Freshness and concurrency

A freshness check is not a filesystem-wide atomic snapshot. Files can change after validation; line citations describe the indexed version that was verified during that operation. Source reads check file metadata before/after bounded descriptor reads and reject observed changes. There is no watcher and no distributed locking or multi-user concurrency contract. Stop the MCP process before a manual rebuild; restarting performs a fresh rebuild automatically.

Denied/changed source is suppressed from results immediately. Its previous snapshot text may remain on disk until successful reindexing. SQLite secure deletion is enabled for deleted cells; filesystem snapshots, backups, prior copies and physical media are outside this guarantee.

## Interfaces and scope

- Runtime: Python package, CLI, SQLite, `mcp` SDK stdio; no HTTP server.
- Language: Python definitions and syntactic occurrences only; no TypeScript support.
- Clients: generated JSON Schemas and read-only annotations are discoverable through MCP. The test suite uses actual SDK subprocess clients, including the legacy initialize handshake.
- Model integration: none is needed for retrieval. A separately configured host may call the tools with or without a model; its billing, approvals and data handling are outside RepoLens.
- UI: CLI inspection/search is the implemented interface. A browser UI, watcher, resolved references, incremental indexing and larger-repository performance work are future possibilities, not implemented features.
