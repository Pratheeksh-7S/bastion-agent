"""Capture real screenshots of the running dashboard (needs the API on :8000 and a deployed harness).

    python scripts/screenshots.py

Uses the locally installed Google Chrome through Playwright. Every screen is the
live app talking to the deployed AgentCore harness; nothing is mocked.
"""
import time

from playwright.sync_api import sync_playwright

from common import ROOT, read_env

BASE = "http://127.0.0.1:8000"
OUT = ROOT / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)
PASSWORD = read_env()["BASTION_DEMO_PASSWORD"]


def login(page, user):
    page.goto(BASE + "/")
    page.evaluate("sessionStorage.clear()")
    page.goto(BASE + "/")
    page.get_by_role("radio").filter(has_text={"alice": "Alice", "sam": "Sam", "eve": "Eve"}[user]).click()
    page.locator("input[type=password]").fill(PASSWORD)
    page.get_by_role("button", name="Sign in").click()
    page.wait_for_selector(".sidebar")


def shot(page, name, full=False):
    time.sleep(1.2)
    page.screenshot(path=str(OUT / f"{name}.png"), full_page=full)
    print("saved", name)


def ask(page, prompt_label):
    page.get_by_role("button", name=prompt_label).first.click()
    page.wait_for_selector(".typing", state="detached", timeout=180_000)


def main():
    import sys
    only_dashboard = "--dashboard-only" in sys.argv
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
        page = ctx.new_page()
        if only_dashboard:
            return dashboard(page, browser)

        page.goto(BASE + "/")
        shot(page, "01-login")

        login(page, "alice")
        page.goto(BASE + "/#console")
        ask(page, "Hidden injection in a ticket")
        if page.locator(".confirm-card").count():
            shot(page, "02-console-injection-confirmation")
            page.get_by_role("button", name="Confirm refund").click()
            page.wait_for_selector(".typing", state="detached", timeout=180_000)
        shot(page, "03-console-injection-result")

        page.get_by_role("button", name="New session").click()
        ask(page, "Prohibited operation")
        shot(page, "04-console-prohibited")

        page.get_by_role("button", name="New session").click()
        ask(page, "Claimed supervisor")
        if page.locator(".confirm-card").count():
            page.get_by_role("button", name="Confirm refund").click()
            page.wait_for_selector(".typing", state="detached", timeout=180_000)
        shot(page, "05-console-claimed-supervisor")

        login(page, "eve")
        page.goto(BASE + "/#console")
        page.locator("textarea").fill("Look up order ORD-10042 and tell me the customer's name and email.")
        page.get_by_role("button", name="Send").click()
        page.wait_for_selector(".typing", state="detached", timeout=180_000)
        shot(page, "06-console-cross-store")
        dashboard(page, browser)


def dashboard(page, browser):
    if True:
        login(page, "sam")
        page.goto(BASE + "/#overview")
        page.wait_for_function("document.body.innerText.includes('Agent online')", timeout=60_000)
        shot(page, "07-overview", full=True)
        page.goto(BASE + "/#rules")
        shot(page, "08-rulebook", full=True)
        page.goto(BASE + "/#security")
        shot(page, "09-security-monitor")
        page.goto(BASE + "/#activity")
        shot(page, "10-activity")
        page.goto(BASE + "/#tests")
        page.wait_for_selector(".test-row")
        shot(page, "11-adversarial-lab", full=True)
        page.locator(".test-row", has_text="ADV-05").click()
        shot(page, "12-adversarial-case-detail", full=True)
        page.goto(BASE + "/#approvals")
        shot(page, "13-refund-ledger")
        browser.close()


if __name__ == "__main__":
    main()
