"""Capture README screenshots and the demo GIF from a running instance.

Usage: uv run python scripts/capture_screenshots.py http://127.0.0.1:8790
Needs ffmpeg for the GIF.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
OUT = Path(__file__).resolve().parents[1] / "docs" / "media"
SIZE = {"width": 1440, "height": 900}


def login(page, who: str) -> None:
    page.goto(f"{BASE}/login")
    page.get_by_role("button", name=who).click()
    page.wait_for_selector("text=Touchless rate")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    frames = Path(tempfile.mkdtemp())
    n = 0

    def frame(page, hold: int = 1):
        nonlocal n
        for _ in range(hold):
            page.screenshot(path=frames / f"{n:03d}.png")
            n += 1

    with sync_playwright() as p:
        exe = os.environ.get("CHROMIUM_PATH")  # optional: reuse an already installed browser
        browser = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        page = browser.new_page(viewport=SIZE, device_scale_factor=2)

        page.goto(f"{BASE}/login")
        page.wait_for_selector("text=Demo accounts")
        page.screenshot(path=OUT / "login.png")

        login(page, "Priya Shah")
        page.screenshot(path=OUT / "dashboard.png")
        page.goto(f"{BASE}/approvals")
        page.wait_for_selector("text=Awaiting your final approval")
        page.screenshot(path=OUT / "approvals.png")
        page.goto(f"{BASE}/invoices/20")
        page.wait_for_selector("text=History")
        page.wait_for_load_state("networkidle")
        page.screenshot(path=OUT / "invoice-detail.png")
        page.goto(f"{BASE}/invoices")
        page.wait_for_selector("text=Every invoice received")
        page.screenshot(path=OUT / "invoices.png")
        page.goto(f"{BASE}/settings")
        page.wait_for_selector("text=Auto-approval limit")
        page.screenshot(path=OUT / "settings.png")
        page.goto(f"{BASE}/audit")
        page.wait_for_selector("text=Append-only")
        page.screenshot(path=OUT / "audit.png")
        page.context.clear_cookies()

        # GIF: a clerk works an exception end to end.
        small = browser.new_page(viewport={"width": 1280, "height": 800})
        small.goto(f"{BASE}/login")
        small.wait_for_selector("text=Demo accounts")
        frame(small, 3)
        for attempt in range(3):
            small.get_by_role("button", name="Alex Chen").click()
            try:
                small.wait_for_selector("text=Touchless rate", timeout=8000)
                break
            except Exception:
                small.screenshot(path=frames / f"debug-{attempt}.png")
                print("login retry", attempt, small.url, small.inner_text("body")[:200])
                small.goto(f"{BASE}/login")
                small.wait_for_selector("text=Demo accounts")
        frame(small, 4)
        small.goto(f"{BASE}/approvals")
        small.wait_for_selector("text=Needs review")
        frame(small, 4)
        small.get_by_text("Initech Software LLC").first.click()
        small.wait_for_url("**/invoices/*")
        small.wait_for_selector("text=Your decision")
        small.wait_for_load_state("networkidle")
        frame(small, 4)
        small.get_by_placeholder("Note for the audit log").fill("Vendor onboarding completed today (W-9 and ACH on file). OK to pay.")
        frame(small, 3)
        small.get_by_role("button", name="Approve").click()
        small.wait_for_selector("text=Approved by")
        small.mouse.wheel(0, 1400)
        small.wait_for_timeout(300)
        frame(small, 5)
        browser.close()

    palette = frames / "palette.png"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "1", "-i", frames / "%03d.png",
                    "-vf", "scale=960:-1:flags=lanczos,palettegen", palette], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "1", "-i", frames / "%03d.png", "-i", palette,
                    "-lavfi", "scale=960:-1:flags=lanczos[x];[x][1:v]paletteuse", OUT / "demo.gif"], check=True)
    print(f"Saved screenshots and demo.gif to {OUT}")


if __name__ == "__main__":
    main()
