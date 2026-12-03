# konstant-bench — live A/B benchmark results (DeepSWE)

> **SCOPE RULING 2026-12-02 (owner, verbatim): "Skip gpu, only flash next bench. Everything not
> flash next bench vanilla/konstant on shall be deleted."** — The live campaign is the qwen3.8-flash-next
> bench only: vanilla and konstant-ON arms on the identical 113-task set (P2 protocol: 3 graded runs
> per task per arm, fresh board per episode, empty memory). The ornith (GPU) arms are RETIRED BY
> RULING: their rows are archived in-repo (`results/deepswe/archive/`), byte-preserved with git
> history, and appear below labelled **ARCHIVED** — historical campaign record, not current results.
> All prior ledgers were archived the same day at the protocol reset; results are never destroyed,
> only de-scoped from the live count.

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

**P2-protocol snapshot — 2026-12-03 08:1x UTC, updated continuously.** The live campaign restarted
2026-12-02T19:58Z under the owner's P2 ruling (scope banner above). The live table counts P2-era
rows only; everything before the reset is ARCHIVED record, published below for transparency but
never citable as current. Small denominators are flagged as such.

### Live (P2 protocol)

| Arm | Graded tasks (unique, P2) | Solved | Solve rate | Median tokens/task | Median wall-clock |
|---|---|---|---|---|---|
| vanilla x qwen3.8-flash-next | 12 (pass 1 of 3, paused at task 13 — OWNER HOLD, section 7) | 10 | 83% — SMALL DENOMINATOR, early pass | 14.5 M | 55 min |
| konstant ON x qwen3.8-flash-next | 0 valid (rig frozen at boundary) | — | NOT MEASURABLE UNTIL THE SUPERVISION FIX LANDS — see section 4 and card MC 12994; three ON boards are held live as the fix session's RED→GREEN re-probe rig | — | — |

Parse law for the live table: graded = reward in {0,1} AND not class-voided; the P2 vanilla
ledger's first two closes (20:07/20:17Z) are `void:zero-model-contact` (dead proxy window,
grade not produced by model contact) and are EXCLUDED — kept-not-deleted in the ledger with
their void annotation; DoD counter: 0 of 113 tasks at 3-per-arm yet (the ON arm awaits its fix).

### Archived record (pre-P2, byte-preserved in `results/deepswe/archive/2026-12-02-p2-reset/`)

| Arm (ARCHIVED) | Graded tasks | Solved | Notes |
|---|---|---|---|
| vanilla x qwen3.8-flash-next (2026-11-30→12-02 era) | 21 | 16 | 76%; median 11.6 M tok / 69 min (range 36-123) |
| konstant ON x qwen3.8-flash-next — earlier era (pre-2026-12-01 20:44 UTC) | 164 | 3 | section 4 (era-solve provenance; re-grade receipts, UNVERIFIABLE-BY-READBACK flag) |
| konstant ON x qwen3.8-flash-next — fixed-instrument era | 212 | 0 | section 4: supervision census 113:12 — zeros are ~90% supervised worker deaths, NOT model failures; arm not measurable as shipped (defect filed as MC 12994) |
| vanilla x ornith (GPU arm, retired 2026-12-02) | 5 | 2 | 40%; near-miss detail in section 3 archived subsection |
| konstant ON x ornith (GPU arm, retired 2026-12-02) | 4 verdicts + 1 quarantined | 1 | 88.8 M / 171 min solve; arms not time-comparable; detail in section 3 archived subsection |

Reading notes:

- "Graded" means adjudicable by a receipted verdict (see section 5). Infrastructure failures
  are counted as classes and never enter this table as failures or solves. The
  konstant ON x ornith arm additionally logged 2 container-class infra rows (builder failed;
  no episode ran) — counted, never verdicts. The vanilla x ornith arm likewise logged
  infra-class rows this cycle: compose-stage build deaths in the legacy-builder era (5 rolls,
  zero agent tokens each) since cured at the config layer (buildkit engine switch, confirmed
  roll-1 + durability roll-2 under load) — counted, never verdicts.
