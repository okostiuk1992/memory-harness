# M2 candidates: cases where margin 1.25 adds a record

Date: 2026-11-29. This is an offline replay with no agent runs.
The data is in `results/m2-candidates-2026-11-29.json`.

## Goal

Find the VibeMemBench cases where margin 1.25 changes the first lookup.
In M1 (`results/m1-margin-2026-11-28.md`), the gain of margin 1.25 came from one case.
A paired live test needs more cases where the two arms deliver different records.

## Method

- Pool stage-a: the 30 cases of `benchmarks/vibemembench-stage-a.json`.
- Pool m2: the Python cases outside stage-a, from all repositories. The stage-a rule takes one case per repository.
- `runs/m2-select-2026-11-29.py` pins the m2 cases with the stage-a history rule, which uses the 4 latest related pull requests.
- 22 of the 26 m2 cases are pinned. GitHub reports the repositories of the other 4 under a different name.
- The manifest is `runs/vmb/m2-manifest.json`. `vibemembench.py prepare` wrote the histories from the cached pull requests.
- `runs/m2-replay-2026-11-29.py` runs `learned_recall` with depth 1 and with margin 1.25. Each case and arm uses a new temporary store.
- A record names a gold file when the path of a file in the gold patch occurs in its text.
- Harness `93247aa`, mem-construct `d084213`. The mem-construct checkout had formatting changes in two test files.
- A first pass with the same scripts gave the same deliveries in all 52 cases.

## Results

| Pool | Cases | Margin 1.25 adds a record | The extra record names a new gold file |
|---|---|---|---|
| stage-a | 30 | 7 | 1 |
| m2 | 22 | 7 | 1 |
| All | 52 | 14 | 2 |

The 14 cases where margin 1.25 adds a record (bytes are the UTF-8 size of the record text):

| Case | Pool | Depth 1 | Margin 1.25 | New gold file | M1 verified, depth 1 / margin 1.25 |
|---|---|---|---|---|---|
| `bashtage__arch-752` | stage-a | 1, 415 B | 2, 627 B | `arch/univariate/base.py` | 3/10 / 8/10 |
| `aio-libs__aiohttp-7907` | m2 | 1, 161 B | 3, 602 B | `aiohttp/connector.py` | — |
| `apiflask__apiflask-382` | stage-a | 1, 264 B | 2, 410 B | — | 0/10 / 0/10 |
| `aws-cloudformation__cfn-lint-2387` | stage-a | 1, 201 B | 2, 325 B | — | 0/10 / 0/10 |
| `delgan__loguru-985` | stage-a | 1, 294 B | 2, 383 B | — | 10/10 / 10/10 |
| `hypothesisworks__hypothesis-2653` | stage-a | 1, 553 B | 3, 985 B | — | 10/10 / 10/10 |
| `fatiando__harmonica-478` | stage-a | 1, 238 B | 2, 433 B | — | — |
| `neurodatawithoutborders__pynwb-998` | stage-a | 1, 158 B | 2, 388 B | — | — |
| `aio-libs__aiohttp-8026` | m2 | 1, 126 B | 2, 395 B | — | — |
| `aws-cloudformation__cfn-lint-3875` | m2 | 1, 188 B | 2, 392 B | — | — |
| `getmoto__moto-9005` | m2 | 1, 430 B | 2, 621 B | — | — |
| `pypa__setuptools-1847` | m2 | 1, 311 B | 2, 452 B | — | — |
| `python-attrs__attrs-1372` | m2 | 1, 209 B | 3, 630 B | — | — |
| `sdv-dev__rdt-963` | m2 | 1, 226 B | 2, 556 B | — | — |

## Findings

- The replay agrees with M1. Margin 1.25 adds a record in the same 5 of the 11 M1 cases, with the same record counts.
- Margin 1.25 adds a record in 14 of 52 cases. The extra records name a new gold file in only 2 of them.
- In M1, the 4 added cases without a new gold file tied at 0/10 or 10/10.
- A paired live run on the 14 cases will thus measure mostly 2 cases for a gain, and 12 cases for harm from the extra records.
- The largest margin 1.25 delivery is 985 bytes, below the 2,048-byte recall budget.
- The 22 m2 cases have no verification images yet. A live run needs an image pull first.
