# konstant-bench — live A/B benchmark results (DeepSWE)

## 1. What this repo is

This repo shares, while it is still running, the results of an A/B benchmark of an AI
coding-agent harness — "konstant 0.4.0" — against a vanilla (plain-model) baseline, on the
DeepSWE suite (datacurve.ai): 113 long-horizon software-engineering tasks, run through the
suite's official runner (pier 0.3.1-git). Two models are tested, qwen3.8-flash-next and
ornith (vLLM 262k), each in three passes per arm — the planned frame is 2 models x 3 passes x
2 arms = 12 boards; the pass-1 boards are live (see `docs/BOARD_MAP.md`). The "vanilla" arm
runs the model with the runner's native clocks (agent 10800 s). The "konstant ON" arm runs the
same model through the konstant 0.4.0 composite (gate.max_cycles=1, machine-DoD wrapper v1,
code-tier routing, no agent clock cap per owner ruling). Every number below is either
re-derivable from the board ledgers in this repo or is carried explicitly as the lead's
canonical correction (section 4); nothing here is estimated.

## 2. RESULTS SO FAR

**Mid-campaign snapshot — 2026-12-01, updated continuously.** The campaign is RUNNING; these
are partial denominators, not final scores.

| Arm | Graded tasks (unique) | Solved | Solve rate | Median tokens/task | Median wall-clock |
|---|---|---|---|---|---|
| vanilla x qwen3.8-flash-next | 21 | 16 | 76% | 13.9 M | 69 min (range 35-122 min) |
| vanilla x ornith | 2 | 2 | 100% | 12.2 M | 27.5 min |
| konstant ON x qwen3.8-flash-next | 3 | 3 | see section 4 | 57.1 M / 43.8 M / 38.4 M per solve (no median reported) | not reported |
| konstant ON x ornith | 1 | 0 | 0% | not reported | not reported (one attempt ended under the extended 18000 s pin — see section 4) |

Reading notes:

- "Graded" means adjudicable by a receipted verdict (see section 5). Infrastructure failures
  are counted as classes and never enter this table as failures or solves. The
  konstant ON x ornith arm additionally logged 2 container-class infra rows (builder failed;
  no episode ran) — counted, never verdicts.
- The konstant ON x qwen3.8-flash-next row reflects the lead's canonical correction (section
  4): the only record this document publishes for that arm is the canonical receipted trio.
  An early raw-parse figure set for the arm is WITHDRAWN — it cannot be reproduced from the
  ledgers shipped in this repo, so it appears nowhere here.
- The arms are NOT time-comparable (see section 4), so wall-clock is reported per arm, never as
  a head-to-head.

## 3. Solved / graded-miss, per task

All rows below are as recorded in the ledger parse; tokens are attributed per episode.

### vanilla x qwen3.8-flash-next — solved (16 listed)

| Task | f2p passed/total | Tokens |
|---|---|---|
| abs-stepped-slices | 6/6 | 4.5 M |
| actionlint-action-pinning-lint | 55/55 | 14.1 M |
| adaptix-name-mapping-aliases | 44/44 | 19.3 M |
| aiomonitor-task-snapshots-diff | 53/53 | 9.6 M |
| anko-default-function-arguments | 2/2 | 17.5 M |
| anko-typed-variable-bindings | 9/9 | 11.6 M |
| arcane-drift-detection-baselines | 82/82 | 20.2 M |
| arktype-json-schema-refs-dependencies | 25/25 | 23.7 M |
| bandit-incremental-cache-control | 88/88 | 19.7 M |
| bandit-interprocedural-taint-checks | 66/66 | 13.8 M |
| boa-hierarchical-evaluation-cancellation | 17/17 | 33.9 M |
| cattrs-partial-structuring-recovery | 69/69 | 13.2 M |
| cliffy-config-file-parsing | 37/37 | 10.1 M |
| dasel-html-document-format | 146/146 | 8.4 M |
| dateutil-rfc5545-timezone-interop | 67/67 | 10.8 M |
| drizzle-orm-window-function-builders | 130/130 | 19.0 M |

### vanilla x qwen3.8-flash-next — graded misses

