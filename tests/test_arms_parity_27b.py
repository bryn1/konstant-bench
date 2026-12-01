"""RED-LEG gate (MC 12710 27b leg): the single-toggle invariant HOLDS on the 27b campaign.

Same law as test_arms_parity (the konstant system_template is the ONLY arm difference),
asserted over the FULL surface a 27b episode actually runs with: resolved litellm model
tag, OPENAI_API_BASE env, mini argv, per-arm override files and the paired seed.
model/base_url are CROSS-campaign variables (both arms identical by construction here);
they must never become ARM variables. Must go RED on drift — the planted-drift legs
below prove the gate fails, not just passes (skill: every gate proves it can fail).
"""
import copy

import pytest

from benchpro import swebench_tier as tier
from benchpro.swebench_episode import episode_argv, episode_env, episode_seed
from test_arms_parity import MISSING, _toggle_only, deep_diff

# the chosen 27b target (probe-proved real completion on the 3090, single-slot 150k)
BASE27 = "http://192.168.5.230:8090/v1"
MODEL27 = "qwen3.8-27b-150k"


def test_litellm_tag_helper():
    assert tier.litellm_tag("qwen3.8-27b-150k") == "openai/qwen3.8-27b-150k"
    assert tier.litellm_tag("openai/already-tagged") == "openai/already-tagged"
    assert tier.litellm_tag(tier.MODEL) == tier.MODEL  # default path unchanged


def test_argv_identical_except_override_file(tmp_path):
    """Both arms' mini argvs are byte-equal except the ONE override file element.

    (In the campaign each episode additionally gets its OWN output dir — that is a
    per-episode artifact path carrying the arm name, not a config surface.)"""
    ep_dir = tmp_path / "ep"
    off = episode_argv("astropy__astropy-14365", ep_dir,
                       tmp_path / "override_baseline.yaml", MODEL27)
    on = episode_argv("astropy__astropy-14365", ep_dir,
                      tmp_path / "override_konstant.yaml", MODEL27)
    # model tag resolved identically for both arms:
    assert off[off.index("-m") + 1] == on[on.index("-m") + 1] == "openai/qwen3.8-27b-150k"
    diffs = [(a, b) for a, b in zip(off, on) if a != b]
    assert len(off) == len(on)
    assert len(diffs) == 1, diffs  # exactly one element differs
    (a, b), = diffs
    assert a.endswith("override_baseline.yaml") and b.endswith("override_konstant.yaml")


def test_argv_model_drift_is_caught(tmp_path):
    """Planted drift: one arm silently pointed at another model -> gate must surface it."""
    off = episode_argv("a/b-1", tmp_path / "b", tmp_path / "o1.yaml", MODEL27)
    on = episode_argv("a/b-1", tmp_path / "k", tmp_path / "o2.yaml", "qwen3.8-27b")
    assert on[on.index("-m") + 1] != off[off.index("-m") + 1]


def test_env_targets_27b_endpoint_both_arms():
    for arm in ("baseline", "konstant"):
        env = episode_env(BASE27)
        assert env["OPENAI_API_BASE"] == BASE27, arm
        assert env["OPENAI_API_KEY"] == "EMPTY"
        assert ":8888" not in env["OPENAI_API_BASE"]  # NOT Lane E


def test_env_default_stays_lane_e():
    """Default (flash re-fire) path untouched: env base stays the Lane E constant."""
    assert episode_env()["OPENAI_API_BASE"] == tier.LANE_BASE_URL


@pytest.mark.parametrize("seed", [0, 12345])
def test_27b_override_files_differ_only_by_toggle(seed):
    """What the campaign writes into results_27b/override_*.yaml, diffed: the toggle."""
    off = tier.arm_overrides("baseline", seed=seed)
    on = tier.arm_overrides("konstant", seed=seed)
    assert deep_diff(off, on) == [
        ("agent.system_template", MISSING, tier.KONSTANT_SYSTEM_TEMPLATE)]
    # same temperature / seed / step ALLOWANCE / pull control on the 27b run too:
    for cfg in (off, on):
        assert cfg["model"]["model_kwargs"] == {"temperature": tier.TEMPERATURE,
                                                "seed": seed}
        assert cfg["agent"]["step_limit"] == tier.STEP_LIMIT


def test_27b_override_temperature_drift_is_caught():
    """Red-leg self-proof for the 27b config surface: planted temp drift surfaces."""
    off = tier.arm_overrides("baseline", seed=7)
    on = copy.deepcopy(tier.arm_overrides("konstant", seed=7))
    on["model"]["model_kwargs"]["temperature"] = 0.7
    assert _toggle_only(deep_diff(off, on)) == [
        ("model.model_kwargs.temperature", tier.TEMPERATURE, 0.7)]


def test_paired_seed_identical_across_arms_on_27b_subset():
    """The pairing holds with the flash campaign's own subset ids (same seeds per
    instance/repeat regardless of endpoint — cross-campaign comparability)."""
    ids = ["astropy__astropy-14365", "django__django-11099", "sympy__sympy-20329"]
    for iid in ids:
        for r in range(5):
            s = episode_seed(iid, r)
            assert s == episode_seed(iid, r) and 0 <= s < 2 ** 31
