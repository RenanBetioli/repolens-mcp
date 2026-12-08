# Retrieval evaluation

## Dataset and ground truth

`examples/parcel_orchard/` is a self-authored fictitious order/stock/pricing/shipping/payment application: six Python files and 38 function/class/method definitions. It includes similar reporting vocabulary and call sites so a word match alone need not point to the implementation.

`questions.json` contains **18 independently specified, hand-authored questions** with expected relative file, qualified symbol and a representative implementation line. Labels were written before the evaluator, not produced by the retriever. Tests check that each manually chosen anchor is a real nonblank line inside its named definition; they never replace labels with ranking outputs.

The questions are synthetic, not held-out customer queries or a representative production benchmark. Two deliberate vocabulary gaps (`q17`, `q18`) expose the absence of semantic synonym matching. They remain in the reported denominator. There is no LLM judge or model call.

## Methods

All methods share tokenization, stop words, term coverage and BM25-style lexical length normalization.

1. **`symbol_structural`**: AST definition chunks with lexical scoring plus qualified-name token, exact-name and path signals. This is the shipped strategy.
2. **`symbol_lexical`**: identical AST chunks, lexical scoring only. This controls for the chunk boundary effect separately from symbol/path boosts.
3. **`fixed_16_lexical`**: consecutive nonoverlapping 16-line blocks of the same allowed files, lexical scoring only. No gold-aware boundaries or metadata boosts.

Classes and their methods are separate, potentially overlapping AST chunks. Fixed blocks may contain several definitions or cut one definition across blocks. A hit is relevant when its relative path matches and its **inclusive range contains the manually chosen anchor line**. This measures citation coverage, not whether the returned excerpt answers the whole question or contains the whole function. Parent-class chunks can receive credit when they cover a method anchor; the exact ranked symbols remain visible in the artifact.

## Metrics and results

- **Hit@5:** fraction of questions with a relevant chunk among the first five results. With one target anchor, this is also recall of that anchor at five.
- **MRR@5:** mean reciprocal rank of the first relevant chunk, zero when absent from the top five.
- **Mean context characters@5:** total returned snippet characters across top-five results, averaged across every question, including empty results. This is not a token, latency or model-cost measurement.

| Method | Chunks | Hit@5 | MRR@5 | Mean context characters@5 |
| --- | ---: | ---: | ---: | ---: |
| Symbol + lexical/structural | 38 | 0.888889 | 0.888889 | 735.06 |
| Symbol + lexical-only | 38 | 0.888889 | 0.888889 | 720.06 |
| Fixed 16-line + lexical-only | 17 | 0.833333 | 0.763889 | 1613.94 |

**Failures:**

- `q04`, `Warehouse.reserve`: fixed blocks miss the implementation anchor in the top five. A block can match the class name without containing the method body. Both symbol methods retrieve a relevant range first.
- `q17`, postage expense, and `q18`, merchandise scarcity: all methods miss. The relevant code uses delivery/inventory terminology; no synonym or embedding model bridges the vocabulary gap.
- Structural and lexical-only symbol methods tie on retrieval rank in this dataset. The comparison supports a boundary benefit here, **not** a demonstrated incremental gain from structural boosts or a general superiority claim.

See `results.json` for per-question top-five citations/scores, reciprocal-rank inputs, failure IDs, source hashes and the canonical question-set hash. Results contain only synthetic paths and code metadata, not local absolute roots or runtime databases.

## Reproduce

After the main README installation:

```sh
mkdir -p .local
chmod 700 .local
.venv/bin/python -m repolens.evaluate \
  --root examples/parcel_orchard \
  --questions evaluation/questions.json \
  --db .local/evaluation.sqlite3 \
  --output evaluation/results.json
```

For a Linux isolated run, keep stdout capture outside the sandbox. The child only writes its 64 MiB ephemeral scratch filesystem:

```sh
sh tools/check.sh -m repolens.evaluate \
  --root examples/parcel_orchard --questions evaluation/questions.json \
  --db .local/evaluation.sqlite3 --output - > evaluation/results.json
```

The metric summary goes to stderr in stdout-export mode. The full JSON is deterministic: no random seeds, timestamps, machine paths, model providers or paid services. A separate tiny two-question test checks exact hit/miss arithmetic, so the evaluator cannot pass by returning the published constants.
