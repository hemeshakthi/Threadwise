import json
import pathlib
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.backend.config import settings
from src.backend.database import init_db
from src.backend.main import app

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_no_hardcoded_sample_participant_names_in_application_code():
    """Verifies zero hardcoded sample-chat participant names or project title exist in src/."""
    forbidden = ["campuscart", "aarav", "meera", "26 nov final", "27 nahi", "no razorpay"]
    hits = []
    for p in (REPO_ROOT / "src").rglob("*"):
        if not p.is_file():
            continue
        if any(seg in str(p) for seg in ("node_modules", "dist", "__pycache__")):
            continue
        if p.suffix not in (".py", ".ts", ".tsx"):
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore").lower()
        for tok in forbidden:
            if tok in txt:
                hits.append(f"{p}:{tok}")
    assert hits == [], f"Found hardcoded sample-chat references: {hits}"


def test_portable_cli_runs_on_supplied_and_arbitrary_second_chat(tmp_path):
    # 1. Supplied chat JSON CLI checks (--state --json and --question --json)
    state_res = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "run.py"),
            "--chat",
            str(REPO_ROOT / "data" / "team_chat.txt"),
            "--state",
            "--json",
            "--no-interactive",
        ],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=True,
    )
    state_out = json.loads(state_res.stdout)
    assert len(state_out["decisions"]) >= 1
    assert len(state_out["tasks"]) >= 1

    res1 = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "run.py"),
            "--chat",
            str(REPO_ROOT / "data" / "team_chat.txt"),
            "--question",
            "What is the final demo date?",
            "--json",
            "--no-interactive",
        ],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=True,
    )
    out1 = json.loads(res1.stdout)
    assert out1["result_status"] in ("SUPPORTED", "PARTIAL")
    assert "26 nov" in out1["answer_text"].lower()

    # 2. Completely different arbitrary second chat
    custom_chat = tmp_path / "arbitrary_project.txt"
    custom_chat.write_text(
        "10/07/2026, 09:00 am - Vikram: Final decision: Migrate billing service to FastAPI.\n"
        "10/07/2026, 09:15 am - Sanya: Task split: Vikram - billing migration + Sanya - webhook retry.\n"
        "10/07/2026, 09:20 am - Sanya: Webhook retry is done and deployed.\n",
        encoding="utf-8",
    )
    res2 = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "run.py"),
            "--chat",
            str(custom_chat),
            "--question",
            "Who handles billing migration?",
            "--json",
            "--no-interactive",
        ],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=True,
    )
    out2 = json.loads(res2.stdout)
    assert out2["result_status"] in ("SUPPORTED", "PARTIAL")
    assert "vikram" in out2["answer_text"].lower() or any(
        "vikram" in (c.get("exact_excerpt", "") + (c.get("sender") or "")).lower()
        for c in out2["citations"]
    )


def test_thirty_golden_and_adversarial_questions_meet_acceptance():
    from scripts.evaluate_phase17_golden import evaluate_all

    summary = evaluate_all()
    assert summary["total"] == 30
    assert summary["passed"] >= 27, f"Expected >=27/30 passing golden questions, got {summary['passed']}/30"


def test_openapi_spec_valid_and_diagnostics_honest_on_unconfigured_providers(tmp_path):
    old_data = settings.DATA_DIR
    old_db = settings.DATABASE_PATH
    settings.DATA_DIR = tmp_path / "rc_storage"
    settings.DATABASE_PATH = settings.DATA_DIR / "rc.db"
    settings.init_storage()
    init_db()
    try:
        spec = app.openapi()
        assert "/api/workspaces/{workspace_id}/ask" in spec["paths"]
        assert "/api/health/features" in spec["paths"]
        assert "/api/health/ready" in spec["paths"]

        client = TestClient(app)
        diag = client.get("/api/health/features").json()
        assert diag["overall_status"] == "healthy"
        if not settings.GEMINI_API_KEY:
            assert "unavailable" in diag["providers"]["ocr_vision"]["status"].lower()
            assert "unavailable" in diag["providers"]["speech_to_text"]["status"].lower()
    finally:
        settings.DATA_DIR = old_data
        settings.DATABASE_PATH = old_db
