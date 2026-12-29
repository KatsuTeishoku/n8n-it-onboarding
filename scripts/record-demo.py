#!/usr/bin/env python3
"""Records live Playwright portfolio demo (MP4, GIF, and 3x 1280x720 screenshots) for Project 16."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
DEMO_DIR = ROOT / "demo"
SHOT_DIR = DEMO_DIR / "screenshots"
VID_TMP = DEMO_DIR / "_raw_video"


def load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.strip().startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip()
    return env


def main() -> None:
    env = load_env()
    hub_url = f"http://127.0.0.1:{env.get('HUB_HOST_PORT', '8106')}"
    graf_url = f"http://127.0.0.1:{env.get('GRAFANA_HOST_PORT', '3008')}"
    n8n_url = f"http://127.0.0.1:{env.get('N8N_HOST_PORT', '5686')}"

    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    if VID_TMP.exists():
        shutil.rmtree(VID_TMP)
    VID_TMP.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        import shutil as _sh
        _exe = os.getenv("PLAYWRIGHT_CHROME") or _sh.which("chromium") or _sh.which("chromium-browser") or _sh.which("google-chrome")
        browser = p.chromium.launch(headless=True, executable_path=_exe) if _exe else p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1280, "height": 720},
            record_video_dir=str(VID_TMP),
            record_video_size={"width": 1280, "height": 720},
        )
        page = context.new_page()

        # 1. Control UI
        page.goto(f"{hub_url}/", wait_until="networkidle", timeout=30000)
        page.wait_for_selector("#kpi-grid .kpi", timeout=10000)
        page.wait_for_timeout(1500)
        page.screenshot(path=str(SHOT_DIR / "control-ui.png"))
        page.mouse.wheel(0, 320)
        page.wait_for_timeout(1400)
        page.mouse.wheel(0, -320)
        page.wait_for_timeout(800)

        # 2. Grafana login + dashboard
        page.goto(f"{graf_url}/login", wait_until="networkidle", timeout=30000)
        page.wait_for_timeout(800)
        try:
            page.fill('input[name="user"]', env.get("GRAFANA_ADMIN_USER", "admin"))
            page.fill('input[name="password"]', env["GRAFANA_ADMIN_PASSWORD"])
            page.click('button[type="submit"]')
            page.wait_for_timeout(2000)
        except Exception:
            pass
        page.goto(f"{graf_url}/d/onboard-overview?kiosk", wait_until="networkidle", timeout=30000)
        page.wait_for_timeout(3200)
        page.screenshot(path=str(SHOT_DIR / "grafana-dashboard.png"))
        page.mouse.wheel(0, 360)
        page.wait_for_timeout(1500)

        # 3. n8n login + WF-01 canvas
        page.goto(f"{n8n_url}/signin", wait_until="networkidle", timeout=30000)
        page.wait_for_timeout(1500)
        try:
            if page.locator('input[name="firstName"]').count() > 0:
                page.fill('input[name="email"]', env["N8N_OWNER_EMAIL"])
                page.fill('input[name="firstName"]', "Jhaycee")
                page.fill('input[name="lastName"]', "Acain")
                page.fill('input[name="password"]', env["N8N_OWNER_PASSWORD"])
                page.locator('button[type="submit"], button:has-text("Next")').first.click()
                page.wait_for_timeout(2500)
            elif page.locator('input[type="password"]').count() > 0:
                page.locator('input[type="email"], input[name="emailOrLdapLoginId"], input[type="text"]').first.fill(env["N8N_OWNER_EMAIL"])
                page.locator('input[type="password"]').first.fill(env["N8N_OWNER_PASSWORD"])
                page.locator('button[type="submit"], button:has-text("Sign in")').first.click()
                page.wait_for_timeout(2500)
        except Exception:
            pass
        page.goto(f"{n8n_url}/workflow/onboard-wf-01", wait_until="networkidle", timeout=30000)
        page.wait_for_timeout(3000)
        # Dismiss any modal if shown
        try:
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
        except Exception:
            pass
        page.screenshot(path=str(SHOT_DIR / "n8n-workflow.png"))
        page.wait_for_timeout(1800)

        context.close()
        browser.close()

    webms = sorted(VID_TMP.glob("*.webm"))
    if not webms:
        raise RuntimeError("No Playwright video recorded")
    raw_webm = webms[0]
    mp4_path = DEMO_DIR / "demo.mp4"
    gif_path = DEMO_DIR / "demo.gif"

    subprocess.run(
        ["ffmpeg", "-y", "-i", str(raw_webm), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-crf", "24", str(mp4_path)],
        check=True, capture_output=True,
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(mp4_path),
            "-vf", "fps=8,scale=960:-1:flags=lanczos,split[s0][s1];[s0]palettegen=max_colors=128[p];[s1][p]paletteuse=dither=bayer",
            str(gif_path),
        ],
        check=True, capture_output=True,
    )
    shutil.rmtree(VID_TMP, ignore_errors=True)
    print("Recorded demo artifacts:")
    for pth in [mp4_path, gif_path, SHOT_DIR / "control-ui.png", SHOT_DIR / "grafana-dashboard.png", SHOT_DIR / "n8n-workflow.png"]:
        print(f"  {pth.relative_to(ROOT)}: {pth.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
