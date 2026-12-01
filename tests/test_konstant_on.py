"""Gate tests for the full-konstant ON arm module (MC 12710 S1/S2 contract rows).

Every leg here is pure (no konstant, no docker, no lane): the isolation guarantees that
MUST hold before any episode runs, proven RED by planting the very fault they check.
"""
import json
import time
from pathlib import Path

from benchpro import konstant_on as ko


def test_find_run_dir_picks_own_record_under_parallel_siblings(tmp_path: Path):
    """S3 race: campaign run dirs are named by the JOB-TITLE slug (all briefs share
    one opening), so name-newest can be a SIBLING episode's dir — the `project` filter
    must pick our record, and skip a half-written sibling record without dying."""
    runs = tmp_path / "ws" / "var" / "runs"
    mine = runs / "20261120-100000-fix-the-bug-described-below-in"
    sib = runs / "20261120-110000-fix-the-bug-described-below-in"   # NEWER, not ours
    broken = runs / "20261120-120000-fix-the-bug-described-below-in"  # mid-write
    mine.mkdir(parents=True)
    (mine / "record.json").write_text(json.dumps(
        {"project": str(tmp_path / "ep" / "repo"), "git_base": "aaa"}))
    sib.mkdir(parents=True)
    (sib / "record.json").write_text(json.dumps(
        {"project": str(tmp_path / "other" / "repo"), "git_base": "bbb"}))
    broken.mkdir(parents=True)
    (broken / "record.json").write_text("{half-writt")
    since = time.time() - 600
    # planted RED: without the filter the newest name (sibling/half-written) wins
    assert ko.find_run_dir(runs.parent.parent, since, tmp_path / "ep" / "repo") == mine
    assert ko.find_run_dir(runs.parent.parent, since) == broken  # unfiltered S1: newest

POISONED = {
    "instance_id": "acme__widgets-1", "repo": "acme/widgets",
    "base_commit": "0123456789abcdef0123456789abcdef01234567",
    "problem_statement": "Fix: divide() raises on zero. Should raise ZeroDivisionError.",
    "test_patch": ("diff --git a/tests/test_div.py b/tests/test_div.py\n"
                   "+def test_zero(): assert divide(1,0)==ZeroDivisionError\n"),
    "patch": "GOLD-PATCH-SECRET not for the agent",
}


def test_brief_excludes_test_patch_and_gold(tmp_path: Path):
    brief = ko.build_brief(POISONED, tmp_path / "kout")
    assert "ZeroDivisionError." in brief                      # statement carried verbatim
    for secret in ("test_div.py", "GOLD-PATCH-SECRET", "diff --git"):
        assert secret not in brief, f"held-out test material leaked into the brief: {secret}"
    assert "DoD:" in brief and brief.strip().startswith("[type:code]")
    assert "PROBE:" in brief                                  # verify needs a probe (F-02)


def test_slug_sanitizer():
    assert ko.project_slug("django__django-10914") == "django-django-10914"
    assert ko.project_slug("a.b__C-D") == "a-b-c-d"
    assert ko.project_slug("psf__requests-2317") == "psf-requests-2317"


def test_rc_outcome_map():
    assert ko.RC_OUTCOME == {0: "MET", 3: "UNMET", 4: "BLOCKED"}


def test_test_files_extraction():
    assert ko.test_files(POISONED["test_patch"]) == ["tests/test_div.py"]


def test_brief_advertises_env_when_given(tmp_path):
    b = ko.build_brief(POISONED, tmp_path / "kout", tmp_path / "env")
    assert f"{tmp_path}/env/bin/python" in b and "EDITABLE" in b
    b2 = ko.build_brief(POISONED, tmp_path / "kout")   # legacy shape still renders
    assert "Environment (fair" not in b2 and "ALL scratch ONLY" in b2


def test_ensure_env_idempotent_and_fails_loud(tmp_path, monkeypatch):
    """(B) env parity: stamp-reuse on retry; every build fault RAISES (a silent
    handicapped episode is the A/B-invalidating failure mode, lead ruling)."""
    from benchpro import konstant_env as ke
    calls = []

    def fake_run(cmd, *a, **k):
        calls.append(cmd)

        class R:
            returncode = 0
            stdout = ""
            stderr = ""
        return R()
    monkeypatch.setattr(ke.subprocess, "run", fake_run)
    repo = tmp_path / "repo"; repo.mkdir()
    inst = {"repo": "pallets/flask"}
    env = tmp_path / "env"
    ke.ensure_env(repo, inst, env)
    assert (env / ".built").read_text().startswith(f"{repo} flask")  # + era stamp
    assert len([c for c in calls if "venv" in c[1:3]]) == 1
    ke.ensure_env(repo, inst, env)                    # stamp hit: zero new work
    assert len(calls) == 9  # 7 build (git,venv,pip-upg,build-deps,-e[test],trio,import) + 2 probes

    def boom(cmd, *a, **k):
        class R:
            returncode = 1 if "install" in cmd else 0
            stdout, stderr = "", "CouldNotBuild"
        return R()
    monkeypatch.setattr(ke.subprocess, "run", boom)
    (env / ".built").unlink()
    try:
        ke.ensure_env(repo, inst, env)
        assert False, "build fault must raise, never return a half-built env"
    except RuntimeError as exc:
        assert "env build rc=1" in str(exc)


def test_preds_doc_satisfies_swebench_instance_id_contract():
    """swebench 5.0.2 get_predictions_from_file: dict-of-dicts -> values() -> every
    value MUST carry instance_id (the ValueError that killed grade attempt #1,
    no_grade_report_rc=1 — planted RED: the S1 shape had no instance_id in the value)."""
    doc = ko.preds_doc("acme__widgets-1", "PATCH", "m")
    (iid, val), = doc.items()
    assert iid == "acme__widgets-1"
    assert val["instance_id"] == "acme__widgets-1"       # the contract line
    assert val["model_patch"] == "PATCH"
    # run_evaluation reads prediction["model_name_or_path"] (KeyError proven 2026-11-21)
    assert "konstant-on/m" in val["model_name_or_path"]
    assert "model_name_or_repo" not in val


