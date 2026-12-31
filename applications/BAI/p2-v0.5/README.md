# BAI P2 v0.5 Scripture reference prototype

P2 adds a local Scripture panel below the existing three-section Traditional Chinese answer. M0, M1 and M2 use the same inference path and artifacts as v0.4. The browser continues to distinguish fixture text from live model output. P2 v0.4 is available independently for rollback.

## Corpus and provenance

The index uses eBible.org release `cmn-cu89t`, dated 2026-11-09, under the source's Public Domain designation. The version displayed is `cmn-cu89t@2026-11-09`, **新標點和合本（繁體）**. This is the identified modern-punctuation edition of the Chinese Union Version, not a transcription of the original 1919 printing or the Revised Chinese Union Version. Source wording is kept as supplied by the verse-per-line export, whose publisher removes notes and noncanonical headings. [eBible edition and license](https://ebible.org/bible/details.php?id=cmn-cu89t) · [Edition distinction](https://luna.dbs.org/bibles/CMNUNVT/html_chapterized/about.html)

The local SQLite file contains 31,021 records across 66 books and 1,189 chapters. The CAIF structural profile contains 31,104 positive verse addresses. All exported addresses match that profile, with **83 valid profile addresses absent from the edition export**. The prototype reports those as missing coverage. It performs no verse renumbering and makes no claim of complete address coverage.

| Artifact | SHA-256 |
| --- | --- |
| eBible VPL ZIP | `d20c9c66e077a5ffc6a932fe331d9efc35b28cd0a89bb833beb50b88fdc13985` |
| `cmn-cu89t_vpl.txt` | `61db81955db55845a2f3e44fbdfc59b96f92fa7502f507b1d21e5c56d3f1ccae` |
| Shipped SQLite file | `4405ff352c577374d05c9d49e1eda80bd57c64c17e05a303fb5d0ad69fbc34be` |

A local build is optional. The application ships with the indexed file and makes no network requests for Scripture.

```bash
curl -fL https://ebible.org/Scriptures/cmn-cu89t_vpl.zip -o /tmp/bai-cmn-cu89t-vpl.zip
.venv/bin/python -B applications/BAI/p2-v0.5/build_corpus.py /tmp/bai-cmn-cu89t-vpl.zip /tmp/bai-scripture.sqlite3
```

The importer checks both source digests and creates a new file. SQLite byte layout can depend on the tool version.

## Architecture and limits

The inference engine returns decoded text. The API retains it verbatim as `raw_response` and sends the same existing display sections plus an independent `scripture` array. The application does not persist questions or answers. The verifier detects references in prose, delegates address validation to the existing CAIF normalization capability, and queries a read-only SQLite index by book, chapter and verse. The browser inserts model output, labels, and verse text with text nodes.

The Scripture panel identifies the edition, shows available verses, and distinguishes invalid addresses, missing coverage, and unavailable indexing. Adjacent explicit quotations can match in full, match an excerpt, differ, or be inconclusive. Matching ignores punctuation and whitespace. A nearby marked paraphrase is reported as such. Since loose paraphrases, ambiguous attributions, discontinuous citations and some informal syntax may escape detection, the panel does not assess semantic accuracy, doctrine, or whether a reference supports an application. An alternate edition can legitimately differ in wording.

## Ubuntu launch and Windows browser

From the repository root, stop a previous P2 instance if it occupies port 8765, then launch v0.5.

```bash
overlay=/mnt/ai-models/bai-training/m2-support-v0.1
LD_LIBRARY_PATH="$overlay/nvml-595.91.07" \
  HF_HOME="$overlay/cache/hf" XDG_CACHE_HOME="$overlay/cache" TMPDIR="$overlay/cache" \
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  PYTHONPATH=/mnt/ai-models/bai-m1-e2a.3IiQTB/site \
  .venv/bin/python -B applications/BAI/p2-v0.5/server.py
```

Append `--fixtures` for a labeled CPU-only smoke test. The app binds to `127.0.0.1:8765`. In PowerShell, use the existing tunnel or start it with:

```powershell
ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18765:127.0.0.1:8765 CAIF-Ubuntu
```

Open `http://127.0.0.1:18765/`. Choose a model, submit a question, and expand **查看經文** under **經文查核**. References come from the answer actually generated. To roll back, stop v0.5 and substitute `applications/BAI/p2-v0.4/server.py` in the same launch command.

## Test report

```bash
.venv/bin/python -B -m pytest -q -p no:cacheprovider applications/BAI/tests capabilities/bible-reference-normalization/tests
```

**162 tests and 2 subtests passed.** A one-verse synthetic fixture exercises exact and partial matches, mismatch, paraphrase, and absent text. The shipped edition resolved Proverbs 11:13, Luke 10:27, Galatians 6:2, Acts 17:11 and 2 Timothy 3:16–17 in authored acceptance text without model generation. Tests also covered database failures, preservation of raw output, safe text-node rendering, three-model API selection, forwarded Host validation, and same-origin POST enforcement. The tokenizer and GPU inference were not needed. Live M0/M1/M2 behavior and the Windows browser were not retested for v0.5.
