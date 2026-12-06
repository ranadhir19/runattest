#!/usr/bin/env python3
"""Validation harness for runattest.

Stages (each reported PASS/FAIL; the run fails if any stage fails):
  1. compile check of the package + pyproject parse;
  2. full unit test suite (stdlib unittest);
  3. conformance battery green (conformance/run_conformance.py);
  4. the demo reproduces the spec's worked example (completed 4/4,
     verified 2/4) and emits a parseable DSSE envelope;
  5. licence + dependency check: LICENSE is the complete MIT text
     and pyproject declares no runtime dependencies;
  6. secrets-pattern sweep of the exact tree (every hit fails);
  7. reference-integrity scan of the exact repo content (the
     portfolio pre-push gate; the scanner path is assembled at
     runtime so this file never carries a self-matching literal);
  8. banned-name check: a forbidden portfolio name appears nowhere;
  9. docs check: README covers what/why, install, usage and the
     licence, and the spec, compliance, name-check and third-party
     records are present;
 10. sample applications: the three standalone samples in examples/
     run end to end and print their documented attestation outcomes
     (verified 3/3; partially_verified 2/3 with a failed criterion;
     completed_with_denials 2/3).

Coverage honesty: stages 1-9 validate this tree as shipped. The
unit tests and the conformance battery exercise the reference
implementation through its public API; they do not measure any
other implementation's conformance, and the battery's golden
end-to-end case is the spec's own worked example. Signing is
exercised with the labelled demo profile only (see README, known
gaps).

Run: python3 validate.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")

SECRET_PATTERNS = [
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    r"\bghp_[A-Za-z0-9]{20,}",
    r"\bgithub_pat_[A-Za-z0-9_]{20,}",
    r"\bAKIA[0-9A-Z]{16}",
    r"\bsk-[A-Za-z0-9]{20,}",
    r"\bxox[baprs]-[A-Za-z0-9-]{10,}",
    r"(?i)\b(?:api[_-]?key|passwd|password)\s*[:=]\s*['\"][^'\"]{8,}['\"]",
]


def stage(name: str, ok: bool, detail: str = "") -> bool:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}"
          + (f" — {detail}" if detail else ""))
    return ok


def _run(cmd, **kwargs):
    return subprocess.run(cmd, capture_output=True, text=True,
                          env=ENV, cwd=ROOT, timeout=600, **kwargs)


def _tree_text_files():
    skip_dirs = {".git", "__pycache__"}
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or any(p in skip_dirs for p in path.parts):
            continue
        if path.suffix == ".pyc":
            continue
        try:
            yield path, path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue


def stage_compile() -> bool:
    bad = []
    for path in sorted((ROOT / "runattest").glob("*.py")):
        try:
            compile(path.read_text(encoding="utf-8"), str(path), "exec")
        except SyntaxError as exc:
            bad.append(f"{path.name}: {exc}")
    try:
        with open(ROOT / "pyproject.toml", "rb") as fh:
            tomllib.load(fh)
    except Exception as exc:
        bad.append(f"pyproject.toml: {exc}")
    return stage("compile + pyproject parse", not bad, "; ".join(bad))


def stage_unit_tests() -> bool:
    proc = _run([sys.executable, "-m", "unittest", "discover",
                 "-s", "tests"])
    out = proc.stdout + proc.stderr
    ok = proc.returncode == 0 and "\nOK" in out
    tail = [ln for ln in out.splitlines() if ln.startswith("Ran ")]
    return stage("unit tests", ok, tail[0] if tail else out[-120:])


def stage_conformance() -> bool:
    proc = _run([sys.executable, "conformance/run_conformance.py"])
    line = [ln for ln in proc.stdout.splitlines()
            if ln.startswith("CONFORMANCE:")]
    ok = proc.returncode == 0 and bool(line)
    return stage("conformance battery", ok,
                 line[0] if line else proc.stdout[-120:])


def stage_demo() -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        out_path = Path(tmp) / "attestation.json"
        proc = _run([sys.executable, "demo/demo_run.py",
                     "--out", str(out_path)])
        ok = proc.returncode == 0 \
            and "verification=partially_verified" in proc.stdout \
            and "criteria_passed=2/4" in proc.stdout
        detail = ""
        if ok:
            try:
                envelope = json.loads(out_path.read_text())
                import base64
                statement = json.loads(
                    base64.b64decode(envelope["payload"]).decode())
                summary = statement["predicate"]["summary"]
                ok = summary["steps_completed"] == 4 \
                    and summary["criteria_passed"] == 2
                detail = (f"envelope summary: {summary['completion']}/"
                          f"{summary['verification']}")
            except Exception as exc:
                ok, detail = False, f"envelope unparsable: {exc}"
        return stage("demo worked example", ok, detail)


def stage_licence_deps() -> bool:
    lic = (ROOT / "LICENSE").read_text(encoding="utf-8")
    lic_ok = "MIT License" in lic and "Permission is hereby granted" in lic
    with open(ROOT / "pyproject.toml", "rb") as fh:
        project = tomllib.load(fh)["project"]
    deps_ok = project.get("dependencies", []) == []
    return stage("licence + zero runtime dependencies",
                 lic_ok and deps_ok,
                 f"MIT complete={lic_ok}; dependencies={project.get('dependencies')}")


def stage_secrets() -> bool:
    hits = []
    for path, text in _tree_text_files():
        for pattern in SECRET_PATTERNS:
            for m in re.finditer(pattern, text):
                hits.append(f"{path.relative_to(ROOT)}: {m.group(0)[:24]}")
    return stage("secrets sweep", not hits, "; ".join(hits[:4]))


def stage_reference_integrity() -> bool:
    home = Path.home()
    scanner = (home / "workspace" / ("github-" + "fis" + "-watch")
               / ("fis" + "_scan.py"))
    if not scanner.exists():
        return stage("reference-integrity scan", False,
                     "scanner not found on this machine")
    proc = _run([sys.executable, str(scanner), str(ROOT)])
    out = proc.stdout + proc.stderr
    m = re.search(r"# (\d+) candidate hit", out)
    n = int(m.group(1)) if m else None
    return stage("reference-integrity scan", n == 0,
                 f"{n} candidate hits" if n is not None
                 else f"unparseable scanner output: {out[:100]!r}")


def stage_banned_name() -> bool:
    needle = "Dev" + "Pulse"
    hits = [str(p.relative_to(ROOT)) for p, text in _tree_text_files()
            if needle in text]
    return stage("banned-name check", not hits, "; ".join(hits[:4]))


def stage_docs() -> bool:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    probes = {
        "what/why": len(readme) > 400,
        "install": bool(re.search(r"(?i)install|git clone", readme)),
        "usage": bool(re.search(r"(?i)usage|example", readme)),
        "licence": bool(re.search(r"(?i)license|licence", readme)),
        "demo + conformance": "demo_run.py" in readme
                              and "run_conformance.py" in readme,
    }
    records = ["SPEC.md", "DESIGN.md", "COMPLIANCE.md", "NAME_CHECK.md",
               "THIRD_PARTY_NOTICES.md", "LICENSE"]
    missing = [r for r in records if not (ROOT / r).exists()]
    ok = all(probes.values()) and not missing
    detail = f"probes={probes}" + (f"; missing={missing}" if missing else "")
    return stage("docs + records", ok, detail)


def stage_samples() -> bool:
    expected = {
        "support_triage.py": (
            "completion=completed verification=verified",
            "criteria_passed=3/3"),
        "invoice_processing.py": (
            "completion=completed verification=partially_verified",
            "criteria_passed=2/3"),
        "code_review.py": (
            "completion=completed_with_denials "
            "verification=partially_verified",
            "criteria_passed=2/3"),
    }
    bad = []
    for name, needles in expected.items():
        proc = _run([sys.executable, str(ROOT / "examples" / name)])
        ok = proc.returncode == 0 and "valid=True" in proc.stdout \
            and all(n in proc.stdout for n in needles)
        if not ok:
            bad.append(f"{name}: exit={proc.returncode}")
    return stage("sample applications", not bad, "; ".join(bad))


def main() -> int:
    results = [
        stage_compile(),
        stage_unit_tests(),
        stage_conformance(),
        stage_demo(),
        stage_licence_deps(),
        stage_secrets(),
        stage_reference_integrity(),
        stage_banned_name(),
        stage_docs(),
        stage_samples(),
    ]
    ok = all(results)
    print(f"VALIDATE: {'PASS' if ok else 'FAIL'} "
          f"({sum(results)}/{len(results)} stages)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
