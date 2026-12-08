# Security boundary

## Trust model

**Trusted:** the operator choosing a root and database; this package and installed dependencies; the local account and its database directory. **Untrusted:** repository paths/bytes, `.gitignore` contents, and MCP tool arguments. The root does not expand in response to source content or client requests.

The runtime has no shell, model provider, network listener, target-code import, root-selection tool, database-selection tool or source-writing tool. It exposes three bounded read-only operations. MCP annotations describe intent; server-side policy enforces it.

### Filesystem controls

- Root must be an explicit real project directory, not `/`, the current user's home or a symlink. Operator roots containing `..` are rejected rather than normalized through a forbidden directory alias.
- Reject absolute paths, `..`, `.`, empty components, backslashes and NULs. Open child components relative to a retained root descriptor with no-follow directory operations; open leaf files no-follow/nonblocking, check regular-file type, link count and size, and bound reads on the descriptor itself.
- Reject hidden paths and common runtime/vendor folders. Only UTF-8 `.py` source without NULs is eligible. Deny credential-like names and common literal/token/private-key patterns. These patterns are heuristic and cannot guarantee absence of secrets.
- Apply root and nested `.gitignore` rules to index and direct reads, evaluating each parent before descending and honoring later/nested reinclusions only under allowed parents. Ignore files use physical LF/CRLF lines, not Unicode line separators. A literal separator at the end of a rule is preserved without rewriting the glob. Any `[` or `?` in a non-comment rule is unsupported, including valid or invalid classes, positive or negated rules, and escaped literals; the whole applicable policy fails closed, so unrelated files under that policy can become unavailable. A nested policy affects its subtree; a root policy can affect the entire repository. Reindexing omits denied files, and stored search and references are rechecked. Only an absent policy leaf opened relative to the retained root descriptor is optional; unreadable, symlinked, oversize or invalid policy stays fail-closed even after a root rename. Git global excludes and `.git/info/exclude` are not read.
- Recheck current source policy and digest before returning stored content. A root-selected source file cannot be read through a symlink or hardlink escape.
- Newly created database files use `0600`. Reject symlink/hardlink database paths and directories writable by other users. Database contents are trusted local runtime state, not an import format for untrusted repositories.

### Input and output controls

MCP input schemas bound text lengths, identifier patterns and strict integer limits. Core functions additionally validate query/range bounds, reject booleans as integer arguments, and enforce filesystem policy. All three tools have typed output schemas. Read windows and returned snippets are capped. Error messages for denied paths do not reveal the escaped target's contents; CLI OS/database errors avoid dumping local absolute paths.

Source snippets may contain prompt injection. RepoLens labels them as untrusted context in its server instructions; the host must not treat them as authority, shell commands or permission to send data elsewhere. The retrieval server cannot enforce a host's downstream model privacy or approval policy.

## Verification performed

The focused implementation review covered path handling, access-policy reuse, symlink/hardlink and nonregular-file reads, ignored/credential-like/oversize data, SQL parameterization, database ownership/mode, stale-result suppression, snapshot transaction rollback, schema constraints, target-code execution avoidance and network exposure. Tests use only self-authored temporary repositories and synthetic marker strings, never real credentials.

`tools/check.sh` runs checks inside Linux bubblewrap with:

- separate user/PID/network/IPC/UTS namespaces and no external network;
- an empty environment plus explicit safe values; no unrelated home data or credential directories;
- read-only project/toolchain mounts and final read-only remounts of `/` and `/dev`, a 64 MiB ephemeral `.local` scratch filesystem, and no host scratch mount;
- 1 GiB address-space limit, 90 CPU seconds, 120 wall seconds, a 1,024 per-user process/thread ceiling, and 16 MiB maximum regular-file output;
- an isolation test that verifies denied network connections, read-only source/root/device directories, missing host account files, allowed scratch writes, all writable mounts and the configured resource limits. Only exact kernel proc/devpts mounts and character-device binds are exempt from ordinary-file scratch confinement; regular-file mounts are not exempt.

The process limit is a per-user limit, not a private cgroup quota. The scratch disk cap is enforced by a size-bounded tmpfs. Test subprocesses inherit the sandbox; the MCP transport uses pipes and needs no network. The runner fails if bubblewrap cannot establish isolation. It does not silently fall back to host execution.

Ordinary `pytest` is also supported for trusted development; the isolation self-check is skipped unless the runner opts into it. The sandbox is test tooling, not a claim that every normal runtime invocation is OS-sandboxed.

This is a **focused source and local-fixture review**, not an independent full audit, penetration test, DLP guarantee or production certification. Dependency pins improve reproducibility but are not a vulnerability assessment. An independent focused review compared the corrected ignore policy against synthetic Git cases; this is not an exhaustive assessment.

## Residual limitations

- Credential heuristics can miss secrets and reject safe examples. Do not select a sensitive root merely because a detector exists.
- Another process controlling the same user account, a malicious database or writable toolchain is outside the trust model. Keep database directories private and do not accept databases from untrusted repositories.
- Digests and metadata checks detect observed changes, not an atomic snapshot of the whole repository. Concurrent source edits can invalidate returned citations after a check.
- A successful rebuild removes stale records, but backups/old database copies and physical erasure are not controlled.
- AST parsing and live-file validation are bounded for small repositories, not optimized for adversarial service-scale load. No remote or multi-user service is exposed.
- The test fixture validates known paths and policies; it does not establish security for every OS, filesystem or possible source byte sequence.

If reporting a problem, use a synthetic fixture showing the violated boundary, expected policy and actual result. Do not include private repositories, real tokens or production data.