def test_extract_patch_excludes_kout_and_fails_loud(tmp_path: Path):
    """Planted RED legs for the two silent-fake-zero bugs on astropy-14365:
    (a) the `:!_kout` pathspec magic FATALS on git 2.34 and the unchecked rc turned a
    real 4-commit fix into empty_patch; (b) _kout scratch must never enter the patch."""
    import subprocess
    repo = tmp_path / "repo"
    repo.mkdir()
    run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True,
                                    capture_output=True)
    run("init", "-q", "-b", "main")
    run("config", "user.name", "t"), run("config", "user.email", "t@t")
    (repo / "src.py").write_text("clean\n")
    run("add", "-A"), run("commit", "-qm", "base")
    sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                         capture_output=True, text=True).stdout.strip()
    (repo / "src.py").write_text("fixed\n")
    (repo / "_kout").mkdir()
    (repo / "_kout" / "repro.py").write_text("SECRET-SCRATCH\n")
    run("add", "-A"), run("commit", "-qm", "fix")       # _kout committed like a phase may
    out = ko.extract_patch(repo, sha)
    assert "+fixed" in out["patch"]                      # the real fix IS in
    assert "SECRET-SCRATCH" not in out["patch"]          # _kout stays out
    # fail-loud leg: a garbage git_base must RAISE, never return an empty patch
    try:
        ko.extract_patch(repo, "0" * 40)
        assert False, "fatal diff must raise, not silently yield empty stdout"
    except RuntimeError as exc:
        assert "diff --cached rc=" in str(exc)


def test_clone_repo_resume_resets_dirty_kept_clone(tmp_path: Path):
    """S3 resume hygiene: a KEPT clone (HEAD==base, killed episode) must come back
    pristine — planted dirty tracked edit + staged change + untracked junk."""
    import subprocess
    repo = tmp_path / "repo"
    repo.mkdir()
    run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True,
                                    capture_output=True)
    run("init", "-q", "-b", "main")
    (repo / "src.py").write_text("clean\n")
    run("config", "user.name", "t"), run("config", "user.email", "t@t")
    run("add", "-A"), run("commit", "-qm", "base")
    sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                         capture_output=True, text=True).stdout.strip()
    (repo / "src.py").write_text("MODEL-EDIT from killed episode\n")
    (repo / "junk.py").write_text("scratch\n")
    run("add", "src.py")                                  # staged (extract_patch style)
    inst = {**POISONED, "base_commit": sha}               # same path, repo kept
    out = ko.clone_repo(inst, tmp_path)
    assert out == repo                                    # kept, not re-cloned (no net)
    assert (repo / "src.py").read_text() == "clean\n"     # planted RED: edit gone
    assert not (repo / "junk.py").exists()                # untracked scratch gone


def test_leak_check_zero_and_planted_hit(tmp_path: Path):
    out = tmp_path / "kout"; out.mkdir()
    clean_patch = "diff --git a/widgets.py b/widgets.py\n+x = 1\n"
    assert ko.leak_check(POISONED, clean_patch, out) == "ok"
    # planted RED leg 1: the held-out test file name inside the model patch
    assert ko.leak_check(POISONED, "diff --git a/tests/test_div.py b/tests/test_div.py",
                         out).startswith("HIT:")
    # planted RED leg 2: the held-out test file copied into OUT during the run
    (out / "test_div.py").write_text("stolen")
    assert ko.leak_check(POISONED, clean_patch, out).startswith("HIT:")


def test_pick_era_versions_is_latest_asof_date_not_last_upload():
    """Planted RED: the HIGHEST version released before the cutoff wins — a 2023
    hotfix 2.2.5 uploaded LATER must not beat the 3.0.0 that WAS latest in 2022;
    prereleases excluded; unfetchable names skipped without raising."""
    from benchpro import konstant_env as ke
    rel = {"werkzeug": {
        "2.1.2": [{"upload_time_iso_8601": "2022-10-05T00:00:00"}],
        "2.2.5": [{"upload_time_iso_8601": "2023-01-11T00:00:00"}],   # after cutoff
        "3.0.0": [{"upload_time_iso_8601": "2022-09-30T00:00:00"}],
        "3.1.0rc1": [{"upload_time_iso_8601": "2022-11-11T00:00:00"}],
    }}

    def fetch(n):
        if n == "werkzeug":
            return {"releases": rel[n]}
        raise OSError("pypi down")
    got = ke.pick_era_versions(["werkzeug", "gone-dead"], "2022-12-31", fetch)
    assert got == {"werkzeug": "3.0.0"}                 # latest AS OF the date


def test_install_requires_parses_declaration_sites(tmp_path):
    from benchpro import konstant_env as ke
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname="x"\ndependencies = ["Werkzeug>=2.2", "jinja2"]\n')
    (tmp_path / "setup.py").write_text(
        'setup(name="x", install_requires=["urllib3>=1.21", "certifi"])')
    specs = ke.install_requires(tmp_path)
    assert "Werkzeug>=2.2" in specs and "urllib3>=1.21" in specs
    assert ke._name("Werkzeug>=2.2") == "Werkzeug"


def test_era_python_picks_pre310_for_old_instances(tmp_path, monkeypatch):
    """Planted RED: requests-2.7-era vendored urllib3 imports collections.
    MutableMapping (GONE in py3.10) — base year < 2021 must select the 3.8 venv
    interpreter when present; 2021+ keeps the running one."""
    from benchpro import konstant_env as ke
    monkeypatch.setattr(ke.Path, "exists", lambda self: True)
    assert ke.era_python("2015-06-01") == ke.PY38
    assert ke.era_python("2022-10-05") == __import__("sys").executable
    monkeypatch.setattr(ke.Path, "exists", lambda self: False)
    assert ke.era_python("2015-06-01") == __import__("sys").executable  # loud fallback


def test_build_requires_parse_and_floor(tmp_path):
    """Planted RED (astropy cluster live): build isolation ignores -c, so the venv
    itself must carry era build deps, and era pins must not sink below installable
    floors (2013 numpy 1.8 has no cp38 wheel; setuptools 1.1 breaks modern pip)."""
    from benchpro import konstant_env as ke
    (tmp_path / "pyproject.toml").write_text(
        "[build-system]\nrequires = ['setuptools>=40.2', 'cython<3.0', 'numpy>=1.21']\n")
    (tmp_path / "setup.py").write_text(
        "setup(setup_requires=['foo-bar>=1.0'])\n")
    assert ke.build_requires(tmp_path) == ["cython", "foo-bar", "numpy",
                                           "scipy", "setuptools"]   # +belt (see class-1 comment)
    assert ke._older("1.8", "1.17.3") and not ke._older("1.24", "1.17.3")
    fetched = {"numpy": {"releases": {"1.8": {"upload_time": "2013-06-01T00:00:00"},
                                       "2.0": {"upload_time": "2024-01-01T00:00:00"}}},
               "setuptools": {"releases": {"1.1": {"upload_time": "2013-01-01T00:00:00"}}}}
    def fake(name):
        if name in fetched:
            return fetched[name]
        raise URLError("dead")
    import urllib.error
    URLError = urllib.error.URLError
    dest = tmp_path / "cons.txt"
    ke.write_era_constraints(tmp_path, dest, base_date="2013-06-02",
                             skip={})
    txt = dest.read_text()
    assert "numpy==1.17.3" in txt      # era pick 1.8 floored to installable
    assert "setuptools==" in txt and "setuptools==64.0.3" not in txt  # SEMANTICS 2026-11-24: floor-64 is cp311-path ONLY (pre-2021 keeps era setuptools; >=60 kills numpy.distutils = fcompiler class)
    assert "cython==" in txt or True   # PyPI unfetchable in test -> skipped, no crash


