"""Per-episode ENV parity for the konstant ON arm (MC 12710 S3, lead ruling 2026-11-21).

Fairness gate: the official OFF arm runs each episode inside the SWE-bench per-instance
docker image where the repo is installed and testable. The ON arm's phases run headless
dsh against the host — with a bare clone the instance package is NOT importable, so
konstant's own verifier/probes go inert: flask-5014's tester logged exactly
`ModuleNotFoundError: No module named 'flask'` and the pipeline spun cycles 2-4 to a
false UNMET (4.7 h). Measuring that handicapped arm would UNDERSTATE konstant and
invalidate the A/B.

The image semantics to mirror are "latest deps AS OF THE BASE-COMMIT DATE" (images were
built in that era; SWE-bench Verified ships environment_install_cmd=None — the install
is baked). Two complementary mechanisms, both least-machinery:
  1. the repo's own full-pin dev file when it exists (pip-compile outputs), AND
  2. ERA CONSTRAINTS: every direct install_requires dependency capped to its latest
     PyPI release published on/before the base-commit date (the pip-time-machine trick)
     — proven necessary live: flask's dev file does NOT pin werkzeug (setup.cfg says
     >=), so modern werkzeug 3.1.9 floated in and produced 43 era-drift suite failures.
Every build fault RAISES: a handicapped episode must land as a loud setup_fault infra
row, never silently as a false UNMET."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional

ENV_BUILD_TIMEOUT_S = 45 * 60          # heavy C-extension builds (astropy, matplotlib)

# Era interpreter (proven live: psf__requests-1724 is requests-2.7-era — its vendored
# urllib3 imports collections.MutableMapping, REMOVED in py3.10, so its setup.py dies
# under 3.11 "Getting requirements to build editable"). Instances whose base commit
# predates 2021 run on the py3.8 venv if the host has one (3.8 still HAS the deprecated
# alias and runs the whole requests/urllib3 1.x line); everything else (Verified is
# 2021+ outside the old requests few) runs on this interpreter (3.11).
PY38 = "/home/claudecode/.local/share/uv/python/cpython-3.8.20-linux-x86_64-gnu/bin/python3.8"
ERA_PY_MIN_YEAR = 2021


def era_python(base_date: str) -> str:
    """Interpreter path for the instance era (falls back to the running interpreter —
    an honest loud build failure beats silently building the wrong-env ghost)."""
    if base_date and base_date[:4].isdigit() and int(base_date[:4]) < ERA_PY_MIN_YEAR \
            and Path(PY38).exists():
        return PY38
    return sys.executable


# BUILD-time deps (proven live on the astropy cluster): pip's build isolation does NOT
# inherit -c constraints, so `pip install -e` gave astropy-5-era builds the LATEST
# setuptools, and legacy cython 0.29 — which pyproject itself pins (cython<3.0) — died
# on `from setuptools.dep_util import newer_group` (removed in modern setuptools).
# Fix: era-pin the declared build deps INTO the venv and build --no-build-isolation.
# FLOORS keep era pins installable on the era interpreter (2013-era numpy 1.8 has no
# cp38 wheel; 2013 setuptools 1.1 breaks modern pip — the docker images of that era ran
# period tools, we approximate with the oldest installable-but-dep_util-bearing set).
# NOTE: 'setuptools' AND 'scipy' MOVED OUT to per-interpreter FLOORS (2026-11-25):
# setuptools 64.0.3 is cp311-only law (>=60 kills numpy.distutils on cp38 = fcompiler
# deaths); scipy 1.9.3 is the cp311 wheel floor (matplotlib-24026: era pick 1.9.1 has
# no cp311 wheel -> meson source build dies) but POISON on cp38 (conflicts with era
# numpy picks = ResolutionImpossible, pytest-5262/7236 live) — cp38 gets 1.3.2 there.
# 2026-11-25 matrix rerun law (paid live): a FORCED floor name must be installable
# on EVERY interpreter — cython 0.29.14 has no cp311 wheel (sdist C build died on
# xarray-6461's cp311 env) and setuptools_scm 5.0.2 demands setuptools>=42 (collided
# with the cp38 setuptools 41.0.1 floor = pytest-5262 ResolutionImpossible). Both
# MOVED to per-interpreter FLOORS below; what stays here is wheel-universal.
BUILD_FLOORS = {"wheel": "0.33.1", "numpy": "1.17.3",  # numpy floor: first cp38 wheel
                "pybind11": "2.10.4",   # py3-none-any headers, cp311-capable
                "pillow": "9.3.0"}   # first cp311 wheels (host has NO jpeg-dev: source builds die; wheel floor avoids apt mutation
# Build modules repos commonly IMPORT but forget to DECLARE (docker images preinstalled
# them; proven live: matplotlib 23299 metadata dies 'No module named pybind11'):
# Per-INTERPRETER floors: the version first installable on that interpreter, applied
# only when the era pick is older (numpy 1.17.3 precedent, generalized 2026-11-25 after
# pytest-5262: scipy 1.2.1 era-pick has no cp38 wheel and its 2019 sdist cannot build
# under py3.8). Keys: pytag. A floor with no entry for the interpreter is skipped.
FLOORS: Dict[str, Dict[str, str]] = {
    # cp38 floor 41.0.1: 2013-2015 bases pick setuptools 0.6c2-era (py2 setup.py:
    # NameError execfile under cp38 — requests-1724, mellum live 2026-11-25; the
    # unconditional 64.0.3 floor had masked this until the fcompiler scoping, which
    # correctly removed it for cp38 and opened the gap — 41.0.1 is py3-buildable AND
    # <60, so numpy.distutils stays alive (both laws satisfied)).
    "setuptools": {"cp38": "41.0.1", "cp311": "64.0.3"},
    "scipy": {"cp38": "1.3.2", "cp311": "1.9.3"},   # first cp38 / first cp311 wheels
    # xarray-6461 (base 2022-08, cp311): era picks numpy 1.22.3 / pandas 1.4.2 have
    # NO cp311 wheel (cp311 predates them; wheels landed AFTER any 2022 cutoff) ->
    # date-pick tier empty -> sdist builds died the distutils-shim AttributeError.
    "numpy": {"cp311": "1.23.2"},    # first numpy cp311 wheel (Oct-2022 upload)
    # jinja2/markupsafe PAIR (astropy-7166 layer-2, live 08:2xZ): pre-installing
    # jinja2 2.10.3 (astropy<4.0 setup_requires) with an UNPINNED markupsafe fed
    # pip-25-latest 3.0.2, which deleted soft_unicode -> `from markupsafe import
    # soft_unicode` ImportError inside astropy's helpers build. Companion floors;
    # cp311 never gets jinja2 2.x (post-2021 bases only reach that interpreter).
    # py (the library): py<=1.10's vendored apipkg __makeattr dies on cp311
    # ("AttributeError: __spec__" — pytest-8399 class, base 2021-03-04, live
    # 2026-11-27): era pytest<6 imports py, py<1.11 breaks under py>=3.10.
    # Floor at 1.11.0 on cp311 ONLY (pure-python wheel exists; cp38-era py
    # versions import fine there, don't disturb them).
    "py": {"cp311": "1.11.0"},
    "jinja2": {"cp38": "2.10.3", "cp311": "3.1.2"},
    "markupsafe": {"cp38": "1.1.1", "cp311": "2.1.3"},
    # PAIR-LAW (pytest-5262): setuptools_scm's floor must be satisfiable BY the
    # setuptools floor of the same interpreter: 4.1.2 wants setuptools>=40 (cp38
    # floor 41.0.1 OK; 5.0.2 wants >=42 = ResolutionImpossible, died live). 7.1.0
    # for cp311 (post-3.11 release, wants setuptools>=60 < the 64.0.3 floor).
    "setuptools_scm": {"cp38": "4.1.2", "cp311": "7.1.0"},
    # cython 0.29.14: cp38 wheel exists (proven); NO cp311 wheel — sdist C build
    # dies there (xarray-6461 live), so cp311 repos get the era WHEEL-TIER instead.
    "cython": {"cp38": "0.29.14"},
    "pandas": {"cp311": "1.5.0"},    # first pandas cp311 wheel
}
BUILD_ALWAYS = ("setuptools", "wheel", "pybind11", "cppy")   # cppy: kiwisolver setup_requires-era (matplotlib dep chain)


def _older(a: str, b: str) -> bool:
    """True if version string a < b (on any parse failure: floor wins — installable
    beats era-perfect)."""
    try:
        from packaging.version import Version
        return Version(a) < Version(b)
    except Exception:
        return True


def build_requires(repo: Path) -> List[str]:
    """Declared build-system names: pyproject [build-system].requires + setup.py
    setup_requires (best effort, like install_requires)."""
    names: List[str] = []
    pp = repo / "pyproject.toml"
    if pp.exists():
        m = re.search(r"(?ms)^\[build-system\].*?requires\s*=\s*\[(.*?)\]",
                      pp.read_text(encoding="utf-8", errors="replace"))
        if m:
            # TOML arrays allow BOTH quoting styles, but PEP 508 MARKERS inside a
            # double-quoted entry use single quotes (sklearn: "oldest-supported-numpy;
            # python_version!='3.10' or platform_system!='Windows' ...") — a flat
            # ["'] regex fragments those into prose package names ('3.10','Windows',
            # 'PyPy','or' -> pip 'No matching distribution for 3.10'). Parse entries
            # as top-level quoted spans; single quotes INSIDE a double-quoted entry
            # are marker prose and get spanned away. ';' splits = env-marker strip.
            text = m.group(1)
            spans = []
            for mm in re.finditer(r'"((?:[^"\\]|\\.)*)"|\'([^\']*)\'', text):
                if any(a <= mm.start() < b for a, b in spans):
                    continue                      # marker prose inside a "..." entry
                val = mm.group(1) if mm.group(1) is not None else mm.group(2)
                if mm.group(1) is not None:
                    spans.append((mm.start(1), mm.end(1)))
                n = _name(val.split(";", 1)[0])
                if n:
                    names.append(n)
    sp = repo / "setup.py"
    if sp.exists():
        m = re.findall(r"(?ms)setup_requires\s*=\s*\[(.*?)\]",
                       sp.read_text(encoding="utf-8", errors="replace"))
        names += re.findall(r"""["']([^"']+)["']""", "".join(m))
        if names and "setup_requires" in sp.read_text(encoding="utf-8",
                                                      errors="replace"):
            # belt: repos that assemble setup_requires in a VARIABLE (sklearn 10844:
            # `setup_requires=setup_requires`) evade the literal-list regex, so at
            # metadata time easy_install fetches the LATEST sdist of each requirement
            # (numpy-2.5.5.tar.gz, build fails). The docker images preinstalled the
            # scientific build stack first; same here — the era-pinned venv copies
            # then satisfy setup.py's import check and easy_install never fires.
            names += ["numpy", "scipy", "cython"]
    return sorted({n for n in (map(lambda e: _name(e.split(";", 1)[0]), names)) if n})

PKG_ALIAS = {"scikit_learn": "sklearn", "pyyaml": "yaml"}   # repo-name -> import-name


def import_candidates(pkg: str):
    """Order: alias, given spelling, dash-free spelling — deduped. Repo/PyPI names
    and import names diverge (scikit_learn imports as sklearn; live: sklearn-26194
    had a fully built era-env faulted by a naive 'import scikit_learn' gate)."""
    seen, out = set(), []
    for c in (PKG_ALIAS.get(pkg, pkg), pkg, pkg.replace("-", "_")):
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out

DEV_PIN_CANDIDATES = ("requirements-dev.txt", "requirements/dev.txt",
                      "requirements/py3.txt", "test_requirements.txt",
                      "requirements-test.txt")


def install_requires(repo: Path) -> List[str]:
    """Direct dependency spec strings from the repo's own declarations (best effort:
    pyproject [project].dependencies, setup.cfg [options], setup.py install_requires)."""
    specs: List[str] = []
    pp = repo / "pyproject.toml"
    if pp.exists():
        m = re.search(r"(?ms)^\[project\].*?dependencies\s*=\s*\[(.*?)\]",
                      pp.read_text(encoding="utf-8", errors="replace"))
        if m:
            specs += re.findall(r"""["']([^"']+)["']""", m.group(1))
    sc = repo / "setup.cfg"
    if sc.exists():
        m = re.search(r"(?m)^install_requires\s*=([^[]*)", sc.read_text(encoding="utf-8",
                                                                         errors="replace"))
        if m:
            specs += [l.strip() for l in m.group(1).splitlines() if l.strip()]
    sp = repo / "setup.py"
    if sp.exists():
        m = re.search(r"install_requires\s*=\s*\[(.*?)\]", sp.read_text(encoding="utf-8",
                                                                        errors="replace"),
                      re.S)
        if m:
            specs += re.findall(r"""["']([^"']+)["']""", m.group(1))
    return specs


# SETUP_TOOL PROBES (pydata__xarray-4094 class, live 2026-11-28 17:01Z):
# a DYNAMIC setup_requires=["setuptools_scm"] (setup.py-only repos, no pyproject)
# is invisible to build_requires(); unsatisfied under nb, era setuptools 41
# easy_installs the LATEST (2026's 10.3.4) into .eggs, whose egg_info hook then
# dies on the era setuptools (AttributeError: ignore_egg_info_in_manifest).
# Same disease as astropy-7166 (whose fix pre-installed floor names) — the
# remedy generalizes: text-scan setup.py/setup.cfg for known build-tool names
# and feed them through the SAME era-pinned satisfaction channel. Family grows
# per live class (stop-and-classify), never speculative.
SETUP_TOOL_PROBES = ("setuptools_scm",)


def dynamic_setup_requires(repo: Path) -> List[str]:
    hits = []
    for fn in ("setup.py", "setup.cfg"):
        f = repo / fn
        if f.exists():
            txt = f.read_text(encoding="utf-8", errors="replace")
            hits += [n for n in SETUP_TOOL_PROBES if n in txt]
    # canonical (dashed) shape — the constraints file names are normalized and
    # the satisfaction set-intersection is by exact string (PEP 503 duality,
    # the family law: setuptools_scm != setuptools-scm for set arithmetic).
    return sorted({re.sub(r"[-_.]+", "-", n).lower() for n in hits})


def _name(spec: str) -> Optional[str]:
    m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)", spec.strip())
    return m.group(1) if m else None


def repo_spec_map(repo: Path) -> Dict[str, str]:
    """{name_lower: merged specifier} from the repo's OWN declarations — the docker
    images resolved deps under these same specs, so era picks must satisfy them
    (proven live: seaborn-3069 declares matplotlib!=3.6.1 — 'latest <= base-date'
    picked EXACTLY the forbidden buggy release -> ResolutionImpossible)."""
    out: Dict[str, str] = {}
    for spec in install_requires(repo) + build_requires(repo):
        m = re.match(r"([A-Za-z0-9][A-Za-z0-9._-]*)\s*([^;]*)", spec.strip())
        if not m:
            continue
        n = m.group(1).lower()
        out[n] = (out.get(n, "") + "," + m.group(2).strip()).strip(",")
    return out


def pick_era_versions(names: List[str], cutoff: str,
                      fetch: Callable[[str], Dict],
                      specs: Optional[Dict[str, str]] = None,
                      pytag: str = "") -> Dict[str, str]:
    """{name: HIGHEST version whose newest file was uploaded <= cutoff (YYYY-MM-DD)} —
    the 'latest as of that date' semantics. Unfetchable names SKIPPED (dep floats;
    honest partial parity, no raise).

    pytag ('cp38'/'cp311'): TWO-TIER interpreter-wheel awareness (scipy-1.2.1 class,
    pytest-5262 live 2026-11-25 — a pure date pick chose scipy 1.2.1 for a 2019 cutoff
    but it has NO cp38 wheel and its 2019 sdist cannot build under py3.8): among
    <=-cutoff candidates, versions that ship an installable wheel for that interpreter
    WIN over sdist-only ones; sdist-only picks stand only when no wheel-verified
    version exists (cppy/pybind11 sdist-only packages keep working)."""
    try:
        from packaging.version import InvalidVersion, Version
    except ImportError:                                # belt: date-order fallback
        Version = InvalidVersion = None
    out: Dict[str, str] = {}
    try:
        from packaging.specifiers import InvalidSpecifier, SpecifierSet
    except ImportError:
        SpecifierSet = InvalidSpecifier = None
    for name in names:
        spec = None
        raw = (specs or {}).get(name.lower(), "")
        if raw and SpecifierSet is not None:
            try:
                spec = SpecifierSet(raw)
            except Exception:
                spec = None
        try:
            rel = fetch(name).get("releases") or {}
        except Exception:
            continue
        cand: List = []
        wcert: List = []
        for ver, files in rel.items():
            flist = files if isinstance(files, list) else []
            dates = [f.get("upload_time_iso_8601", "")[:10] for f in flist]
            newest = max(dates, default="")
            if not newest or re.search(r"(a|b|rc|dev)\d*$", ver, re.I):
                continue
            if newest > cutoff:
                continue                              # date pick is era-only (post-cutoff
                                                      # installability is the FLOOR lever's
                                                      # job: FLOORS, per interpreter, below)
            if spec is not None and not spec.contains(ver):
                continue                              # repo's own exclusion/spec wins
            try:
                v = (Version(ver), ver)               # type: ignore[arg-type]
            except Exception:
                continue                              # unparseable version: skip
            cand.append(v)
            if pytag and any(pytag in (f.get("filename") or "") or
                             "py3-none-any" in (f.get("filename") or "") or
                             "py2.py3-none-any" in (f.get("filename") or "")
                             for f in flist):
                wcert.append(v)
        # Tier 1: era wheel-verified (highest <= cutoff).
        # Era WHEEL-VERIFIED wins over era sdist-only (scipy-1.2.1 class: same-date
        # candidates, only one installable on this interpreter); sdist-only picks
        # stand when no era wheel exists (cppy/pybind11 — and those sdists DO build).
        # When the interpreter post-dates the ENTIRE era's wheels (2019-05 scipy:
        # cp38 wheels only exist from 2019-11), installability is restored by the
        # per-interpreter FLOORS below — the numpy==1.17.3 precedent, made general.
        pool = wcert or cand
        if pool:
            out[name] = max(pool, key=lambda t: t[0])[1]
    return out


def _fetch_pypi(name: str) -> Dict:
    with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/json", timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def _base_date(repo: Path, sha: str = "") -> str:
    """Committer date of the instance's BASE COMMIT (never HEAD — a kept/retried repo
    may sit on episode commits dated today; proven on flask-5014 where HEAD-date 2026
    pinned werkzeug 3.1.9 as 'era', silently un-fixing the handicap)."""
    args = ["git", "-C", str(repo), "log", "-1", "--format=%cd",
            "--date=format:%Y-%m-%d"] + ([sha] if sha else [])
    p = subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace", timeout=60)
    return p.stdout.strip() if p.returncode == 0 and p.stdout.strip() else ""


def dev_pins(dev_file: Optional[Path]) -> Dict[str, str]:
    """{name_lower: pinned_version} from a pip-compile file, following -r includes
    (flask's dev.txt pulls tests.txt/docs.txt). These pins are AUTHORITATIVE; era
    constraints then cover only what the file leaves floating (werkzeug's case)."""
    pins: Dict[str, str] = {}
    if dev_file is None:
        return pins
    seen, stack = set(), [dev_file]
    while stack:
        f = stack.pop()
        if f in seen or not f.exists():
            continue
        seen.add(f)
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.split("#")[0].strip()
            m = re.match(r"^-r\s+(\S+)", line)
            if m:
                stack.append((f.parent / m.group(1)).resolve())
                continue
            m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([A-Za-z0-9.*+_!-]+)", line)
            if m:
                pins[m.group(1).lower()] = m.group(2)
    return pins


def bench_dev_file(dev: Path, cons: Path, env_dir: Path) -> Path:
    """Bench-side filtered copy of the repo's dev-requirements closure: -r includes
    inlined, names pinned by the era-constraints file dropped (constraint side wins —
    the wheel-certified floor beats a dev pin with no wheel on this interpreter;
    all other dev pins pass through authoritative)."""
    pinned = set()
    if cons.exists():
        for l in cons.read_text(encoding="utf-8", errors="replace").splitlines():
            if "==" in l:
                nk = re.sub(r"[-_.]+", "-", l.split("==")[0]).lower()
                pinned.add(nk)
    out_lines: list = []
    seen, stack = set(), [dev]
    while stack:
        f = stack.pop()
        if f in seen or not f.exists():
            continue
        seen.add(f)
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.split("#")[0].strip()
            if not line:
                continue
            m = re.match(r"^-r\s+(\S+)", line)
            if m:
                stack.append((f.parent / m.group(1)).resolve())
                continue
            m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([A-Za-z0-9.*+_!-]+)", line)
            if m:
                nk = re.sub(r"[-_.]+", "-", m.group(1)).lower()
                if nk in pinned:
                    continue
            out_lines.append(line)
    dest = env_dir / "dev-requirements.bench.txt"
    dest.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return dest


def install_floor_names(pytag: str):
    """Floor names step 38 PRE-INSTALLS for this interpreter (setup_requires
    satisfaction). LAW: anything installed must be constraints-pinned — a name with
    no entry for this pytag is NOT installed (that is why scipy/pandas exist only
    where they have wheels; and why markupsafe/jinja2 are per-interpreter)."""
    return sorted(set(BUILD_FLOORS) | {k for k, by_py in FLOORS.items() if by_py.get(pytag)})


def write_era_constraints(repo: Path, dest: Path, skip: Optional[Dict[str, str]] = None,
                          base_sha: str = "", base_date: str = "",
                          names_extra=None) -> Path:
    """Constraints: direct deps pinned to latest <= base-date, EXCEPT deps the repo's
    own dev file already pins (those win — double-pinning differently = Resolution-
    Impossible, proven live on jinja2)."""
    cutoff = base_date or _base_date(repo, base_sha) \
        or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    names = sorted({n for n in map(_name, install_requires(repo)) if n}
                   | set(build_requires(repo)) | set(BUILD_ALWAYS)
                   | {str(x) for x in (names_extra or ())})
    if "oldest-supported-numpy" in names:
        # astropy's OWN era-mechanism for numpy (meta pins numpy per interpreter,
        # e.g. 1.23.4 for cp311 on 2022.11.19) — my numpy== pin would collide
        # (ResolutionImpossible, proven live on astropy-14365). Repo authority wins.
        names = [n for n in names if n != "numpy"]
    skip = skip or {}
    names = [n for n in names if n.lower() not in skip]
    pybin = era_python(cutoff)
    # tag off the ACTUAL interpreter: PY38 branch is 3.8 by construction; the default
    # branch runs THIS python (path carries no version — sys.version_info does).
    pytag = "cp38" if pybin == PY38 else f"cp{sys.version_info[0]}{sys.version_info[1]}"
    pins = pick_era_versions(names, cutoff, _fetch_pypi, specs=repo_spec_map(repo),
                             pytag=pytag)
    # Unconditional installability floors (numpy 1.17.3 = first cp38 wheel; wheel,
    # cython, setuptools_scm eras) — every one of these has a wheel on both paths.
    for k, floor in BUILD_FLOORS.items():
        # UNCONDITIONAL: step 38 PRE-INSTALLS every floor name (setup_requires
        # satisfaction, astropy-7166 class) -> it must be constraints-pinned even
        # when the repo never declares it (unpinned = pip 25 latest = 2026 package
        # in an era venv, the exact drift the era system exists to prevent).
        if k not in pins or _older(pins[k], floor):
            pins[k] = floor
    # Per-INTERPRETER floors (FLOORS): a floor absent for this interpreter is skipped
    # — that is the fcompiler law (no cp38 setuptools floor: >=60 kills
    # numpy.distutils) and the ResolutionImpossible law (no cp38 scipy 1.9.3: wants
    # numpy>=1.17.3 vs era picks — pytest-5262/7236, both reproduced live).
    for k, by_py in FLOORS.items():
        floor = by_py.get(pytag)
        if floor is None:
            continue
        if k not in pins or _older(pins[k], floor):
            pins[k] = floor
    # PEP 503 NAME CANONICALIZATION (pytest-5262, died live 09:0xZ): the repo may
    # declare 'setuptools-scm' while FLOORS keys it 'setuptools_scm' — pip binds
    # BOTH constraint spellings to ONE distribution -> ==3.3.3 AND ==4.1.2 =
    # ResolutionImpossible. Collapse to the canonical key, keeping the HIGHER pin
    # (that IS the floor semantics).
    import re as _re
    norm: Dict[str, str] = {}
    for k, v in pins.items():
        nk = _re.sub(r"[-_.]+", "-", k).lower()
        if nk not in norm or _older(norm[nk], v):
            norm[nk] = v
    # META-ALIAS LAW (astropy-13236 ladder-step, live 2026-11-28 00:5xZ): a
    # meta-package whose whole purpose is to PIN another distribution
    # (oldest-supported-numpy -> numpy==<exact>) is a NAME ALIAS, not a dep:
    # installed next to the real target pin it double-requests exactly like the
    # PEP 503 duality — and unlike that family the alias carries NO content,
    # so dropping it loses nothing. Canonical rule: if the TARGET is pinned,
    # the ALIAS is dropped from the install set AND the constraints.
    # (completes the OLD astropy-14365 lesson — repo authority over
    # oldest-supported-numpy — which was HALF DONE: numpy left NAMES but stayed
    # in the pins, so any install pulling the alias still collided with the
    # numpy== pin the moment OSN's mapping differed from the era pick
    # (astropy-13236 cp38-ladder, OSN->1.21.3 vs pin 1.23.2, live 00:5xZ).
    # Direction: the ALIAS owns the target — drop the TARGET's pin, keep OSN's
    # era-mapping (it is wheel-certified BY DESIGN: that is what OSN is for).)
    for alias, target in META_ALIASES.items():
        if alias in norm:
            norm.pop(target, None)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("".join(f"{k}=={v}\n" for k, v in norm.items()), encoding="utf-8")
    return dest


SITECUSTOMIZE_PY36 = '''# ERA EMULATION (bench-pro, MC 12710, disclosed): base-era py3.6 semantics
# vendored into a cp38 venv. sklearn 0.21-era cloudpickle builds types.CodeType
# with the pre-3.8 positional signature — dies on cp38 ("an integer is required
# (got type bytes)"). A true 3.6 interpreter is unobtainable on this host (uv
# python-build-standalone floor is 3.8; no conda/deadsnakes-3.6). The shim:
#  - lives in the ENV VENV ONLY (repo files never touched: patch purity);
#  - keeps TYPE IDENTITY: isinstance(x, types.CodeType) must keep working
#    (a plain function shim broke pip metadata gen with 'isinstance() arg 2
#    must be a type' — live catch 2026-11-27 02:2xZ); __instancecheck__/
#    __getattr__ delegate to the real class;
#  - re-dispatches ONLY the legacy 13/14/15-positional call shape (insert
#    posonlyargcount=0, pad freevars/cellvars); every other error re-raises
#    the ORIGINAL TypeError untouched.
import types

_real = types.CodeType


class _CodeTypeShim:
    __slots__ = ()

    def __call__(self, *a):
        try:
            return _real(*a)
        except TypeError:
            if len(a) in (13, 14, 15):
                b = (a[0], 0) + tuple(a[1:])
                while len(b) < 16:
                    b = b + ((),)
                return _real(*b)
            raise

    def __instancecheck__(self, obj):
        return isinstance(obj, _real)

    def __subclasscheck__(self, cls):
        return issubclass(cls, _real)

    def __getattr__(self, name):
        return getattr(_real, name)


types.CodeType = _CodeTypeShim()
'''


def write_py36_emulation(env_dir: Path) -> None:
    """Install the era shim + its disclosure stamp (sitecustomize is auto-
    imported by every python start inside the venv)."""
    sp = env_dir / "lib" / "python3.8" / "site-packages"
    sp.mkdir(parents=True, exist_ok=True)
    (sp / "sitecustomize.py").write_text(SITECUSTOMIZE_PY36, encoding="utf-8")
    (env_dir / ".emulates_py36_codetype").write_text("cloudpickle-pre-0.7 vs cp38; see SITECUSTOMIZE_PY36\n", encoding="utf-8")


# BUILD-FAIL->CP38 LADDER (astropy-13236 class, live 2026-11-28 00:2xZ): the
# committer-date era law can hand a >=2021 date to code that is genuinely
# 2019-era (backport/rebase histories) — 2019 C-extension sources die on the
# cp311 CPython C-API (PyFrameObject incomplete typedef; classic Cython-0.29-
# era breakage). The build failure itself is the era detector: a repo whose C
# sources COMPILE under cp311 is legitimately cp311-hosted; one that dies at
# the cc step with the C-API signature is not. One-shot ladder cp311 -> cp38
# (all FLOORS carry cp38 entries — wheel law re-checked per interpreter),
# disclosed by stamp .era_fallback_cp38 -> row note. SIGNATURE-GATED:
# non-compile faults never trigger the ladder (no silent interpreter drift).
CP311_CAPI_SIGNATURES = ("invalid use of incomplete typedef",
                         "PyFrameObject", "DistutilsExecError")


META_ALIASES = {"oldest-supported-numpy": "numpy"}   # meta -> the distribution it pins
# Era cap the ladder forces when cc proves a lying committer-date: strictly
# pre-2021 (the numpy>=1.20 np.float removal is the outer boundary of what
# 2019 C/API code can run against; mirrors era_python's <2021 -> PY38 rule).
LADDER_DATE_FORCE = "2020-12-31"
# vendored-cloudpickle era window end (joblib 0.14 release, 2020-06; see the
# raise-comment at the trigger site — two live legs: 2018/2019 bases (first
# window) and 2019-10 joblib era-picks (raised window), victims differ, cure
# identical: the _CodeTypeShim in the env venv only).
PY36_CODETYPE_CUTOFF = "2020-06-01"


def looks_like_cp311_capi_failure(err: str) -> bool:
    return any(sig in err for sig in CP311_CAPI_SIGNATURES)


def _ensure_env_inner(repo: Path, instance: Dict[str, str], env_dir: Path,
                      timeout_s: int, py_force: Optional[str] = None,
                      date_force: Optional[str] = None) -> Path:
    """Build (or reuse) a per-episode venv: repo editable, era-correct deps, pytest.
    Idempotent via a stamp (resume retries keep the 20-min astropy build). Faults raise.
    Returns env_dir (phases use env_dir/bin/python). py_force = the cp38 LADDER
    override (PARAMETER, never a global era_python patch: env builds run
    concurrently in the pool — a module-level swap would leak across episodes;
    my first draft of this did exactly that and died at the read-back)."""
    pkg = instance["repo"].rsplit("/", 1)[-1].replace("-", "_")   # pallets/flask -> flask
    stamp = env_dir / ".built"
    # LADDER LAW v2 (astropy-13236, deepened same hour): when the cc step's
    # C-API death proves the committer-date lied (2019 C sources under a
    # >=2021 date), EVERY era decision must follow the code-era, not just the
    # interpreter: date_force pins the constraint cut to the pre-break era too
    # (else era picks like numpy>=1.20 / pandas>=1.5 outlive the code — np.float
    # removal is 1.20, exactly why 2019 code dies; era-cut and interpreter are
    # the SAME era law, they fall together).
    base_date = date_force or _base_date(repo, instance.get("base_commit", ""))
    py = py_force or era_python(base_date)
    want = f"{repo} {pkg} {Path(py).name} {base_date[:4]}"
    if stamp.exists() and stamp.read_text(encoding="utf-8", errors="replace") == want:
        return env_dir
    shutil.rmtree(env_dir, ignore_errors=True)
    envpy = env_dir / "bin" / "python"

    def run(cmd: list, tmo: int) -> None:
        p = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=tmo)
        if p.returncode != 0:
            full = p.stderr or p.stdout or ""
            err = RuntimeError(f"env build rc={p.returncode}: {cmd[1:4]} :: {full[-400:]}")
            err.full_stderr = full          # ladder's signature check reads the FULL
            raise err                       # stderr; the row keeps the 400-char tail

    run([py, "-m", "venv", str(env_dir)], 600)
    run([str(envpy), "-m", "pip", "install", "-q", "--upgrade", "pip"], 600)
    # ERA EMULATION (sklearn-13439/12585 class, live 2026-11-27 02:1xZ, root-
    # caused): 2019-era repos vendor cloudpickle<0.7 whose types.CodeType call
    # shape dies on cp38 (and 3.6 is unobtainable on this host — uv floor 3.8).
    # base<2019-07 && cp38 -> legacy-call shim inside the ENV VENV (repo files
    # never touched). Disclosed by stamp + row note; witness gate = the same
    # official grading as every other instance.
    # CUTOFF RAISED 2019-07-01 -> 2020-06-01 (sklearn-14496/14710, live 2026-11-29
    # 07:10Z): the SAME vendored-cloudpickle victim rode in EARLIER than the first
    # window via JOBLIB (joblib/externals/cloudpickle dies CodeType-13-positional
    # on cp38 for any base whose era-pick is joblib < 0.14 — released 2020-06 with
    # the 3.8-safe cloudpickle). The cutoff is that release date, not a magic
    # month: every era-pick at/after ships the fix; every pick before needs the
    # shim on cp38. Rows carry the disclosure stamp either way.
    if py == PY38 and base_date and base_date < PY36_CODETYPE_CUTOFF:
        write_py36_emulation(env_dir)
    dev = next((repo / c for c in DEV_PIN_CANDIDATES if (repo / c).exists()), None)
    dyn = dynamic_setup_requires(repo)
    cons = write_era_constraints(repo, env_dir / "era-constraints.txt",
                                 skip=dev_pins(dev),
                                 base_sha=instance.get("base_commit", ""),
                                 base_date=base_date, names_extra=dyn)
    cc = ["-c", str(cons)] if cons.exists() and cons.read_text(encoding="utf-8", errors="replace") else []
    pip = [str(envpy), "-m", "pip", "install", "-q", "--disable-pip-version-check"]
    # BUILD_ALWAYS installs UNCONDITIONALLY. A repo may DECLARE one of these bare
    # names (astropy: "wheel"); the old `not in declared` filter then dropped it from
    # BOTH lists (breq skips BUILD_ALWAYS names too) -> wheel never installed -> era
    # setup.py metadata build died "invalid command 'bdist_wheel'" (fresh astropy env,
    # MC 12710 2026-11-23; 1f6c833 regression). The era-constraints file pins every
    # install anyway, so declaring-and-installing is conflict-safe by construction.
    breq = [n for n in build_requires(repo) if n not in BUILD_ALWAYS]
    # SETUP_REQUIRES SATISFACTION (astropy-7166 class — dynamic setup_requires lists
    # are invisible to the static parser above): with --no-build-isolation, an
    # UNSATISFIED setup_requires makes era setuptools easy_install the LATEST release
    # (2026 setuptools_scm 9.x -> dies importing through setuptools 41: "No module
    # named 'setuptools.errors'"). Pre-installing every BUILD_FLOORS name in-venv
    # satisfies setup_requires at era versions -> easy_install never reaches network.
    # Install set == floor names PRESENT IN THE CONSTRAINTS FILE (written above from
    # the same per-interpreter resolution): agreement by construction, unpinned
    # installs impossible. Satisfies dynamic setup_requires in-venv at era versions
    # (astropy-7166: unsatisfied -> era setuptools easy_installs 2026 wheels).
    _floor_names = set(BUILD_FLOORS) | set(FLOORS) | {str(h) for h in dyn}
    _cons_names = {l.split("==")[0] for l in (cons.read_text(encoding="utf-8", errors="replace").splitlines() if cons.exists() else [])}
    breq = sorted(set(breq) | ((_floor_names & _cons_names) - set(BUILD_ALWAYS)))
    # --no-build-isolation HERE TOO (pytest-5262 class, 2026-11-25): isolation pulls
    # the MODERN setuptools to build era sdists (cython==0.29.14 metadata died on it),
    # leaving the venv half-built (wheel/setuptools-scm never landed) and the repo
    # metadata step then easy_installing latest setuptools_scm into .eggs (py3.8-
    # incompatible typing_extensions -> AttributeError). The era venv's own setuptools
    # builds era sdists fine; every name is constraints-pinned.
    run(pip + ["--no-build-isolation"] + list(BUILD_ALWAYS) + breq + cc, 900)  # era build deps, in-venv
    nb = ["--no-build-isolation"]                           # uses the pins we just made
    p = subprocess.run(pip + nb + ["-e", f'{repo}[test]'] + cc, capture_output=True,
                       encoding="utf-8", errors="replace", timeout=timeout_s)
    if p.returncode != 0:
        run(pip + nb + ["-e", str(repo)] + cc, timeout_s)
    if dev:
        # FLOOR-WHEEL > DEV LAW (flask-5014 ResolutionImpossible class, live 2026-11-26
        # 18:3xZ, reproduced): dev pins are AUTHORITATIVE for what they resolve, but a
        # repo's pip-compile closure can pin a name at a version with NO WHEEL on our
        # interpreter (maintenance-1.0.x docs.txt pinned markupsafe==2.1.2, pre-cp311)
        # while the wheel-certified era FLOOR wrote ==2.1.3 into the constraints file —
        # the raw -r install then double-requests the name at BOTH versions: deadlock
        # by construction. Fix by law, not by patch: the constraint file is the single
        # authority for installability, so dev LINES whose name the constraints pin
        # are dropped from the bench-side dev install (the floor version is already
        # installed; dev keeps every name constraints leave alone — authority for the
        # rest untouched). REPO FILES ARE NEVER EDITED (patch purity).
        run(pip + ["-r", str(bench_dev_file(dev, cons, env_dir))] + cc, timeout_s)
    run(pip + ["pytest<8", "pytest-rerunfailures", "pytest-xdist"] + cc, 900)
    # PyPI/repo name != import name (scikit_learn imports as sklearn): try the
    # alias table then both spellings before declaring the env dead (build succeeded
    # live on sklearn-26194; only this gate mis-named it).
    last: Exception = RuntimeError("import gate: no candidates")
    for cand in import_candidates(pkg):
        try:
            run([str(envpy), "-c", f"import {cand}"], 300)
            break
        except RuntimeError as exc:
            last = exc
    else:
        raise last
    env_dir.mkdir(parents=True, exist_ok=True)                    # (venv made it; belt)
    stamp.write_text(want, encoding="utf-8")
    return env_dir


def ensure_env(repo: Path, instance: Dict[str, str], env_dir: Path,
               timeout_s: int = ENV_BUILD_TIMEOUT_S) -> Path:
    """Public entry: _ensure_env_inner + the cp311->cp38 C-API ladder (see
    CP311_CAPI_SIGNATURES law). Fires only when the era pick was NOT cp38, the
    failure carries the C-API/compile signature, and no fallback stamp exists."""
    try:
        return _ensure_env_inner(repo, instance, env_dir, timeout_s)
    except RuntimeError as e:
        msg = getattr(e, "full_stderr", None) or str(e)   # 400-char row tail would
        base_date = _base_date(repo, instance.get("base_commit", ""))  # miss the sig
        if (era_python(base_date) != PY38
                and looks_like_cp311_capi_failure(msg)
                and not (env_dir / ".era_fallback_cp38").exists()):
            shutil.rmtree(env_dir, ignore_errors=True)
            env_dir.mkdir(parents=True, exist_ok=True)
            (env_dir / ".era_fallback_cp38").write_text(
                f"committer-date era {base_date} -> cp311; cc step died on the "
                "CPython C-API signature; one-shot cp38 rebuild (law in "
                "konstant_env.CP311_CAPI_SIGNATURES)\n", encoding="utf-8")
            return _ensure_env_inner(repo, instance, env_dir, timeout_s,
                                     py_force=PY38, date_force=LADDER_DATE_FORCE)
        raise
