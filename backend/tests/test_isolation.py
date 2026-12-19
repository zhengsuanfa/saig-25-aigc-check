"""Static + process-level guarantees that the detector cannot see answers, file
names, hashes or metadata, and that only the isolated scorer opens the answer key.

Comments and docstrings are ignored (they legitimately *describe* the rule);
only code tokens, string literals used by code, identifiers and imports count.
"""
from __future__ import annotations

import ast
import inspect
import os
import subprocess
import sys
from pathlib import Path

import pytest

from testkit import BACKEND_DIR

pytestmark = pytest.mark.unit

APP = BACKEND_DIR / "app"
ANSWER_ALLOWED = {"app/judge/scoring.py", "app/routers/judge.py", "app/judge/cases.py"}
MUST_NOT_KNOW_ANSWERS = ["app/detect/", "app/worker.py", "app/routers/works.py", "app/metadata/", "app/jobs.py",
                         "app/imaging.py", "app/storage.py", "app/common.py", "app/routers/artifacts.py",
                         "app/routers/metadata.py", "app/routers/sources.py"]


def _rel(p: Path) -> str:
    return p.relative_to(BACKEND_DIR).as_posix()


def _code_tokens(path: Path) -> list[str]:
    """Identifiers, attribute names, import names and non-docstring string constants."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    doc_nodes = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
                    and isinstance(body[0].value.value, str):
                doc_nodes.add(id(body[0].value))
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            out.append(node.id)
        elif isinstance(node, ast.Attribute):
            out.append(node.attr)
        elif isinstance(node, ast.arg):
            out.append(node.arg)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.append(node.name)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in doc_nodes:
            out.append(node.value)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            mod = getattr(node, "module", None) or ""
            out.append(mod)
            out.extend(a.name for a in node.names)
    return out


def _app_files() -> list[Path]:
    return sorted(APP.rglob("*.py"))


def test_answer_key_named_only_in_judge_scoring_modules():
    offenders = {}
    for f in _app_files():
        rel = _rel(f)
        hits = [t for t in _code_tokens(f) if "answer-key" in t.lower() or "answer_key" in t.lower()]
        if hits and rel not in ANSWER_ALLOWED:
            offenders[rel] = hits
    assert offenders == {}
    # and the default key is opened in exactly one place
    openers = [_rel(f) for f in _app_files() if "answer-key.csv" in _code_tokens(f)]
    assert set(openers) <= {"app/judge/scoring.py", "app/routers/judge.py"}
    assert "app/judge/scoring.py" in openers


@pytest.mark.parametrize("prefix", MUST_NOT_KNOW_ANSWERS)
def test_business_code_never_mentions_answers_or_scoring(prefix):
    files = [f for f in _app_files() if _rel(f).startswith(prefix)]
    assert files, prefix
    for f in files:
        toks = _code_tokens(f)
        bad = [t for t in toks if "answer" in t.lower() or t in ("scoring", "app.judge", "judge") or "judge.scoring" in t]
        assert not bad, (_rel(f), bad)


def test_detector_only_sees_pixels():
    forbidden = {"original_name", "originalName", "sha256", "sha256_bytes", "storage_path", "filename", "upload_name",
                 "implicit", "implicit_json", "work_id", "answer", "visible", "expectedLocation", "fixtures_dir", "exiftool"}
    for f in sorted((APP / "detect").glob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        toks = set(_code_tokens(f))
        assert not (toks & forbidden), (_rel(f), toks & forbidden)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                # only same-package imports (level 1) or third-party/stdlib (level 0, not 'app')
                assert node.level <= 1, (_rel(f), node.module)
                assert not (node.level == 0 and (node.module or "").startswith("app")), (_rel(f), node.module)
                if node.level == 1:
                    assert node.module in (None, "ocr", "lexicon"), (_rel(f), node.module)
            if isinstance(node, ast.Import):
                assert not any(a.name.startswith("app") for a in node.names), _rel(f)
    from app.detect.detector import detect_image

    assert list(inspect.signature(detect_image).parameters) == ["img"]


def test_worker_passes_only_decoded_pixels_to_detector():
    src = (APP / "worker.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "detect_image"]
    assert len(calls) == 1
    call = calls[0]
    assert len(call.args) == 1 and not call.keywords
    assert isinstance(call.args[0], ast.Name) and call.args[0].id == "img"


def test_importing_business_modules_does_not_load_scorer(tmp_path):
    env = {**os.environ, "YINHE_ENV": "test", "YINHE_DATA_DIR": str(tmp_path / "data"), "PYTHONPATH": str(BACKEND_DIR)}
    code = ("import sys, app.worker, app.routers.works, app.routers.artifacts, app.routers.metadata, app.routers.sources, "
            "app.detect.detector; print(sorted(m for m in sys.modules if m.startswith('app.judge')))")
    out = subprocess.run([sys.executable, "-c", code], cwd=str(BACKEND_DIR), env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "[]", out.stdout