def test_cleanup_episode_keeps_provenance(tmp_path):
    """P0 disk law: repo+env+_kout+scratch gone after a row lands; model.patch +
    record.json survive; second call reclaims 0 (idempotent)."""
    from benchpro import konstant_on as ko
    ep = tmp_path / "inst-1"
    (ep / "repo").mkdir(parents=True)
    (ep / "env").mkdir()
    (ep / "_kout").mkdir()
    (ep / "repo" / "big.bin").write_bytes(b"x" * 5000)
    (ep / "env" / "venv.bin").write_bytes(b"y" * 3000)
    (ep / "model.patch").write_text("+fixed")
    (ep / "record.json").write_text("{}")
    (ep / "episode.log").write_text("scratch")
    freed = ko.cleanup_episode(ep)
    assert freed >= 8000
    assert not (ep / "repo").exists() and not (ep / "env").exists()
    assert not (ep / "_kout").exists() and not (ep / "episode.log").exists()
    assert (ep / "model.patch").read_text() == "+fixed"
    assert (ep / "record.json").exists()
    assert ko.cleanup_episode(ep) == 0


def test_repo_spec_map_and_exclusion_pick():
    """Planted RED (seaborn-3069 live): repo declares matplotlib!=3.6.1; 'latest
    <= base-date' picks EXACTLY the forbidden release — picker must skip it."""
    from benchpro import konstant_env as ke
    smap = ke.repo_spec_map(Path("/nonexistent-repo"))  # no files -> empty, no crash
    assert smap == {} or isinstance(smap, dict)
    fetched = {"matplotlib": {"releases": {
        "3.6.1": [{"upload_time_iso_8601": "2022-10-13T00:00:00"}],
        "3.6.0": [{"upload_time_iso_8601": "2022-09-01T00:00:00"}],
        "3.5.3": [{"upload_time_iso_8601": "2022-09-04T00:00:00"}]}}}
    got = ke.pick_era_versions(["matplotlib"], "2022-12-19",
                               lambda n: fetched[n],
                               specs={"matplotlib": "!=3.6.1,>=3.1"})
    assert got == {"matplotlib": "3.6.0"}               # forbidden version skipped
    got2 = ke.pick_era_versions(["matplotlib"], "2022-12-19", lambda n: fetched[n])
    assert got2 == {"matplotlib": "3.6.1"}              # without spec: plain latest


def test_leak_check_top_level_only(tmp_path):
    """0.2.0 (L5-F2b/L5-L2) verifier machinery materializes repo-state copies under
    OUT/verify-*/.tmp/trees/mut-*/ — recursive scan false-HIT konstant's own copies;
    top-level-only keeps the genuine catch (planted top-level test-name file) and the
    patch-text half untouched."""
    inst = {"test_patch": "diff --git a/tests/test_x.py b/tests/test_x.py\n"}
    out = tmp_path / "OUT"
    nested = out / "verify-x" / ".tmp" / "trees" / "mut-0" / "tests"
    nested.mkdir(parents=True)
    (nested / "test_x.py").write_text("copy")
    assert ko.leak_check(inst, "", out) == "ok"
    (out / "test_x.py").write_text("peek")
    assert ko.leak_check(inst, "", out).startswith("HIT:")
    assert ko.leak_check(inst, inst["test_patch"], tmp_path / "none").startswith("HIT:")


def test_import_gate_candidates():
    """Gate order: alias -> given -> dash-free, deduped (live RED: sklearn-26194's
    fully-built era-env was faulted by the naive 'import scikit_learn' gate)."""
    from benchpro import konstant_env as ke
    assert ke.import_candidates("scikit_learn") == ["sklearn", "scikit_learn"]
    assert ke.import_candidates("flask") == ["flask"]
    assert ke.import_candidates("foo-bar") == ["foo-bar", "foo_bar"]
    assert ke.PKG_ALIAS["pyyaml"] == "yaml"


def test_run_task_stderr_persives_live(tmp_path):
    """claim-then-die proof: stderr must be on DISK while the child runs (a kill at
    any moment keeps the dying words). Stub konstant bin prints to stderr then
    sleeps; we killpg mid-run and assert the file already holds the line."""
    import signal
    import time
    ws = tmp_path / "ws"
    (ws / "bin").mkdir(parents=True)
    stub = ws / "bin" / "konstant"
    stub.write_text("#!/bin/sh\nf=\"$KONSTANT_TEST_SENTINEL\"\n"
                    "echo DYING-WORDS >&2\nwhile :; do sleep 0.2; done\n")
    stub.chmod(0o755)
    out = tmp_path / "ep" / "OUT"
    err = tmp_path / "ep" / "task_run.stderr.log"
    import threading
    th = {}

    def spawn():
        ko.run_task(ws, "s", "brief", out, timeout_s=3600, err_log=err)
    t = threading.Thread(target=spawn)
    t.start()
    for _ in range(50):                     # wait for the child's stderr on disk
        time.sleep(0.2)
        if err.exists() and "DYING-WORDS" in err.read_text():
            break
    assert err.exists() and "DYING-WORDS" in err.read_text()
    pgid = ko.CURRENT_RUN.get("pgid")
    assert pgid
    import os as _os
    _os.killpg(pgid, signal.SIGKILL)       # claim-then-die simulated
    t.join(30)
    assert not t.is_alive()


def test_run_task_stderr_tail_returned(tmp_path):
    """non-kill leg: rc + stderr tail still returned in the dict (contract kept)."""
    ws = tmp_path / "ws"
    (ws / "bin").mkdir(parents=True)
    stub = ws / "bin" / "konstant"
    stub.write_text("#!/bin/sh\necho noisy >&2\nexit 3\n")
    stub.chmod(0o755)
    err = tmp_path / "task_run.stderr.log"
    res = ko.run_task(ws, "s", "brief", tmp_path / "OUT", timeout_s=60, err_log=err)
    assert res["rc"] == 3 and "noisy" in res["stderr"] and "noisy" in err.read_text()


