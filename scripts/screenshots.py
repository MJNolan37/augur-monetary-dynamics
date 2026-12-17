"""Capture README screenshots from a running app (demo mode recommended).

augur app --demo --port 8050 &
pip install playwright && playwright install chromium
python scripts/screenshots.py --port 8050
"""

import argparse
import asyncio
from pathlib import Path

from playwright.async_api import async_playwright

SHOTS = [
    ("I · Observatory", "Instrument Panel", "observatory_panel"),
    ("I · Observatory", "Money & Velocity", "observatory_money"),
    ("II · Exploration", "Link Screen", "exploration_link_screen"),
    ("II · Exploration", "Lead–Lag Lab", "exploration_leadlag"),
    ("III · Arena", "Inflation Arena", "arena_inflation"),
    ("III · Arena", "Recession Calibration", "arena_recession"),
    ("IV · Response Lab", "Local Projections", "response_lab"),
    ("Guide", "Data Ledger", "guide_ledger"),
]


async def main(port: int, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={"width": 1440, "height": 1000})
        await page.goto(f"http://127.0.0.1:{port}/", timeout=120_000)
        await page.wait_for_timeout(5000)
        for top, sub, name in SHOTS:
            await page.get_by_text(top, exact=True).first.click()
            await page.wait_for_timeout(1200)
            await page.get_by_text(sub, exact=True).first.click()
            await page.wait_for_timeout(5000)
            await page.screenshot(path=str(out / f"{name}.png"), full_page=True)
            print("saved", name)
        await browser.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8050)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "docs" / "img"))
    a = ap.parse_args()
    asyncio.run(main(a.port, Path(a.out)))
