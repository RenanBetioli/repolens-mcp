# A complete context lookup

This transcript was produced by the installed RepoLens CLI against the bundled synthetic `examples/parcel_orchard` repository. It is not an LLM answer and does not contact a payment or shipping service.

## 1. Build the local snapshot

```sh
.venv/bin/repolens --root examples/parcel_orchard index
```

```json
{"files": 6, "symbols": 38, "syntax_errors": 0}
```

## 2. Locate the implementation

```sh
.venv/bin/repolens --root examples/parcel_orchard search "coupon percentage capped" --limit 1
```

The first result identifies `apply_coupon`, `pricing.py:9–13`:

```python
def apply_coupon(amount, percent):
    """Apply a percentage coupon, capped between zero and fifty percent."""
    if not 0 <= percent <= 50:
        raise ValueError('Coupon percentage outside range')
    return amount * (100 - percent) // 100
```

The result also contains its lexical/structural score and an explicit `truncated: false` flag. The score is a ranking signal, not a probability or confidence estimate.

## 3. Find syntactic occurrences

```sh
.venv/bin/repolens --root examples/parcel_orchard references reserve_stock --limit 3
```

Two occurrences are returned:

- `orders.py:2` — `from inventory import reserve_stock, release_stock` (`import`).
- `orders.py:16` — `return reserve_stock(on_hand, reserved, requested)` (`name`).

These are name occurrences, not a resolved call graph. An MCP host can obtain the same structured results through `search_code`, `read_file` and `find_references`; the host remains responsible for interpreting code and handling provider data sharing.

## 4. Check the retrieval boundary

Change a source file after indexing: stored results for that changed file are suppressed until the next rebuild. Attempting to read `../outside.py`, a symlink, hidden credential files or an oversized file is rejected. The test suite covers these negative cases through the source API and actual MCP subprocess calls.
