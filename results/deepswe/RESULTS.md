# DeepSWE-P2 · qwen3.8-flash-next · VANILLA arm — Results, Method, Conclusions

Snapshot published **2026-12-19T12:3xZ**. Source of truth: `boards/F-V1/rows.jsonl`
(the canonical VAN ledger; every graded row below is one graded episode). The
**Konstant-ON** arm (`boards/F-N1/F-N2/F-N3`) is **still running** and uses these
published rows as its comparison baseline — they are never deleted by this chair.

> **Run status (honest):** the VAN campaign is **PAUSED at 326/339 graded rows (96%)**
> on an infra blocker — newly-created episode containers cannot reach the model
> proxy after a host restart (they exit with 0 model contact = void, excluded).
> The numbers here are a real snapshot of completed work, not the final 339.

---

## Method (P2 protocol)

- **Model under test:** `qwen3.8-flash-next` only (Lane E, spark-a :8888, TensorFold TP=2).
- **Agent harness (pinned):** `mini-swe-agent==3.0.0` via `datacurve-pier`. A cached-layer eviction let an unpinned rebuild pull 3.1.0, which crashes on this custom proxy model (`litellm.get_model_info` can't derive `context_window`); re-pinned to 3.0.0 — the version every one of the 326 banked rows used — so the remaining rows stay comparable for the Konstant-ON comparison.
- **Task set:** one **identical 113-task** DeepSWE canonical list (`deepswe_tasks_113.txt`),
  walked in order, for both arms.
- **Protocol:** **3 graded runs per task** (fresh board per episode, empty memory,
  owner-watched, manual fire). A **pool of three** concurrent graded episodes; fresh
  board dir per episode; the graded row is mirrored into `boards/F-V1/rows.jsonl`.
- **Reward gate:** a row scores `reward = 1` only if it passes **fail-to-pass (f2p)** AND
  preserves **pass-to-pass (p2p)** — **all-or-nothing** (see Conclusions §1).
- **Void / non-counting:** `reward = -1`, or **0 attributed model requests** (no model
  contact), never count toward the 339.
- **Egress proof:** a graded row must show model contact (token log) — a token-less row
  is a void, not a zero.

---

## Results (census, VERIFIED from the canonical ledger)

| metric | value |
|---|---|
| Tasks represented | **113 / 113** |
| Graded rows (DoD-counted) | **326 / 339** (96%) |
| Tasks at ≥3 graded rows | 92 / 113 |
| Solved **rows** (reward=1) | **158** |
| Solved **tasks** — latest-attempt-wins (latest-merge) | **45 / 113** |
| Solved **tasks** — pass@any (union, ≥1 solve) | **79 / 113** |
| Median tokens / graded row | **13.1 M** |
| Max tokens / graded row | **38.5 M** |

Census line (machine-published): `VAN graded 326 · solved-rows 158 · solved-tasks(latest-merge) 45 · tasks 113 · DoD-complete 1 · GREEN`.

---

## Conclusions (each grounded in the ledger)

**1. The reward gate is strictly all-or-nothing — 0 exceptions.**
All **158** solved rows have `f2p_passed == f2p_total` **and** `p2p_passed == p2p_total`.
No partially-solving row ever scored 1. A run either produces the complete required
behavior *and* keeps every existing test, or it scores 0. (VERIFIED: 0/158 partial.)

**2. The headline solve-rate depends entirely on the counting rule.**
- **latest-attempt-wins (latest-merge): 45/113** — the conservative, regression-sensitive
  rate (the task's *last* graded run decides).
- **pass@any (union): 79/113** — the task solved at least once across its runs.
The **34-task gap** is the cost of run-to-run variance: a task solved on an early attempt
can read as unsolved if a later attempt regresses. Any single "solve rate" quoted without
naming the rule is misleading. (VERIFIED from per-task attempt histories.)

**3. The dominant failure class is "near-miss / zero-progress", not breakage.**
**109** reward-0 rows pass **all** existing tests (`p2p` full) while fixing **zero**
fail-to-pass tests. The model reliably **preserves** the codebase (it almost never
regresses `p2p`) but **fails to produce the new required behavior** — it gets the repo
"green-but-unchanged", not "green-and-solved". This, not fragility, is the bottleneck.

**4. Spend does not buy solves (spend↔outcome inversion).**
Median **13.1 M** and max **38.5 M** tokens per graded row. Heavy-spend active-zero rows
and light idle-stall rows both land in the zero/near-miss classes; throwing more tokens
at the all-or-nothing gate does not convert them. (Qualitative — from the era taxonomy.)

**5. DoD progress.** 92/113 tasks already carry ≥3 graded rows; the campaign needs **13**
more graded rows to reach 339. Those are blocked solely by the episode→proxy egress infra
issue, **not** by the model.

---

## What this is NOT
- Not a final rate — the run is paused at 96%; 21 tasks still at 2 rows.
- Not the Konstant-**ON** comparison itself — the ON arm is still running; its rows are
  published separately and compared after completion. The ON arm **depends on this VAN
  baseline**, which is why it is published here and preserved.