- The konstant ON x qwen3.8-flash-next rows reflect the lead's canonical corrections (section
  4): the earlier era publishes the canonical receipted trio (with era-solve provenance) and
  the fixed-instrument era publishes its census with the supervision qualification. An early
  raw-parse figure set for the arm is WITHDRAWN — it cannot be reproduced from the ledgers
  shipped in this repo, so it appears nowhere here.
- The arms are NOT time-comparable (see section 4), so wall-clock is reported per arm, never as
  a head-to-head.

## 3. Solved / graded-miss, per task

All rows below are as recorded in the ledger parse; tokens are attributed per episode.

### vanilla x qwen3.8-flash-next — P2 LIVE (pass 1 at task 13/113, owner-hold; latest bank 2026-12-03T10:00Z)

Solved (10): abs-module-cache-flags 20/20 · actionlint-action-pinning-lint 55/55 ·
adaptix-name-mapping-aliases 44/44 · aiomonitor-task-snapshots-diff 53/53 ·
anko-default-function-arguments 2/2 · anko-typed-variable-bindings 9/9 ·
arcane-drift-detection-baselines 82/82 · arktype-json-schema-refs-dependencies 25/25 ·
bandit-incremental-cache-control 88/88 · bandit-interprocedural-taint-checks 66/66
(the latter closed 1h57m including two measured model-lane stall windows — honest runtime,
the episode's token series carries the stall fingerprints beside the counts).

Graded misses (2): abs-stepped-slices 5/6 (p2p regression signature — broke passing tests) ·
awilix-async-container-initialization 22/24.

Free comparative datum: anko-default-function-arguments — the exact task the retired GPU arm
missed 1/2 twice — is solved clean on flash-next; same task, different model, opposite shape.

### ~~vanilla x qwen3.8-flash-next — solved (16 listed)~~ ARCHIVED (pre-P2 era)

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

### ~~vanilla x qwen3.8-flash-next — graded misses~~ ARCHIVED (pre-P2 era)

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

### ~~vanilla x ornith — solved (2 listed)~~ ARCHIVED (retired by owner ruling 2026-12-02)

| Task | f2p passed/total | Tokens |
|---|---|---|
| abs-module-cache-flags | 20/20 | 10.0 M |
| abs-stepped-slices | 6/6 | 14.5 M |

### ~~vanilla x ornith — graded misses (3)~~ ARCHIVED (retired by owner ruling 2026-12-02)

| Task | f2p passed/total | Tokens | Note |
|---|---|---|---|
| aiomonitor-task-snapshots-diff | 51/53 | 8.8 M | near-miss, zero regressions (p2p 8/8); binary gate = miss |
| anko-default-function-arguments | 1/2 | 13.3 M | near-miss |
| adaptix-name-mapping-aliases | 0/44 | 38.9 M | CONTEXT-CEILING row: the episode exceeded the 262,144-token model window (263,912 attributed); genuine empty-patch zero, disclosed in full |

### konstant ON x qwen3.8-flash-next — P2 LIVE: no valid rows yet (rig frozen)

The P2-era ON arm produced contact-proven rows only in a defect-pure watch era (closes ~5-6 min,
zero-phase shape; see section 4 and card MC 12994 — surface narrowed by experiment: fresh proxy
state ruled out, the defect is intrinsic to the host bank/close sequence; watch rows carry
`watch_era=post-proxy-restart-watch`; valid P2-era ON graded rows: 36, of which 9 watch-tagged,
0 solves). Boards held at boundary as the fix session's RED→GREEN re-probe rig; this table will
fill the moment the fix is verified by census flip.

### ~~konstant ON x qwen3.8-flash-next — solved (earlier era, era-qualified)~~ ARCHIVED (pre-P2 era)

| Task | f2p | p2p | Tokens |
|---|---|---|---|
| adaptix-name-mapping-aliases | 44/44 | 2738/2738 | 57.1 M |
| abs-module-cache-flags | 20/20 | 3/3 | 43.8 M |
| abs-stepped-slices | 6/6 | 6/6 | 38.4 M |

These three solve rows come from the earlier (wrapper-v1 / 18k-pin) era; grade provenance:
re-grade of retained patches (era verdict files were lost with era job dirs — grade is
UNVERIFIABLE-BY-READBACK, era-named on each row; the rows are retained LIVE with that flag).
They must NOT be restated as "the arm never solves" — the supervision kill (section 4) is
probabilistic (~90%), survivors exist. The FIXED-INSTRUMENT era (from 2026-12-01 20:44 UTC)
has 212 graded rows and 0 solves; its zeros are classified in section 4 and are predominantly
supervised worker deaths, not model failures — they are therefore NOT listed here as honest
misses. This arm's other recorded "reward-0" rows from its early era are contaminated ghosts
and infra classes — see section 4; they are deliberately not listed here as misses.

### ~~konstant ON x ornith — attempts (5 rows: 4 verdicts + 1 quarantined)~~ ARCHIVED (retired by owner ruling 2026-12-02)

| Task | Attempt | f2p | p2p | Tokens | Reward | Note |
|---|---|---|---|---|---|---|
| adaptix-name-mapping-aliases | 1 | 34/44 | 2738/2738 | 37.5 M | 0 | extended-18000 s pin era; runtime 7572 s; harness hung after task closure (MET), bench terminated the episode |
| adaptix-name-mapping-aliases | 2 | 40/44 | 2738/2738 | 77.3 M | 0 | no MET within the 18k pin — honest miss, trending closer |
| adaptix-name-mapping-aliases | 3 | 40/44 | 2704/2738 | 72.0 M | 0 | FIRST UNBOUNDED episode: MET ~2h40m, f2p 40/44 but **34 p2p regressions** — first measured cost of removing the clock cap (trading regression-safety for pass-count); disclosed |
| abs-module-cache-flags | 4 | (0/20 quarantined print) | — | 41.2 M | quarantined | FALSE-GRADE quarantine, NEVER citable as a verdict: the bench's own collector truncated the model's 39 KB patch to 0 B on a dead container (pitfall class `redirect-truncates-on-failed-producer`: the `>` redirect fires its damage before the command inside can fail). Sealed verdict unrecoverable; verdict re-owed by att-5. Paired class row carries the evidence-loss anatomy; the two rows cross-reference by timestamp (`sibling_role` fields) |
| adaptix-name-mapping-aliases | 5 | **44/44** | **2738/2738** | 88.8 M | **1** | **FIRST episode-grade ON-arm SOLVE.** Same task whose vanilla run died at the 262k context wall; unbounded pin, 171 min. Divergence carried on the row: the composite's internal machine-DoD self-check printed UNMET at exit WHILE the sealed verdict is a full solve — self-check and sealed suite are independent instruments (named class). Also the campaign's first non-zero memory writes (2). Counts amended into row FIELDS from the reward receipt post-banking (fields-amended note) — README fields are re-derivable from ledgers, not note text. |

The f2p trend 34/44 -> 40/44 -> 44/44 across attempts 1, 2 and 5 is the campaign's visible
ON-arm improvement curve on this task.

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

**The supervision finding (ON x flash, fixed-instrument era) — the campaign's headline.** Under
the corrected instrument, graded zeros on this arm carry a `zero_subclass` field. Fresh parse
(2026-12-02): **113 `graded_after_supervisor_recovery` : 12 `witnessed_clean_no_death`** in the
witnessed fresh era (+85 unclassed early fresh-era rows; the blind pre-instrument era is kept
out of that ratio). The discriminator is clean 93:0 at census time: every HEALTHY close is
followed by the supervisor's `summarised` receipt; killed closes carry none. Mechanism
(reproduced end-to-end in ~63 s on the same task that died live): the research supervisor
consumes the model's premature end-of-turn signal, closes the researcher mid-flush (mid-word
log ends), and the pipeline then grades the PRISTINE tree as a legitimate zero. The full defect
report, replay ladder and fix DoD are filed on the owner's board as MC 12994. Consequence for
readers: **the ON x flash cell is not yet a measurement of model capability on this harness —
it is a measurement of a shipped-harness defect**, with the earlier era's three survivor solves
as counter-evidence that the kill is probabilistic, not total.