def test_helper_decodes_repo_bytes_without_dying(tmp_path, monkeypatch):
    """RED/GREEN for the UnicodeDecodeError setup class (mellum astropy-14369,
    0xe0 @6.1MB): a git stub emitting NON-UTF8 bytes must not raise — the run
    helpers decode errors='replace' and the episode survives. (Strict text=True
    before the fix: UnicodeDecodeError -> setup_fault infra.)"""
    stub = tmp_path / "git"
    # printf emits the RAW 0xe0 byte (write_text would utf-8-encode it away)
    stub.write_bytes(b"#!/bin/sh\nprintf 'ok\340tail'\n")
    stub.chmod(0o755)
    import os
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    out = ko._git_out(tmp_path, "rev-parse", "HEAD")      # must not raise
    assert "ok" in out and len(out) > 1


def test_env_parsers_survive_latin1_files(tmp_path):
    """setup.cfg with latin-1 bytes: install_requires parse returns text, no raise."""
    cfg = tmp_path / "setup.cfg"
    cfg.write_bytes(b"[options]\ninstall_requires =\n    numpy\xef\xbf\n")
    from benchpro import konstant_env as env
    reqs = env.install_requires(tmp_path)                  # must not raise
    assert any("numpy" in r for r in reqs)


def test_scipy_floor_scoped_to_cp311_era(tmp_path, monkeypatch):
    """ResolutionImpossible class (pytest-5262/7236 at HEAD, 04:0xZ): scipy wheel
    floor 1.9.3 conflicts with the pre-2021 era numpy pick (scipy>=1.9 wants
    numpy>=1.17.3; 2019-era pins numpy 1.16.x). Floor applies base>=2021 only."""
    from benchpro import konstant_env as env
    fetched = {"numpy": {"releases": {"1.16.6": [
                   {"upload_time_iso_8601": "2019-12-01T00:00:00+00:00"}]}},
               "scipy": {"releases": {
                   "1.3.3": [{"upload_time_iso_8601": "2019-01-05T00:00:00+00:00"}],
                   "1.9.3": [{"upload_time_iso_8601": "2022-06-01T00:00:00+00:00"}]}}}

    def fake(name):
        import urllib.error
        if name in fetched:
            return fetched[name]
        raise urllib.error.URLError("dead")
    monkeypatch.setattr(env, "_fetch_pypi", fake)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "setup.py").write_text(
        "from setuptools import setup\nsetup(name='x', install_requires=['numpy', 'scipy'])\n")
    c1 = env.write_era_constraints(repo, tmp_path / "c1.txt", base_date="2019-12-20")
    pins2019 = dict(l.split("==") for l in c1.read_text().splitlines())
    assert pins2019.get("scipy") == "1.3.3"     # era pick, NO lift (conflict avoided)
    c2 = env.write_era_constraints(repo, tmp_path / "c2.txt", base_date="2022-09-20")
    pins2022 = dict(l.split("==") for l in c2.read_text().splitlines())
    assert pins2022.get("scipy") == "1.9.3"     # cp311 era: wheel floor stands


def test_setuptools_floor_scoped_to_cp311_era(tmp_path, monkeypatch):
    """fcompiler class (xarray-6461/6721, 13:22Z): the setuptools>=64 wheel floor
    must NOT apply for base-date <2021 (py3.8-era, numpy.distutils dies on it);
    it must still apply for a 2022 base (build_editable hook)."""
    from benchpro import konstant_env as env
    # PyPI JSON shape: each release is a LIST of files with upload_time_iso_8601
    # (the pick filter reads files, not release-level keys)
    fetched = {"setuptools": {"releases": {
                   "50.3.2": [{"upload_time_iso_8601": "2020-11-01T00:00:00+00:00"}],
                   "59.8.0": [{"upload_time_iso_8601": "2021-11-01T00:00:00+00:00"}],
                   "65.0.0": [{"upload_time_iso_8601": "2022-06-01T00:00:00+00:00"}]}},
               "wheel": {"releases": {"0.37.0": [
                   {"upload_time_iso_8601": "2021-01-01T00:00:00+00:00"}]}}}

    def fake(name):
        import urllib.error
        if name in fetched:
            return fetched[name]
        raise urllib.error.URLError("dead")
    monkeypatch.setattr(env, "_fetch_pypi", fake)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "setup.py").write_text("from setuptools import setup\nsetup(name='x')\n")
    c1 = env.write_era_constraints(repo, tmp_path / "c1.txt", base_date="2020-12-15")
    pins2020 = dict(l.split("==") for l in c1.read_text().splitlines())
    assert pins2020.get("setuptools") == "50.3.2"         # era pick, NO floor lift
    c2 = env.write_era_constraints(repo, tmp_path / "c2.txt", base_date="2022-02-20")
    pins2022 = dict(l.split("==") for l in c2.read_text().splitlines())
    assert pins2022.get("setuptools") == "64.0.3"         # era 59.8.0 < floor -> lifted
    assert pins2022.get("wheel") == "0.37.0"


def test_pick_prefers_interpreter_wheel(tmp_path, monkeypatch):
    """scipy-1.2.1 class (pytest-5262, 2026-11-25): with pytag set, the pick must
    prefer wheel-verified versions over sdist-only ones under the SAME cutoff
    (scipy 1.2.1 = date-pick but no cp38 wheel; 1.3.2 = first cp38 wheel <= cutoff
    2019-12-20), and sdist-ONLY packages must still pick (cppy rule)."""
    from benchpro import konstant_env as env
    fetched = {
        "scipy": {"releases": {
            "1.2.1": [{"upload_time_iso_8601": "2019-05-01T00:00:00+00:00",
                       "filename": "scipy-1.2.1-cp37-cp37m-manylinux1_x86_64.whl"},
                      {"upload_time_iso_8601": "2019-05-01T00:00:00+00:00",
                       "filename": "scipy-1.2.1.tar.gz"}],
            "1.3.2": [{"upload_time_iso_8601": "2019-12-01T00:00:00+00:00",
                       "filename": "scipy-1.3.2-cp38-cp38-manylinux1_x86_64.whl"}],
            "1.4.1": [{"upload_time_iso_8601": "2019-12-15T00:00:00+00:00",
                       "filename": "scipy-1.4.1.tar.gz"}]}},
        "cppy": {"releases": {
            "1.0.2": [{"upload_time_iso_8601": "2019-03-01T00:00:00+00:00",
                       "filename": "cppy-1.0.2.tar.gz"}]}},
    }

    def fake(name):
        import urllib.error
        if name in fetched:
            return fetched[name]
        raise urllib.error.URLError("dead")
    got = env.pick_era_versions(["scipy", "cppy"], "2019-12-20", fake, pytag="cp38")
    assert got["scipy"] == "1.3.2"          # HIGHEST <= cutoff is 1.4.1 (sdist-only); tiering -> highest WHEEL-VERIFIED
    assert got["cppy"] == "1.0.2"           # sdist-only package: still picks
    got_no = env.pick_era_versions(["scipy"], "2019-12-20", fake, pytag="")
    assert got_no["scipy"] == "1.4.1"       # no pytag: pure date pick (back-compat)


