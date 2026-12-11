"""Headless UI smoke test + screenshots for Battlegrounds Studio.

Requires the local API on http://127.0.0.1:8787 and Playwright with the
Microsoft Edge channel (preinstalled on Windows 11). Run from the repo root:

    .venv\\Scripts\\python scripts\\ui-smoke.py
"""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8787"
OUT = Path(__file__).resolve().parents[1] / "data" / "screenshots"


def api(path: str) -> object:
    with urllib.request.urlopen(f"{BASE}/api/v1{path}", timeout=10) as response:
        return json.loads(response.read())


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    page_errors: list[str] = []

    sessions = api("/sessions?limit=20")
    detail_session = next(
        (item for item in sessions if item.get("analysis_status") == "COMPLETED"),
        next(
            (item for item in sessions if item.get("recording_status") == "COMPLETED"),
            sessions[0] if sessions else None,
        ),
    )
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
        page = context.new_page()
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: page_errors.append(str(exc)))

        page.goto(f"{BASE}/#/", wait_until="networkidle")
        page.wait_for_selector("h1", timeout=15_000)
        page.wait_for_timeout(800)
        page.screenshot(path=OUT / "dashboard.png", full_page=True)
        print("dashboard h1:", page.locator("h1").first.inner_text())

        page.goto(f"{BASE}/#/sessions", wait_until="networkidle")
        page.wait_for_timeout(500)
        page.screenshot(path=OUT / "sessions.png", full_page=True)
        print("sessions h1:", page.locator("h1").first.inner_text())

        if detail_session:
            session_id = detail_session["id"]
            page.goto(f"{BASE}/#/sessions/{session_id}", wait_until="networkidle")
            page.wait_for_timeout(900)
            page.screenshot(path=OUT / "session-detail.png", full_page=True)
            print("detail h1:", page.locator("h1").first.inner_text())
            print("video elements:", page.locator("video").count())

            page.goto(f"{BASE}/#/sessions/{session_id}/analysis", wait_until="networkidle")
            page.wait_for_timeout(900)
            page.screenshot(path=OUT / "session-analysis.png", full_page=True)
            print("analysis h1:", page.locator("h1").first.inner_text())
            print("segment cards:", page.locator(".segment-card").count())

        page.goto(f"{BASE}/#/videos", wait_until="networkidle")
        page.wait_for_timeout(700)
        page.screenshot(path=OUT / "videos.png", full_page=True)
        print("videos h1:", page.locator("h1").first.inner_text())
        print("video cards:", page.locator("video").count())

        page.goto(f"{BASE}/#/recordings", wait_until="networkidle")
        page.wait_for_timeout(500)
        page.screenshot(path=OUT / "recordings.png", full_page=True)
        print("recordings h1:", page.locator("h1").first.inner_text())

        page.goto(f"{BASE}/#/profiles", wait_until="networkidle")
        page.wait_for_timeout(400)
        page.screenshot(path=OUT / "profiles.png", full_page=True)
        print("profiles h1:", page.locator("h1").first.inner_text())

        page.goto(f"{BASE}/#/settings", wait_until="networkidle")
        page.wait_for_timeout(900)
        page.screenshot(path=OUT / "settings.png", full_page=True)
        print("settings h1:", page.locator("h1").first.inner_text())

        page.goto(f"{BASE}/#/logs", wait_until="networkidle")
        page.wait_for_timeout(900)
        page.screenshot(path=OUT / "logs.png", full_page=False)
        print("logs h1:", page.locator("h1").first.inner_text())
        print("log rows:", page.locator(".table tbody tr").count())

        context.close()
        browser.close()

    print("console errors:", errors or "none")
    print("page errors:", page_errors or "none")
    return 1 if page_errors else 0


if __name__ == "__main__":
    sys.exit(main())
