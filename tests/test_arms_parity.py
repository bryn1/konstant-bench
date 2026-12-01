"""RED-LEG gate (MC 12710 DoD row 1): the konstant toggle is the ONLY arm difference.

Builds the OFF and ON arm override configs exactly as the campaign does and asserts the
deep diff is EXACTLY one added agent.system_template (the konstant gate->self-test->
verify->retry protocol): same model_kwargs (temperature, seed, cost_tracking), same
step ALLOWANCE, same environment pull control; konstant ON just adds the layer. Any other
field allowed to drift must turn this test RED (mutation-proved; evidence in the run's
.audits/.../out/red-legs.md). Paired seed (same for OFF and ON) is checked here too —
a per-arm seed difference would silently be a second variable.
"""
import copy

import pytest

from benchpro import swebench_tier as tier
from benchpro.swebench_episode import episode_seed

MISSING = object()


def deep_diff(a, b, path=""):
    """[(dotted_path, a_val, b_val)] for every leaf that differs (MISSING = absent)."""
    out = []
    for k in sorted(set(a) | set(b)):
        p = f"{path}.{k}" if path else k
        if k not in a:
            out.append((p, MISSING, b[k]))
        elif k not in b:
            out.append((p, a[k], MISSING))
        elif isinstance(a[k], dict) and isinstance(b[k], dict):
            out.extend(deep_diff(a[k], b[k], p))
        elif a[k] != b[k]:
            out.append((p, a[k], b[k]))
    return out


def _toggle_only(diff):
    return [d for d in diff if d[0] != "agent.system_template"]


@pytest.mark.parametrize("seed", [0, 12345])
def test_konstant_toggle_is_the_only_difference(seed):
    off = tier.arm_overrides("baseline", seed=seed)
    on = tier.arm_overrides("konstant", seed=seed)
    diff = deep_diff(off, on)
    assert diff == [("agent.system_template", MISSING, tier.KONSTANT_SYSTEM_TEMPLATE)], diff


@pytest.mark.parametrize("seed", [0, 12345])
def test_shared_measurement_controls_identical(seed):
    off = tier.arm_overrides("baseline", seed=seed)
    on = tier.arm_overrides("konstant", seed=seed)
    # same model decoding (temperature + paired seed), same step ALLOWANCE, same tools
    # source (mini's swebench.yaml is untouched by both), same infra pull control.
    for cfg in (off, on):
        assert cfg["model"]["model_kwargs"] == {"temperature": tier.TEMPERATURE,
                                                "seed": seed}
        assert cfg["agent"]["step_limit"] == tier.STEP_LIMIT
        assert cfg["environment"] == {"pull_timeout": tier.PULL_TIMEOUT_S}
        assert "tools" not in cfg and "model_name" not in cfg["model"]


def test_temperature_drift_between_arms_is_caught():
    """The gate itself can fail: if a field other than the toggle is allowed to drift,
    deep_diff must surface it (planted drift: ON arm temperature 0.7)."""
    off = tier.arm_overrides("baseline", seed=7)
    on = copy.deepcopy(tier.arm_overrides("konstant", seed=7))
    on["model"]["model_kwargs"]["temperature"] = 0.7
    assert _toggle_only(deep_diff(off, on)) == [
        ("model.model_kwargs.temperature", tier.TEMPERATURE, 0.7)]


def test_step_allowance_drift_between_arms_is_caught():
    off = tier.arm_overrides("baseline", seed=7)
    on = copy.deepcopy(tier.arm_overrides("konstant", seed=7))
    on["agent"]["step_limit"] = tier.STEP_LIMIT + 1
    assert _toggle_only(deep_diff(off, on)) == [
        ("agent.step_limit", tier.STEP_LIMIT, tier.STEP_LIMIT + 1)]


def test_paired_seed_same_both_arms_stable_and_distinct():
    s = episode_seed("psf__requests-1724", 3)
    assert s == episode_seed("psf__requests-1724", 3)  # stable (sha256, not salted hash)
    assert 0 <= s < 2 ** 31  # OpenAI-compat seed range (Lane E accepts it: HTTP 200)
    seen = {episode_seed(iid, r) for iid in
            ("a__b-1", "a__b-2", "c__d-3") for r in range(5)}
    assert len(seen) == 15  # distinct per (instance, repeat)


def test_unknown_arm_rejected():
    with pytest.raises(ValueError):
        tier.arm_overrides("on")