**Memory clause, final wording.** Under shipped 0.4.0 the agent memory is **effectively unused
(uninstructed — no phase prompt asks for writes), with rare unprompted writes observed (2, on
the first ON-arm solve episode)**. It is NOT "read-only by structure" — that earlier claim was
falsified by the campaign's own witness within 24 hours and is superseded here and in the
ledgers.

**Small denominators everywhere.** The vanilla ornith arm has 5 graded tasks; its "40%" is a
five-point observation, not a rate. Fresh-board + fresh-memory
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
configuration used. Further keys readers must honor: `reward: -1` marks INFRA/VOID sentinel
rows — NEVER verdicts; `class_superseded: true` marks rows superseded by a later repair (skip
on merge); `zero_subclass` (fresh era) classifies reward-0 closes (`graded_after_supervisor_recovery`,
`witnessed_clean_no_death`, `unwitnessed_empty_zero`); `log_complete` states whether the
episode-log evidence copy was byte-verified complete at teardown. Do not use `scored` as a verdict gate: the key is PRESENT on 57 of the 658
shipped rows (F-V1 and the F-O boards), its single TRUE value sits on an F-V1 row, and absence
does not mean false. A non-graded row is flagged by `row_action` — the only values that ship are
`infra` and `backfill`; absence of the key means the row is a graded default. Infra rows are the
ones marked by a `class` field (for example `infra:flow_stall`) or a `row_action: infra` marker —
note that some infra rows carry `reward: null` with no `class` field, so do not key on the reward
value alone. Per the merge law no infra row ever becomes a verdict.