| Task | f2p passed/total | Tokens |
|---|---|---|
| abs-module-cache-flags | 13/20 | 3.8 M |
| awilix-async-container-initialization | 23/24 | 9.5 M |
| bandit-structured-nosec-directives | 69/69 | 10.6 M |
| clack-async-autocomplete-options | 79/82 | 9.1 M |
| csstree-shorthand-expansion-compression | 72/79 | 10.5 M |

Note: this arm's 21 graded tasks are now fully itemized — the 16 solved and 5 graded misses
listed here complete the denominator (verified against the shipped F-V1 ledger). This arm also
logged infra-class rows: infra:html_reset x8 — counted, never verdicts.

### vanilla x ornith — solved (2 listed)

| Task | f2p passed/total | Tokens |
|---|---|---|
| abs-module-cache-flags | 20/20 | 10.0 M |
| abs-stepped-slices | 6/6 | 14.5 M |

No graded misses recorded for this arm so far.

### konstant ON x qwen3.8-flash-next — solved (canonical, receipted)

| Task | f2p | p2p | Tokens |
|---|---|---|---|
| adaptix-name-mapping-aliases | 44/44 | 2738/2738 | 57.1 M |
| abs-module-cache-flags | 20/20 | 3/3 | 43.8 M |
| abs-stepped-slices | 6/6 | 6/6 | 38.4 M |

Honest graded failures (receipted reward-0 with a real patch): 0. This arm's other recorded
"reward-0" rows from its early era are contaminated ghosts and infra classes — see section 4;
they are deliberately not listed here as misses.

### konstant ON x ornith — honest misses (both attempts of one task)

| Task | Attempt | f2p | p2p | Tokens | Note |
|---|---|---|---|---|---|
| adaptix-name-mapping-aliases | 1 | 34/44 | 2738/2738 | 37.5 M | ended under the extended 18000 s pin: runtime 7572 s; per the row's own note the harness hung after task closure (MET) and the bench terminated the episode |
| adaptix-name-mapping-aliases | 2 | 40/44 | full | 77.3 M | honest miss, trending closer |

These two are real model attempts with receipted grades: the model ran, submitted a patch, and
missed the bar — an honest miss. The f2p trend 34/44 -> 40/44 across the two attempts is the
campaign's first visible ON-arm improvement signal.

## 4. Honesty — what this snapshot does NOT prove

Read this before quoting any number above.

**The flash konstant ON arm has 3 receipted solves and ZERO honest graded failures so far.**
That is not a perfect arm — it is an arm that has barely been measured. Its early era was
consumed by infrastructure failures: infra:flow_stall x193, infra:orphan_swept x80,
infra:verifier_did_not_run x69, infra:verifier_build_fail x62, infra:container x47,
infra:silent_apt x1. These are counted as infra classes, never as verdicts: they mean the
harness or its verifier lane died, not that the model failed. The lead's scoped disclosure,
verbatim: "no true verdict-zero grade has yet been produced by the FLASH konstant ON arm; its
verifier lane delivered no clean receipt until the flow cure (2026-12-01)". As of this snapshot
that disclosure still stands: 3 solved, 0 honest misses.

**The ghost-row rule.** The raw parse of that arm contained 161 reward-0 "ghost" rows — empty
patch, no receipt — from the flow-stall era. They are NOT cost-free: 128 of the 161 carry
nonzero attributed tokens, the largest is 44.2 M, and the era burned 123.8 M attributed tokens
in total — wasted spend, disclosed here rather than concealed. The law is unchanged and stands
with the cost figure: these rows are superseded by appended infra class-rows sharing the same
task+attempt key, must be joined out, and are NEVER counted as verdicts (empty patch, no
receipt, class-joined). The early raw-parse stats for this arm are WITHDRAWN from this document
entirely: they cannot be reproduced from the ledgers shipped in this repo. The campaign's
instrument caught the ghost era before any false verdict joined the merge; that era's apparent
throughput was a mirage.

**The arms are NOT time-comparable, by design.** The clock law, stated precisely: no AGENT cap
on the konstant arm by owner ruling; verifier and build steps keep native 1800 s timeouts. The
vanilla arm runs native clocks throughout (agent 10800 s). Early konstant-ON episodes ran under
an extended 18000 s agent pin — the ON x ornith attempt above is one — before the uncapped law
took effect (owner ruling 2026-11-30, active from ep-8); those pins are visible in the `identity`
field of the shipped rows. A wall-clock or "efficiency" comparison between the arms is invalid —
report per-arm cost side by side, never as a race.

