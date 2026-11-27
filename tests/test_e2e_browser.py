import os
import sys
import time
import socket
import subprocess
import urllib.request
from pathlib import Path
import pytest
from playwright.sync_api import sync_playwright

def _get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]

def test_browser_e2e_upload_ask_and_inspect_evidence(tmp_path):
    port = _get_free_port()
    env = os.environ.copy()
    env["DATA_DIR"] = str(tmp_path / "storage")
    env["DATABASE_PATH"] = str(tmp_path / "storage" / "e2e.db")

    proc = subprocess.Popen(
        [sys.executable, "run.py", "--serve", "--host", "127.0.0.1", "--port", str(port)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    base_url = f"http://127.0.0.1:{port}"
    try:
        # Wait for backend health
        for _ in range(30):
            try:
                with urllib.request.urlopen(f"{base_url}/api/health", timeout=1) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.3)
        else:
            raise RuntimeError("Live E2E server failed to start in time")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(base_url, wait_until="networkidle")

            # 1. Create workspace via UI
            page.get_by_role("button", name="New Workspace").click()
            page.get_by_placeholder("e.g. Capstone Project Team").fill("E2E Test Workspace")
            page.get_by_role("button", name="Create Workspace").click()
            page.get_by_text("E2E Test Workspace").first.wait_for(timeout=5000)

            # 2. Switch to Source Ingestion and upload data/team_chat.txt
            page.get_by_role("button", name="Source Ingestion & Messages").click()
            file_input = page.locator("input[type='file']")
            file_input.set_input_files(str(Path("data/team_chat.txt").resolve()))

            # Wait for import report modal and close it
            page.get_by_text("Source Ingested Successfully").wait_for(timeout=10000)
            page.get_by_text("102").first.wait_for(timeout=5000)
            page.get_by_role("button", name="Continue to Workspace").click()

            # 3. Switch to AI Assistant and ask a question
            page.get_by_role("button", name="AI Assistant").click()
            page.get_by_test_id("assistant-input").fill("What is the latest payment decision?")
            page.get_by_test_id("assistant-submit").click()

            # 4. Assert grounded answer and citations appear
            answer_card = page.get_by_test_id("assistant-answer").first
            answer_card.wait_for(timeout=10000)
            assert "SUPPORTED" in answer_card.inner_text().upper()
            assert "Razorpay test mode" in answer_card.inner_text()

            citations = page.get_by_test_id("citation-card")
            assert citations.count() >= 1

            # 5. Click first citation card and verify EvidenceModal opens
            citations.first.click()
            modal = page.get_by_test_id("evidence-modal")
            modal.wait_for(timeout=5000)
            modal.get_by_text("L71").wait_for(timeout=8000)
            modal_text = modal.inner_text()
            assert "VERIFIED SOURCE EVIDENCE" in modal_text.upper()
            assert "team_chat.txt" in modal_text
            assert "SURROUNDING CONVERSATION CONTEXT" in modal_text.upper()
            assert "L71" in modal_text
            page.get_by_role("button", name="Close evidence viewer").click()

            # 6. Verify Phase 7 tabs render real API-backed data without errors
            page.get_by_role("button", name="Project Overview", exact=True).click()
            ov_panel = page.get_by_test_id("overview-panel")
            ov_panel.wait_for(timeout=8000)
            ov_panel.get_by_text("Razorpay").first.wait_for(timeout=8000)

            # Verify Phase 12 Overview Risk Panel & "Why am I seeing this?" modal
            risk_panel = ov_panel.get_by_test_id("overview-risk-panel")
            risk_panel.wait_for(timeout=8000)
            risk_panel.get_by_role("button", name="Why am I seeing this?").first.click()
            sig_modal = page.get_by_test_id("signal-detail-modal")
            sig_modal.wait_for(timeout=8000)
            assert "Scope Reviewed:" in sig_modal.inner_text()
            sig_modal.get_by_role("button", name="Close signal detail").click()

            page.get_by_role("button", name="Tasks", exact=True).click()
            tasks_panel = page.get_by_test_id("tasks-panel")
            tasks_panel.wait_for(timeout=8000)
            tasks_panel.get_by_text("History & Edit").first.wait_for(timeout=8000)
            assert "Unassigned" in tasks_panel.inner_text()

            page.get_by_role("button", name="Decisions", exact=True).click()
            decisions_panel = page.get_by_test_id("decisions-panel")
            decisions_panel.wait_for(timeout=8000)
            decisions_panel.get_by_text("Razorpay").first.wait_for(timeout=8000)

            page.get_by_role("button", name="Timeline", exact=True).click()
            timeline_panel = page.get_by_test_id("timeline-panel")
            timeline_panel.wait_for(timeout=8000)
            timeline_panel.get_by_text("Showing 1 - 50 of").wait_for(timeout=8000)
            assert "101 events" in timeline_panel.inner_text()
            assert "Reactions are not present in this export" in timeline_panel.inner_text()

            timeline_panel.get_by_role("button", name="Time Travel (State As Of)").click()
            timeline_panel.get_by_test_id("time-travel-panel").get_by_text("no Razorpay, UPI QR manual").wait_for(timeout=8000)

            timeline_panel.get_by_role("button", name="Before / After Compare").click()
            timeline_panel.get_by_test_id("date-compare-panel").get_by_text("Task Shifts").wait_for(timeout=8000)

            timeline_panel.get_by_role("button", name="Discussion Threads").click()
            timeline_panel.get_by_test_id("thread-explorer").get_by_text("Inferred Topic Cluster").first.wait_for(timeout=8000)

            # 7. Verify Documents & Versions tab (upload, search, preview, versions, compare)
            page.get_by_role("button", name="Documents & Versions", exact=True).click()
            docs_panel = page.get_by_test_id("documents-panel")
            docs_panel.wait_for(timeout=8000)

            doc_v1 = tmp_path / "spec_ui.md"
            doc_v1.write_text("Date: 2026-11-01\n# Budget\n\nCeiling is $500.\n", encoding="utf-8")
            docs_panel.locator("input[type='file']").set_input_files(str(doc_v1))
            page.get_by_text("Source Ingested Successfully").wait_for(timeout=8000)
            page.get_by_role("button", name="Continue to Workspace").click()

            doc_v2 = tmp_path / "spec_ui.md"
            doc_v2.write_text("Date: 2026-11-15\n# Budget\n\nCeiling is $900 approved.\n", encoding="utf-8")
            docs_panel.locator("input[type='file']").set_input_files(str(doc_v2))
            page.get_by_text("Source Ingested Successfully").wait_for(timeout=8000)
            page.get_by_role("button", name="Continue to Workspace").click()

            docs_panel.get_by_placeholder("Search across PDF, DOCX, PPTX, XLSX, CSV, Markdown, JSON...").fill("900")
            docs_panel.get_by_role("button", name="Search Docs").click()
            docs_panel.get_by_test_id("doc-search-results").get_by_text("spec_ui.md").first.wait_for(timeout=5000)

            docs_panel.get_by_label("Compare base source").select_option(label="spec_ui.md (v2)")
            docs_panel.get_by_label("Compare target source").select_option(value="")
            docs_panel.get_by_role("button", name="Compare").click()
            docs_panel.get_by_test_id("compare-results").get_by_text("Inferred Semantic Change").first.wait_for(timeout=5000)

            # 8. Verify Architecture & Graph Explorer tab
            page.get_by_role("button", name="Architecture & Graph", exact=True).click()
            arch_panel = page.get_by_test_id("architecture-panel")
            arch_panel.wait_for(timeout=8000)
            arch_panel.get_by_text("Razorpay").first.wait_for(timeout=8000)
            arch_panel.get_by_test_id("graph-traversal-view").get_by_text("Connected Relationships").wait_for(timeout=8000)

            # 9. Verify Phase 11 Dependencies, Milestones, and Team Workload tabs
            page.get_by_role("button", name="Dependencies", exact=True).click()
            dep_panel = page.get_by_test_id("dependencies-panel")
            dep_panel.wait_for(timeout=8000)
            assert "Task Dependency Mapping" in dep_panel.inner_text()

            page.get_by_role("button", name="Milestones", exact=True).click()
            ms_panel = page.get_by_test_id("milestones-panel")
            ms_panel.wait_for(timeout=8000)
            ms_panel.get_by_text("Demo Day").first.wait_for(timeout=8000)

            page.get_by_role("button", name="Team Workload", exact=True).click()
            wl_panel = page.get_by_test_id("workload-panel")
            wl_panel.wait_for(timeout=8000)
            wl_panel.get_by_text("effort unknown").first.wait_for(timeout=8000)
            assert "No productivity" in wl_panel.inner_text() or "productivity" in wl_panel.inner_text().lower()

            # 10. Verify Phase 13 Workflows & Drafts (Smart Reply, Meeting Agenda, Onboarding)
            page.get_by_role("button", name="Workflows & Drafts", exact=True).click()
            wf_panel = page.get_by_test_id("workflows-panel")
            wf_panel.wait_for(timeout=8000)
            wf_panel.get_by_placeholder("Paste a message/topic (e.g. 'payments webhook status' or 'deployment blocker')...").fill("Razorpay payment status")
            wf_panel.get_by_role("button", name="Generate Grounded Reply Draft").click()
            wf_panel.get_by_text("sent=false").first.wait_for(timeout=8000)

            wf_panel.get_by_role("button", name="Meeting Prep Agenda").click()
            wf_panel.get_by_role("button", name="Generate Agenda").click()
            wf_panel.get_by_test_id("meeting-agenda-panel").get_by_text("Meeting Agenda").first.wait_for(timeout=8000)

            wf_panel.get_by_role("button", name="New Member Onboarding").click()
            wf_panel.get_by_role("button", name="Generate Onboarding Brief").click()
            wf_panel.get_by_test_id("onboarding-panel").get_by_text("New Member Onboarding Brief").first.wait_for(timeout=8000)

            # 11. Verify Phase 14 Briefings & Reports tab and downloadable PDF export
            page.get_by_role("button", name="Briefings & Reports", exact=True).click()
            rep_panel = page.get_by_test_id("reports-panel")
            rep_panel.wait_for(timeout=8000)
            rep_panel.get_by_role("button", name="Generate Report").click()
            rep_panel.get_by_role("heading", name="Project Handover Briefing").wait_for(timeout=8000)
            with page.expect_download(timeout=8000) as download_info:
                rep_panel.get_by_role("link", name="PDF").first.click()
            download = download_info.value
            assert download.suggested_filename.endswith(".pdf")

            # 12. Verify Phase 15 Quick Actions and out-of-scope NOT FOUND abstention
            page.get_by_role("button", name="AI Assistant", exact=True).click()
            page.get_by_test_id("quick-actions-bar").get_by_role("button", name="Find Risks").click()
            page.locator("text=/active project risk|No active risk signals/i").first.wait_for(timeout=8000)

            page.get_by_test_id("assistant-input").fill("What is the CEO phone number?")
            page.get_by_test_id("assistant-submit").click()
            page.get_by_text("NOT FOUND").first.wait_for(timeout=8000)

            # 13. Verify invalid upload format rejection in Source Ingestion & Messages
            import tempfile
            page.get_by_role("button", name="Source Ingestion & Messages", exact=True).click()
            with tempfile.TemporaryDirectory() as td:
                bad_file = Path(td) / "malware.exe"
                bad_file.write_bytes(b"MZ_TEST")
                page.locator("input[type='file']").first.set_input_files(str(bad_file))
                page.get_by_text("Unsupported", exact=False).first.wait_for(timeout=8000)

            # 14. Verify Phase 15 Developer/Admin Diagnostics panel
            page.get_by_role("button", name="Diagnostics", exact=True).click()
            diag_panel = page.get_by_test_id("feature-status-panel")
            diag_panel.wait_for(timeout=8000)
            diag_panel.get_by_text("Developer & Admin Feature Registry & Diagnostics").wait_for(timeout=8000)

            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