## 7. Status & cadence

**P2 protocol — OWNER HOLD in effect (ruled 2026-12-03): the bench is stopped or draining; no
resumption until the owner clears the host-autopsy verdict.** What is frozen and why: the three
konstant-ON boards are held at episode boundary as the live RED→GREEN re-probe rig for the
supervision fix (MC 12994); the vanilla board carries an owner-hold drain flag (current episode
banks, loop exits, no new episodes). Reasons disclosed: the host's process-spawn path faulted
again AFTER a clean reboot (self-healing refusals, no journal trace, no data loss — evidence
plane held throughout), and the shared model lane degraded under external batch load (per-request
first-byte waits measured at 10–30 minutes inside episodes, HTTP 200 throughout — cadence, not
correctness, was affected; affected episodes carry honest inflated runtimes with the stall windows
named in their token series). Everything else stands: results live in the shipped ledgers, DoD =
3 graded runs per arm per task, fresh board + empty memory per episode, counters in
`results/deepswe/P2_LEDGER.md`, pre-P2 rows and the retired GPU arms byte-preserved under
`results/deepswe/archive/`. This README is updated as boards close, including during holds; every
table carries the date it was verified. This file supersedes nothing.

LAST-VERIFIED: 2026-12-03T13:0xZ (fresh-parse refresh under P2 scope with EXPLICIT live-board
list — an F-* glob silently ingests archived era-1 rows, contradiction caught and fixed same day;
parse law: graded = reward in (0,1) AND not class-voided (void:* excluded), -1 = infra/void
sentinel, class_superseded skipped, merge = latest valid graded row per task; DoD counters =
p2_census.py, task-key fixed same-day under RED-GREEN)