**Small denominators everywhere.** The ornith arms have 2 and 1 graded tasks respectively; their
"100%" and "0%" are two-point and one-point observations, not rates. Fresh-board + fresh-memory
law applies per task, with unbounded clock per owner ruling 2026-11-30 (active from ep-8).

**Unverified items are marked as such** — see the note in section 3 — and are never smoothed
into the tables.

## 5. How results are derived

- **Ledgers.** Every episode writes one JSONL row to its board ledger:
  `results/deepswe/boards/<BOARD>/rows.jsonl` (and `results/deepswe/O-V1/rows.jsonl` for the
  ornith vanilla board). These are the primary record; this README is downstream of them.
- **Merge law.** Latest graded row per task wins the verdict; infra rows are classes, never
  verdicts. Infra class-rows are appended over (and supersede) the ghost rows they replace —
  see section 4.
- **Tokens.** Attributed tokens, measured proxy-side per request (see `benchpro/token_proxy.py`),
  plus wall-clock per episode, on both arms.
- **Receipted grades.** Verdicts come from the suite's own tests run by the official runner
  (pier 0.3.1-git): f2p (fail-to-pass) and p2p (pass-to-pass) counts per episode, as visible in
  the ledger's `f2p_passed`/`f2p_total` and `p2p_passed`/`p2p_total` fields. A verdict is only
  citable when the grade is receipted — a real patch, tests actually run. An empty patch or a
  verifier that never ran produces an infra class, not a zero.

## 6. Repo layout and how to read a board ledger

```
benchpro/                       runner, arm definitions, grading, token proxy, aggregation
                                (key files: arms.py, grade.py, run_cell.py, token_proxy.py,
                                 konstant_on.py, aggregate.py, report.py)
docs/BOARD_MAP.md               authoritative board-naming map: directory vs model, arm,
                                pass and status — the naming is documented there
results/deepswe/deepswe_tasks_113.txt    the 113-task DeepSWE task list
results/deepswe/boards/<BOARD>/rows.jsonl per-board episode ledgers
                                boards shipped: F-V1, F-O1 .. F-O10, O-O1
                                (naming per docs/BOARD_MAP.md: F = flash model host,
                                 O = ornith model host, -V = vanilla arm, -O = konstant-ON;
                                 F-O9 and F-O10 are frozen era boards retained as
                                 auditable history, their scope re-homed to survivors)
results/deepswe/O-V1/rows.jsonl ornith vanilla ledger (a known path divergence: this board
                                lives outside boards/, pending tree normalization)
LEDGER.md                       project ledger — its rows cover an earlier phase of this
                                project, pre-dating the DeepSWE boards above
tests/                          unit tests for the arms, grading and campaign code
```

**Reading one row.** Each ledger line is one episode attempt. Key fields: `task`, `attempt`,
`ts_utc`, `reward` (1 = solved, 0 = graded miss, null = no verdict), `f2p_passed`/`f2p_total`
and `p2p_passed`/`p2p_total` (the receipted test counts), `tok_total` (attributed tokens),
`runtime_s` (wall-clock), and on ON-arm rows an `identity` string pinning the exact harness
configuration used. Do not use `scored` as a verdict gate: the key is PRESENT on 57 of the 658
shipped rows (F-V1 and the F-O boards), its single TRUE value sits on an F-V1 row, and absence
does not mean false. A non-graded row is flagged by `row_action` — the only values that ship are
`infra` and `backfill`; absence of the key means the row is a graded default. Infra rows are the
ones marked by a `class` field (for example `infra:flow_stall`) or a `row_action: infra` marker —
note that some infra rows carry `reward: null` with no `class` field, so do not key on the reward
value alone. Per the merge law no infra row ever becomes a verdict.

## 7. Status & cadence

The campaign is RUNNING. There is no deadline. This README and the board ledgers are updated as
boards close; every table carries the date it was verified. This file supersedes nothing.

LAST-VERIFIED: 2026-12-01