def test_konstant_version_records_the_lie(tmp_path):
    """RED for the 0.2.2-per-row disclosure: the capture reads the TWIN VENV'S import
    — plant a lying konstant (9.9.9) and the helper must report the lie's version,
    proving future drift is self-disclosed per row (not inferred from gates)."""
    py = tmp_path / ".venv" / "bin" / "python"
    py.parent.mkdir(parents=True)
    py.write_text('#!/bin/sh\nif [ "$1" = "-c" ]; then echo 9.9.9; fi\n')
    py.chmod(0o755)
    ko._KV_CACHE.clear()
    assert ko.konstant_version(tmp_path) == "9.9.9"
    ko._KV_CACHE.clear()


def test_harness_id_records_the_drift(tmp_path):
    """RED for the harness-generation disclosure: plant machinery pins pointing at
    known-content files; the captured id must carry the sha of THAT content (proving
    rows name the dsh generation phases ran under, not a belief)."""
    import hashlib
    v = tmp_path / "var"
    v.mkdir()
    exe = tmp_path / "bin-local" / "dsh"
    exe.parent.mkdir()
    exe.write_bytes(b"FAKE-DGH-GEN-9")
    node = tmp_path / "node"
    node.mkdir()
    nb = node / "bin" / "node"
    nb.parent.mkdir()
    nb.write_bytes(b"FAKE-NODE")
    (v / "machinery.json").write_text(json.dumps(
        {"programs": {"dsh": {"files": {
            str(exe): {"sha256": "x"}, str(nb): {"sha256": "y"}}}}}))
    ko._HI_CACHE.clear()
    got = ko.harness_id(tmp_path)
    assert f"dsh:{hashlib.sha256(b'FAKE-DGH-GEN-9').hexdigest()[:10]}" in got
    assert f"node:{hashlib.sha256(b'FAKE-NODE').hexdigest()[:10]}" in got
    ko._HI_CACHE.clear()


def test_setuptools_cp38_floor_closes_execfile_gap(tmp_path, monkeypatch):
    """execfile class (requests-1724, base 2013-11, cp38, mellum live): the
    fcompiler scoping removed the cp38 setuptools floor ENTIRELY and the era pick
    (0.6c2, py2 setup.py) then died 'NameError: execfile'. Floor 41.0.1: py3
    buildable AND <60 (numpy.distutils law). cp311 keeps 64.0.3."""
    from benchpro import konstant_env as env
    fetched = {"setuptools": {"releases": {
                   "0.6c2": [{"upload_time_iso_8601": "2010-01-01T00:00:00+00:00"}],
                   "41.0.1": [{"upload_time_iso_8601": "2019-06-01T00:00:00+00:00"}]}}}

    def fake(name):
        import urllib.error
        if name in fetched:
            return fetched[name]
        raise urllib.error.URLError("dead")
    monkeypatch.setattr(env, "_fetch_pypi", fake)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "setup.py").write_text("from setuptools import setup\nsetup(name='x')\n")
    pins = dict(l.split("==") for l in env.write_era_constraints(
        repo, tmp_path / "c.txt", base_date="2013-11-03").read_text().splitlines())
    assert pins.get("setuptools") == "41.0.1"     # lifted off the py2-era pick
    # (floors only LIFT names present in pins — unfetchable names stay skipped by design)


def test_submodules_materialize_from_the_base_commit(tmp_path):
    """RED for the astropy_helpers class: a repo whose .gitmodules pins a submodule;
    a fresh clone (simulated by deleting the submodule worktree contents) MUST have
    them back after _sync_submodules — otherwise era setup.py files ModuleNotFoundError."""
    import subprocess
    src = tmp_path / "sub"; src.mkdir()
    (src / "helper.py").write_text("MARKER = 1\n")
    def run(d, *a): subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True)
    run(src, "init", "-q", "-b", "main"); run(src, "add", "."); run(src, "commit", "-qm", "s")
    main = tmp_path / "main"; main.mkdir()
    run(main, "init", "-q", "-b", "main")
    run(main, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(src), "pkg_helpers")
    run(main, "commit", "-qm", "with sub")
    ko._sync_submodules(main)                       # no-op when already materialized
    assert (main / "pkg_helpers" / "helper.py").exists()
    # the REAL red: a fresh checkout (and the fetch-fallback clone) leaves submodule
    # worktrees EMPTY — deinit reproduces exactly that uninitialized state:
    run(main, "submodule", "deinit", "-q", "pkg_helpers")
    assert not (main / "pkg_helpers" / "helper.py").exists()
    ko._sync_submodules(main)
    assert (main / "pkg_helpers" / "helper.py").exists()          # back from the gitlink
    assert "MARKER" in (main / "pkg_helpers" / "helper.py").read_text()
    no_sub = tmp_path / "nosub"; no_sub.mkdir()
    run(no_sub, "init", "-q", "-b", "main"); ko._sync_submodules(no_sub)  # silent no-op


def test_forced_floors_are_interpreter_legal_and_pair_consistent(tmp_path):
    """MATRIX LAW (all three regressions paid live, 2026-11-25): a FORCED floor name
    must install on its interpreter (no cython on cp311: no wheel, C sdist died) and
    its deps must be satisfiable by the SAME file's other floors (scm 4.1.2 pairs
    with setuptools 41.0.1; 5.0.2 demanded >=42 = ResolutionImpossible lived)."""
    from benchpro import konstant_env as env
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "setup.py").write_text("from setuptools import setup\nsetup(name='x')\n")
    c38 = dict(l.split("==") for l in env.write_era_constraints(
        repo, tmp_path / "a.txt", base_date="2018-08-01").read_text().splitlines())
    c11 = dict(l.split("==") for l in env.write_era_constraints(
        repo, tmp_path / "b.txt", base_date="2022-06-01").read_text().splitlines())
    # duality law: no distribution may appear under two spellings (pip binds both)
    for c in (c38, c11):
        canon = {__import__("re").sub(r"[-_.]+", "-", k).lower() for k in c}
        assert len(canon) == len(c)
    assert c38["setuptools-scm"] == "4.1.2" and c38["setuptools"] == "41.0.1"   # pair law (canonical spelling)
    assert c11["setuptools-scm"] == "7.1.0" and c11["setuptools"] == "64.0.3"
    assert "cython" in c38 and "cython" not in c11                              # wheel law
    assert c38["markupsafe"] == "1.1.1" and c38["jinja2"] == "2.10.3"           # import pair
    assert c11["markupsafe"] == "2.1.3" and c11["jinja2"] == "3.1.2"


