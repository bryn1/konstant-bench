# BOARD_MAP — directory names vs the campaign frame (lead record, 2026-12-01)

Naming: `F` = flash model host (qwen3.8-flash-next lane), `O` = ornith model host (vLLM 262k);
`-V` = vanilla arm (native agent clock 10800 s), `-O` = konstant-ON arm (konstant 0.4.0, uncapped by owner ruling 2026-11-30 — arms are NOT time-comparable).

| dir | model | arm | pass | status |
|---|---|---|---|---|
| F-V1 | flash | vanilla | 1 | HELD (canonical mirror; live walking is manual-v/, mirrored per §7 of README; 2026-12-03) |
| O-V1 | ornith | vanilla | 1 | ERA-RETIRED (GPU/ornith arms retired by owner P2 ruling 2026-12-02; ledger is audit trail) |
| F-O1..F-O8 | flash | konstant-ON | 1 | RETIRED except HELD: F-O1/F-O3/F-O4 held frozen with ABORT (ON stood down, defect re-attribution pending re-probe 2026-12-03); F-O2/F-O5 shed; F-O6..O8 era-1 archived (see ARCHIVE_README) |
| F-O9, F-O10 | flash | konstant-ON | 1 | FROZEN era boards — trimmed at the ceiling ruling; retained with TRIM_NOTE.txt as auditable history, never deleted, tasks re-homed to F-O2..O8 queues |
| F-PR | flash | (phase-1 SWE-bench era preview board) | — | historical, phase-1 closed |
| O-O1 | ornith | konstant-ON | 1 | ERA-RETIRED (holds the ONLY summarised receipt on record — pre-cap-removal era; see bench-pro 967e39d root-cause note) |

Planned frame (owner DoD 2026-11-29/30): 2 models x 3 passes x 2 arms = 12 fresh boards (each ON task on its own fresh container + fresh board + fresh memory, owner ruling 2026-11-30); pass 2/3 boards are opened as passes 1 sweeps progress. Konstant version PINNED at 0.4.0 for the whole campaign (drift-not-chased).
