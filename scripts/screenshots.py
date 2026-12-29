"""Drive the running app in Chrome and save a screenshot per page (development aid).

Needs `pip install playwright` and Google Chrome. Point the app at a throwaway DATABASE_URL.
Usage: python scripts/screenshots.py http://localhost:8599 [width]
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

base = sys.argv[1]
width = int(sys.argv[2]) if len(sys.argv) > 2 else 1440
out = Path(__file__).resolve().parents[1] / "screenshots"
out.mkdir(exist_ok=True)


def settle(page):
    page.wait_for_timeout(2500)


def shot(page, name):
    settle(page)
    problems = page.locator('[data-testid="stException"]').count()
    overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    # Streamlit scrolls an inner container, so grow the window to capture everything.
    height = page.evaluate(
        "document.querySelector('[data-testid=stMain]').scrollHeight")
    page.set_viewport_size({"width": width, "height": max(900, height)})
    settle(page)
    page.screenshot(path=out / f"{name}-{width}.png")
    page.set_viewport_size({"width": width, "height": 900})
    print(f"{name}: exceptions={problems} horizontal_overflow={overflow}px")


def go(page, title):
    link = page.locator('[data-testid="stSidebarNav"] a', has_text=title)
    # On phones the collapsed sidebar is off-screen but still counts as "visible".
    box = link.bounding_box()
    if box is None or box["x"] + box["width"] <= 0:
        page.locator('[data-testid="stExpandSidebarButton"]').click()
        settle(page)
    link.click()
    settle(page)
    if width < 768:  # the sidebar overlays the page on phones; close it if still open
        close = page.locator('[data-testid="stSidebarCollapseButton"] button')
        box = close.bounding_box() if close.count() else None
        if box and box["x"] >= 0:
            close.click()
            settle(page)


with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome")
    page = browser.new_page(viewport={"width": width, "height": 900})
    page.goto(base)
    shot(page, "1-dashboard-empty")
    go(page, "New RFQ")
    page.get_by_text("Offline demonstration (no AI)").click()
    settle(page)
    page.get_by_label("Customer name").fill("Acme Fabrication")
    page.get_by_label("Customer name").press("Enter")
    settle(page)
    page.locator('[data-testid="stSelectbox"]').first.click()
    page.get_by_role("option", name="Stainless bolts and SKF bearings").click()
    settle(page)
    page.get_by_role("button", name="Process RFQ").click()
    shot(page, "2-new-rfq")
    go(page, "Supplier comparison")
    page.get_by_label("Your name (recorded in the audit trail)").fill("Pat")
    page.get_by_label("Your name (recorded in the audit trail)").press("Enter")
    settle(page)
    page.get_by_role("button", name="Select top verified").click()
    shot(page, "3-comparison")
    go(page, "Quote review")
    shot(page, "4-review")
    page.get_by_label("Approver name").fill("Pat")
    page.get_by_label("Approver name").press("Enter")
    settle(page)
    page.get_by_role("button", name="Approve quote").click()
    shot(page, "5-approved")
    go(page, "Dashboard")
    shot(page, "6-dashboard")
    browser.close()