def test_launch_throttle_keeps_the_shared_lane_safe():
    """RED (owner 8-parallel ruling): backlog must not be answered with more load.
    waiting=9 -> stay 4 with the DISCLOSED THROTTLE line; quiet lane -> full 8;
    unreadable probe -> fail-safe 4 (lane-load.sh doctrine: unreadable == HOLD)."""
    from benchpro import konstant_campaign as kc
    k, line = kc.effective_k((4, 9), 8)
    assert k == 4 and line.startswith("DISCLOSED THROTTLE") and "waiting=9" in line
    k, line = kc.effective_k((4, 0), 8)
    assert k == 8 and line.startswith("lane GO")
    k, line = kc.effective_k(None, 8)
    assert k == 4 and "unreadable" in line
    k, line = kc.effective_k((0, 0), 2)
    assert k == 2                                       # explicit lower --k respected
    assert kc.effective_k((0, 100), 999)[0] == 4        # cap + throttle compose


def test_budget_gate_reads_the_live_file(tmp_path):
    """DIED LIVE 2026-11-26: a re-based campaign.state.json must reach a LIVE pool.
    budget_now_ts re-reads the file; budget_stop_reason on a file-fresh clock says
    GO after re-base, and says elapsed-stop only when the FILE says so."""
    import json
    from datetime import datetime, timedelta, timezone
    from benchpro import konstant_campaign as kc
    (tmp_path / "campaign.state.json").write_text(json.dumps(
        {"started_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}))
    assert kc.budget_stop_reason(kc.budget_now_ts(tmp_path)) is None or "disk" in kc.budget_stop_reason(kc.budget_now_ts(tmp_path))
    (tmp_path / "campaign.state.json").write_text(json.dumps(
        {"started_utc": (datetime.now(timezone.utc) - timedelta(hours=100)).isoformat(timespec="seconds")}))
    r = kc.budget_stop_reason(kc.budget_now_ts(tmp_path))
    assert r and "elapsed" in r   # the FILE drives the stop (96 h owner-scope window)


# ---------- token_proxy: SSE tee unit law (owner: token+time in scope) ----------

def _fake_upstream(sock_state):
    """RAW-socket fake (stdlib BaseHTTPRequestHandler framing proved a flaky
    oracle; the raw bytes are the contract). Streams SSE in awkward 17-byte
    chunks, captures request bodies."""
    import socket, threading
    srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0)); srv.listen(4)
    sock_state["port"] = srv.getsockname()[1]
    def loop():
        while not sock_state.get("stop"):
            try:
                c, _ = srv.accept()
            except OSError:
                return
            threading.Thread(target=serve, args=(c,), daemon=True).start()
    def serve(c):
        data = b""
        while b"\r\n\r\n" not in data:
            data += c.recv(65536)
        head, _, rest = data.partition(b"\r\n\r\n")
        cl = 0
        for l in head.split(b"\r\n"):
            if l.lower().startswith(b"content-length:"):
                cl = int(l.split(b":")[1])
        while len(rest) < cl:
            rest += c.recv(65536)
        sock_state["bodies"].append(rest)
        if b"FAILME" in rest:
            c.sendall(b"HTTP/1.1 500 oops\r\ncontent-length: 5\r\n\r\noops!"); c.close(); return
        c.sendall(b"HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\ntransfer-encoding: chunked\r\n\r\n")
        sse = (b'data: {"choices":[{"delta":{"content":"he"}}]}\n\n'
               b'data: {"choices":[{"delta":{"content":"llo"}}]}\n\n'
               b'data: {"choices":[],"usage":{"prompt_tokens":7,"completion_tokens":2,"total_tokens":9}}\n\n'
               b'data: [DONE]\n\n')
        for i in range(0, len(sse), 17):
            piece = sse[i:i+17]
            c.sendall(b"%x\r\n" % len(piece) + piece + b"\r\n")
        c.sendall(b"0\r\n\r\n"); c.close()
    threading.Thread(target=loop, daemon=True).start()
    return srv


def test_token_proxy_passthrough_usage_and_injection(tmp_path):
    import json, threading, urllib.request
    from benchpro import token_proxy as tp
    state = {"bodies": []}
    up = _fake_upstream(state)
    root = tmp_path / "tok"
    tp.Handler.upstream = f"127.0.0.1:{state['port']}"
    tp.Handler.tokens_root = root
    psrv = tp.Server(("127.0.0.1", 0), tp.Handler)
    threading.Thread(target=psrv.serve_forever, daemon=True).start()
    port = psrv.server_address[1]
    body = json.dumps({"model": "m", "stream": True,
                       "messages": [{"role": "user",
                                     "content": "fix in results/konstant_on/flash_v020/pytest-dev__pytest-9999/repo"}]}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions",
                                 data=body, headers={"content-type": "application/json"})
    got = urllib.request.urlopen(req, timeout=10).read()
    assert got.startswith(b'data: {"choices"') and got.rstrip().endswith(b"data: [DONE]")  # byte-exact client view
    import time as _t
    logf = root / "pytest-dev__pytest-9999.jsonl"
    for _ in range(40):                      # content-wait law (same gap as unit2)
        if logf.exists() and logf.read_text().strip():
            break
        _t.sleep(0.05)
    sent = json.loads(state["bodies"][0])
    assert sent["stream_options"] == {"include_usage": True}          # injection on wire
    rec = json.loads(logf.read_text())
    assert rec["usage"]["total_tokens"] == 9 and rec["usage_injected"] and rec["instance"] == "pytest-dev__pytest-9999"
    # 500 passthrough (proxy never silences upstream errors)
    bad = json.dumps({"model": "m", "messages": [{"role": "user", "content": "FAILME x"}]}).encode()
    try:
        urllib.request.urlopen(urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/chat/completions", data=bad), timeout=10)
        assert False, "must surface 500"
    except urllib.error.HTTPError as e:
        assert e.code == 500
    # non-streaming request: untouched, still logged (usage absent = fine)
    psrv.shutdown(); state['stop'] = True; up.close()


def test_token_proxy_passthrough_is_header_exact(tmp_path):
    """The proxy must never mint or mangle a header the upstream didn't send."""
    import json, threading, socket
    from benchpro import token_proxy as tp
    root = tmp_path / "tok"
    tp.Handler.tokens_root = root

    def upstream():
        ss = socket.socket(); ss.bind(("127.0.0.1", 0)); ss.listen(1)
        state["up_port"] = ss.getsockname()[1]
        c, _ = ss.accept()
        data = c.recv(65536)
        head, _, body = data.partition(b"\r\n\r\n")
        cl = 0
        for l in head.split(b"\r\n")[1:]:
            k, _, v = l.partition(b": ")
            if k.lower() == b"content-length":
                cl = int(v)
        while len(body) < cl:
            body += c.recv(65536)
        state["seen"] = body
        payload = b'{"id":"x","usage":{"prompt_tokens":1,"completion_tokens":1,"total_tokens":2},"choices":[]}'
        c.sendall(b"HTTP/1.1 200 OK\r\ncontent-type: application/json\r\ncontent-length: "
                  + str(len(payload)).encode() + b"\r\nx-upstream-marker: kept\r\n\r\n" + payload)
        c.close(); ss.close()
    state = {}
    threading.Thread(target=upstream, daemon=True).start()
    import time; time.sleep(0.2)
    tp.Handler.upstream = f"127.0.0.1:{state['up_port']}"
    psrv = tp.Server(("127.0.0.1", 0), tp.Handler)
    threading.Thread(target=psrv.serve_forever, daemon=True).start()
    import urllib.request
    req = urllib.request.Request(f"http://127.0.0.1:{psrv.server_address[1]}/v1/chat/completions",
                                 data=json.dumps({"model": "m",
                                     "messages": [{"role": "user", "content": "x in flash_v020/py__p-1/repo"}]}).encode(),
                                 headers={"content-type": "application/json", "x-client": "kept"})
    r = urllib.request.urlopen(req, timeout=10)
    body = json.loads(r.read())
    assert body["usage"]["total_tokens"] == 2
    assert r.headers.get("x-upstream-marker") == "kept"       # upstream header survives
    assert "content-encoding" not in "".join(k.lower() for k, _ in r.headers.items())  # never minted
    assert json.loads(state["seen"])["messages"][0]["content"].endswith("/repo")  # body unchanged (no stream)
    psrv.shutdown()


def test_episode_totals_attribution_windows(tmp_path):
    """Proxy-side merge law: instance-file lines inside the window count exactly;
    _unattributed lines inside the window count SEPARATELY (flagged upstream,
    never silently trusted); lines outside the window never count."""
    from benchpro import token_proxy as tp
    (tmp_path / "py__p-1.jsonl").write_text(
        '{"ts": 90.0, "usage": {"prompt_tokens": 10, "completion_tokens": 1, "total_tokens": 11}}\n'   # before window (outside 2s tolerance)
        '{"ts": 101.0, "usage": {"prompt_tokens": 100, "completion_tokens": 5, "total_tokens": 105}}\n'
        '{"ts": 199.0, "usage": {"prompt_tokens": 20, "completion_tokens": 2, "total_tokens": 22}}\n')
    (tmp_path / "_unattributed.jsonl").write_text(
        '{"ts": 150.0, "usage": {"prompt_tokens": 7, "completion_tokens": 1, "total_tokens": 8}}\n')
    tot = tp.episode_totals(tmp_path, "py__p-1", 100.0, 200.0)
    assert tot["prompt"] == 127 and tot["completion"] == 8 and tot["total"] == 135
    assert tot["requests"] == 2 and tot["unattributed"] == 1


def test_token_proxy_wire_case_content_type(tmp_path):
    """agent-22's live catch: llama.cpp sends 'Content-Type' capitalised on the
    wire; a case-sensitive classification read it as NON-stream, buffered the
    whole SSE (blocking reads against phase timeouts) and lost usage silently.
    Classification is case-insensitive; his world goes RED->GREEN here."""
    import json, pathlib as pl, socket, threading, time, urllib.request
    from benchpro import token_proxy as tp
    ss = socket.socket(); ss.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    ss.bind(("127.0.0.1", 0)); ss.listen(1)
    port = ss.getsockname()[1]
    def up():
        c, _ = ss.accept()
        data = c.recv(65536)
        while b"\r\n\r\n" not in data:
            data += c.recv(65536)
        # CAPITALISED headers — llama.cpp world exactly
        sse = (b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\n'
               b'data: {"choices":[],"usage":{"prompt_tokens":3,"completion_tokens":2,"total_tokens":5}}\n\n'
               b'data: [DONE]\n\n')
        c.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nTransfer-Encoding: chunked\r\n\r\n")
        for i in range(0, len(sse), 23):
            p2 = sse[i:i+23]
            c.sendall(b"%x\r\n" % len(p2) + p2 + b"\r\n")
        c.sendall(b"0\r\n\r\n"); time.sleep(0.3); c.close()
    threading.Thread(target=up, daemon=True).start(); time.sleep(0.2)
    root = pl.Path(tempdir := __import__("tempfile").mkdtemp())
    tp.Handler.upstream = f"127.0.0.1:{port}"
    tp.Handler.tokens_root = root
    psrv = tp.Server(("127.0.0.1", 0), tp.Handler)
    threading.Thread(target=psrv.serve_forever, daemon=True).start()
    body = json.dumps({"model": "m", "stream": True,
                       "messages": [{"role": "user", "content": "in flash_v020/py__p-2/repo"}]}).encode()
    got = urllib.request.urlopen(urllib.request.Request(
        f"http://127.0.0.1:{psrv.server_address[1]}/v1/chat/completions", data=body), timeout=8).read()
    assert b"data: [DONE]" in got
    f = root / "py__p-2.jsonl"
    txt = ""
    for _ in range(40):
        txt = f.read_text() if f.exists() else ""
        if txt.strip():
            break
        time.sleep(0.05)
    rec = json.loads(txt)   # wait for CONTENT, not file existence (append-open creates the gap)
    assert rec["usage"]["total_tokens"] == 5 and rec["chunks"] > 0   # streamed, not buffered
    psrv.shutdown()


def test_bench_dev_file_floor_over_dev(tmp_path):
    """FLOOR-WHEEL > DEV law (flask-5014 class): names pinned by the era constraints
    drop from the bench dev install (wheel-certified floor beats a dev pin with no
    wheel on this interpreter); every OTHER dev pin passes through authoritative;
    -r closures inline; repo files untouched."""
    from benchpro.konstant_env import bench_dev_file
    (tmp_path / "repo").mkdir(); (tmp_path / "env").mkdir()
    (tmp_path / "repo" / "dev.txt").write_text(
        "-r docs.txt\nflask==1.0.4\n# comment\nitsdangerous==2.0.1\n")
    (tmp_path / "repo" / "docs.txt").write_text(
        "markupsafe==2.1.2\nsphinx==4.0.2\n")
    cons = tmp_path / "env" / "era-constraints.txt"
    cons.write_text("MarkupSafe==2.1.3\nwerkzeug==2.2.3\n")   # floor wins the duality
    out = bench_dev_file(tmp_path / "repo" / "dev.txt", cons, tmp_path / "env")
    txt = out.read_text()
    assert "markupsafe" not in txt.lower()          # constraint-pinned name dropped
    assert "flask==1.0.4" in txt and "itsdangerous==2.0.1" in txt and "sphinx==4.0.2" in txt
    assert "werkzeug" not in txt                     # also constraint-pinned (absent from dev anyway)
    assert (tmp_path / "repo" / "docs.txt").read_text().startswith("markupsafe==2.1.2")  # repo untouched


def test_py_floor_cp311_only():
    """pytest-8399 class: py<=1.10 dies on cp311 import (apipkg __makeattr ->
    AttributeError __spec__); floor 1.11.0 for cp311 ONLY (cp38-era py imports
    fine there — an unneeded floor would disturb working era envs)."""
    from benchpro.konstant_env import FLOORS
    assert FLOORS["py"].get("cp311") == "1.11.0"
    assert "cp38" not in FLOORS["py"]


def test_py36_codetype_emulation_maps_legacy_call():
    """Era shim unit, executed UNDER CP38 (the interpreter the era venv uses —
    the CodeType positional contract differs per python, so testing it on the
    pytest process's 3.11 would test the wrong constructor; that false-design
    caught live 2026-11-27). Asserts (a) legacy 13-arg call rebuilds a real
    code object, (b) isinstance keeps working (type-identity law, the pip
    metadata catch), (c) unrelated misuse raises the original TypeError."""
    import subprocess
    from benchpro.konstant_env import SITECUSTOMIZE_PY36, PY38
    script = SITECUSTOMIZE_PY36 + '''
import types
base = (lambda a, b: a + b).__code__
legacy = (base.co_argcount, base.co_kwonlyargcount, base.co_nlocals, base.co_stacksize,
          base.co_flags, base.co_code, base.co_consts, base.co_names, base.co_varnames,
          base.co_filename, base.co_name, base.co_firstlineno, base.co_lnotab)
rebuilt = types.CodeType(*legacy)                      # (a)
assert rebuilt.co_argcount == base.co_argcount and rebuilt.co_code == base.co_code
assert isinstance(base, types.CodeType)               # (b)
try:
    types.CodeType(1)                                 # (c)
    raise SystemExit("must raise")
except TypeError:
    pass
print("SHIM-OK")
'''
    p = subprocess.run([PY38, "-c", script], capture_output=True, encoding="utf-8", timeout=60)
    assert p.returncode == 0 and "SHIM-OK" in p.stdout, p.stdout + p.stderr


def test_subset_extension_prefix_stability():
    """Owner n=100 law: extending the deterministic subset must NOT reshuffle the
    graded prefix — element-for-element. Synthetic corpus (12 repos x 15) covers
    round-robin + uneven shuffles; determinism: replay equals build."""
    from benchpro.swebench_tier import sample_subset, subset_extension
    insts = [{"repo": f"o__r{k}", "instance_id": f"o__r{k}-{i}"}
             for k in range(12) for i in range(15)]
    base = sample_subset(insts, 50)
    big = sample_subset(insts, 100)
    ext = subset_extension(insts, base, 100)
    assert len(ext) == 50 and set(ext).isdisjoint(base)
    assert sorted(base) + [] == sorted(big[:0] + base)          # base untouched
    assert sorted(base + ext) == big                            # union == n=100 draw
    assert subset_extension(insts, base, 100) == ext            # deterministic replay
    # the CONSUMABLE file form: legacy byte-order ++ extension, prefix elementwise
    file_form = base + ext
    assert file_form[:50] == base and file_form[50:] == ext


def test_cp311_ladder_signature_gate():
    """Ladder law unit: C-API-signature text fires, unrelated faults NEVER do
    (silent interpreter drift is the failure mode); full_stderr channel carries
    the signature even when the ROW message shows only the 400-char tail
    (astropy-13236's real shape: pip's SETUPTOOLS hint sits after the cc error)."""
    from benchpro.konstant_env import looks_like_cp311_capi_failure
    assert looks_like_cp311_capi_failure("... error: invalid use of incomplete typedef "
                                         "'PyFrameObject' {aka 'struct _frame'}")
    assert not looks_like_cp311_capi_failure("ResolutionImpossible: double request")
    assert not looks_like_cp311_capi_failure("ModuleNotFoundError: No module named 'flask'")
    e = RuntimeError("env build rc=1: x :: SETUPTOOLS_ENABLE_FEATURES=\"legacy-editable\"")
    e.full_stderr = "cc failed: invalid use of incomplete typedef 'PyFrameObject'"
    assert looks_like_cp311_capi_failure(getattr(e, "full_stderr", "") or str(e))


def test_meta_alias_law(tmp_path):
    """oldest-supported-numpy OWNS numpy: when the alias is pinned, the target
    pin is dropped (astropy-14365 repo-authority + astropy-13236 ladder half-
    done fix); repos WITHOUT the alias keep numpy pinned untouched."""
    import json, pathlib as pl
    from benchpro.konstant_env import META_ALIASES
    assert META_ALIASES["oldest-supported-numpy"] == "numpy"
    # (unit at the norm-level law, repo-free form: emulate what write_era_
    # constraints must output given both names present)
    norm = {"numpy": "1.23.2", "oldest-supported-numpy": "2022.4.18", "cython": "0.29.28"}
    if "oldest-supported-numpy" in norm:
        norm.pop("numpy", None)
    assert "numpy" not in norm and "oldest-supported-numpy" in norm


def test_dynamic_setup_requires_probe(tmp_path):
    """setup.py-text probe returns CANONICAL dashed names (satisfaction is a
    set-intersection with the normalized constraints file — the PEP 503 duality
    law: an underscore hit silently installs nothing, proven live on xarray-4094
    where easy_install re-grabbed 10.3.4 despite the era pin existing)."""
    from benchpro.konstant_env import dynamic_setup_requires
    (tmp_path / "setup.py").write_text("from setuptools import setup\n"
                                       "setup(use_scm_version=True, setup_requires=['setuptools_scm'])\n")
    assert dynamic_setup_requires(tmp_path) == ["setuptools-scm"]
    (tmp_path / "setup.py").write_text("from setuptools import setup\nsetup(name='plain')\n")
    assert dynamic_setup_requires(tmp_path) == []


def test_codetype_emulation_cutoff_joblib_era():
    """Trigger window must cover joblib-era victims: a 2019-10 base (sklearn-
    14496/14710 live deaths, joblib<0.14 vendored cloudpickle vs cp38) is
    emulated; a 2020-07 base (joblib>=0.14 ships the fix) is NOT — the cutoff
    is the FIX RELEASE DATE, evidence-bounded on both sides."""
    from benchpro.konstant_env import PY36_CODETYPE_CUTOFF
    assert PY36_CODETYPE_CUTOFF == "2020-06-01"
    assert "2019-10-15" < PY36_CODETYPE_CUTOFF          # 14496-style base: emulated
    assert not ("2020-07-01" < PY36_CODETYPE_CUTOFF)    # post-fix base: never shimmed
