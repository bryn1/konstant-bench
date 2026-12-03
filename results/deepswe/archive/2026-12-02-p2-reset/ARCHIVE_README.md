# ARCHIVE — 2026-12-02 P2 RESET (owner ruling, via lead)

Owner ruling (verbatim): "I want you to make sure konstant on works and vanilla works. Skip
gpu, only flash next bench. Everything not flash next bench vanilla/konstant on shall be
deleted" + prior "Everything old deleted with results saved". This directory IS the
results-saved half: byte-preserved ledgers of the deepswe flash-next ON-campaign era.

WHAT IS HERE
- F-O{1..5}.rows.jsonl, F-V1.rows.jsonl, O-O1.rows.jsonl — every live rows.jsonl at reset
  time, git-MOVED (history follows the rename; bytes unchanged).
- boards-retired/O-O1/ — retired GPU-board working dir (no relaunch; owner: skip gpu).
- (O-V1 note: the dir held NO rows.jsonl when the reset ran; its untracked working leftovers
  vanished ~19:36–19:51Z unattributed — provenance open, see HOST_CHANGELOG.)

ERA LAW (read before parsing)
- Rows carry era-dependent semantics: the class labels (researcher_stall, flow_stall...) and
  the zero_subclass taxonomy changed mid-file; pre-2026-11-29 era rows were graded under
  wrapper-v1/unbounded configs; the class=superseded rows carry era-default -1 twins (a
  dedup-inversion restoration is annotated in-class). `class` rows are infrastructure events,
  NOT grades — never count them into any solved/zero statistic.
- PARSE LAW: LIVE graded rows = rows WITHOUT a `class` field; solved = reward==1 among LIVE;
  the 3 solved are 2026-11-30/12-01 era (wrapper-v1 era solves; the fresh-parse era solved
  ZERO). Superseded twins must be excluded (dedup law: compare GRADES before superseding).
- Final era parse (fresh, 15:4xZ, committed 3bc9aee): 850 rows / 436 LIVE / 3 solved /
  infra 414; SR 172 : clean 22 : unwitnessed 225(era) : None 17(era).
- The day's mechanism findings ride with these rows: DAY_IN_2026-12-02.md,
  research_death_class.md, HOST_CHANGELOG.md (jams, boot-spiral, the 2x2 close law).

LIVE LEDGERS RESTARTED EMPTY: first row after reset = P2 row 1 (P2 protocol: flash-next only,
arms konstant-ON × vanilla, same 113-task set, DoD 3 graded per arm per task).

## FINAL O-ARM CENSUS — closing artifact of the GPU-bench era
Era: deepswe-GPU-ornith 2026-11-30 -> 2026-12-02T20:46Z, retired by owner P2 ruling ("Skip gpu,
only flash next bench..."). Census + graceful-shutdown record authored by agent-22 (GPU engineer),
delivered as session message 2026-12-02T20:4xZ — that message is this section's artifact; commits
ddcd968+742f927 (final row), 321a568 (container zero), 77ae195 (O-V1 md5-archive).

VANILLA (O-V1): 11 graded rows / 6 tasks + 5 infra. Solves: abs-module-cache-flags 20/20,
abs-stepped-slices 6/6. Near-misses: aiomonitor 51/53; anko-default 1/2 TWICE (identical 0.9917
partial — deterministic one-test gap, re-rolls do not move it); adaptix CONTEXT-CEILING
263,912 > 262,144 (arm-shape wall datum). SOLVE_COUNTS 1/3, 1/3, 0/3 x4.
ON (O-O1): 5 graded / 2 tasks + 1 quarantined + 1 infra. adaptix trajectory 34/44 -> 40/44 ->
40/44+34reg -> **att-5 SOLVE 44/44 + 2738/2738 (era's only cross-arm win: ON solved where
vanilla died at the context wall — clock+memory-architecture asymmetry)** -> att-6 39/44
zero-regressions (8h12m unbounded) -> att-7 infra (seat-reboot collateral end-to-end, host-model
self-corrected). abs-module att-4 FALSE-GRADE quarantined (collector truncation; verdict paid by
the att-5 SOLVE). SOLVE_COUNTS 1/3.
MECHANISM LEGACY: att-5/att-6 = sealed walking-patient specimens of the supervision-close class
(2x2 three cells populated) — load-bearing in MC 12994 (still OPEN on the flash ON arm).
INSTRUMENT LEGACY: buildx cure (builder-disjoint eras proven), family-scoped gate successor,
witness-v2, truncation-guard + stateless collector (reap-proof twice), launch-survival-per-surface,
blast-radius-by-probes, audit-after-touch. UNFULFILLED OBLIGATIONS (named, not silent): early-capture
RED live-fire (runner fix 0eb1886 banked un-fired); vanilla token-vocab spot-check debt (742f927).
Corrections with message-artifacts: att-7 --rm theory, host-model vm100->VM350-native, ep-7 vocab.

RESET OVERSEER CORRECTION (lead, 2026-12-03T13:0xZ): the original reset moved 8 ledgers but
MISSED the era-1 boards F-O6..F-O10 (five ghost-era ledgers, last rows 2026-12-01) still sitting
in live glob paths — a silent-contamination trap for any F-* glob parse, caught by the 08:05Z
refresh parse contradicting the census (95 vs 36 graded ON rows). Moved here byte-preserved,
same law. The live-board set is now EXPLICIT everywhere it is referenced: F-V1, F-O1, F-O3, F-O4
(plus F-O2/F-O5 shed, ledgers empty). Lesson line for the ledger: an archive sweep must enumerate
from the FILESYSTEM, not from the operator's list of live boards.

COMPLEMENT LAW (agent-20, same exchange): 'a census enumerates from an explicit board list, not
from a filesystem glob' — his p2_census always used the explicit dict; the glob that ingested
ghost-era rows was a lead hand-parse. The two laws are one mechanism seen from two ends: an
ARCHIVE must FIND what exists (filesystem enumeration); a CENSUS must COUNT only what is live
(explicit list). Missing either half contaminates silently, in opposite directions.

PRUNE BATCH 3 (owner ruling 2026-12-03, verbatim: 'I want everything other than the current run
benchmark Goal to be pruned... lessons from the actual runs can be saved into the main chromadb';
scope-clarification ruling: prune working plane, keep the registered evidence set): previous-run
WORKING DATA deleted (old campaign dirs era-1 ledgers logs pids ensure-scripts old board episode
transcripts canary + GPU-era job dirs). PRESERVED here byte-preserved additionally: O-V1 rows
(archived-record cited by the public README archived tables). Lessons corpus: LEARNINGS_FLASH.md
(40) + LEARNINGS_GPU.md (33) + themed ChromaDB entries (fleet memory) — already banked pre-prune.
Evidence set kept live: reset archive, MON specimens, ON frozen-board ledgers + ABORTs, the sole
summarised receipt, probe verdict pack, canonical F-V1 ledger, manual walk dirs.
