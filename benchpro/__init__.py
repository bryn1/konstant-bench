"""benchpro — thin two-arm konstant A/B driver over reused public suites (MC 12710).

Scaffold/hidden graders are REUSED (EvalPlus hidden tests; SWE-bench test_patch via the
official harness). This package is ONLY the driver: arms toggle, cell runner, aggregation,
report. Architecture: docs/ARCHITECTURE-reuse.md.
"""
