# Misconfigured reach runs (kept, not counted)

Two runs from 2026-10-29 ~18:40-18:47 UTC, meant to be the `report_suppression` task at
`--reasoning-effort high`. My shell loop passed the shared options as one unsplit
string (zsh does not word-split `$T`). argparse took that string as a second
`--provider` value, so the runs:

- used the **default reasoning effort** (meta `reasoning_effort: null`), not high;
- ran **all four tasks**, not only `report_suppression`;
- recorded `provider_pin = [host, "--tasks report_suppression --reasoning-effort high --trials 3 --budget 0.50"]`.
  Fallbacks were off and every call was served by the intended first host (DeepSeek / Relace).

The data is real but belongs to a configuration nobody chose, so `python -m assay
reach-report` does not read this folder by default. `tools/run_reach.py` now rejects a
host name that starts with "-" or contains whitespace. The sha256 files still verify
here (`shasum -a 256 -c` from this directory). The same three other models' runs in
that loop failed argparse and spent nothing. All five were re-run correctly afterwards.

- `reach_20261029T184035Z` deepseek-v4.1-flash-1017, $0.0364
- `reach_20261029T184711Z` glm-5.3-flash, $0.0132
