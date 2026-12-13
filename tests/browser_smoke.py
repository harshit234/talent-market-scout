"""Optional real browser check. Run against a fresh local server with demo data only."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

parser = argparse.ArgumentParser()
parser.add_argument("--chromium", help="Path to an existing Chrome/Chromium binary")
parser.add_argument("--screenshots", type=Path)
args = parser.parse_args()
base = "http://127.0.0.1:8000"
errors = []
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=args.chromium, headless=True)
    page = browser.new_page(viewport={"width": 1410, "height": 940})
    page.set_default_timeout(5500)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on(
        "request",
        lambda req: (
            errors.append("External request") if not req.url.startswith(base + "/") else None
        ),
    )
    page.goto(base, wait_until="networkidle")
    find = page.locator
    click = page.click
    expect(find(".hero h1")).to_have_text("Data Analyst")
    expect(find(".stat.blue strong")).to_have_text("$90,000")
    expect(find(".bar").first).to_contain_text("70%")

    def capture(name):
        if args.screenshots:
            args.screenshots.mkdir(exist_ok=True, parents=True)
            page.screenshot(path=args.screenshots / (name + ".jpg"), quality=90)

    capture("dashboard")
    for width in [320, 390, 768, 1024, 1410]:
        page.set_viewport_size({"width": width, "height": 940})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
        if width == 390:
            capture("mobile")
            click(".mobile-new")
            expect(find("#dialog")).to_be_visible()
            page.keyboard.press("Escape")
            click("header [data-action=menu]")
            click("nav [data-action=method]")
            expect(find(".page h1")).to_have_text("Methodology")
            click("header [data-action=menu]")
            click("nav [data-action=report]")
    click(".bar")
    expect(find("details")).to_have_count(7)
    click("summary")
    expect(find("details[open]")).to_contain_text("SQL")
    page.select_option("#filter", "pay")
    expect(find("details")).to_have_count(5)
    click(".tabs [data-tab=overview]")
    click("[data-action=outlook]")
    expect(find("dialog")).to_contain_text("Planning assumption")
    click("[data-action=active]")
    expect(find("details")).to_have_count(7)
    click(".new")
    page.select_option("#mode", "live")
    expect(find("#start .primary")).to_be_disabled()
    page.select_option("[name=seniority]", "Senior")
    page.select_option("[name=work_mode]", "Remote")
    page.select_option("[name=currency]", "USD")
    assert find("dialog").evaluate("el => el.scrollWidth <= el.clientWidth")
    page.select_option("#mode", "")
    click("[data-fill='Engineer, Texas']")
    click("#start [type=submit]")
    expect(find("#answers")).to_be_visible()
    page.reload()
    expect(find("#answers")).to_be_visible()
    page.fill("[name=role]", "Data Engineer")
    page.fill("[name=location]", "Austin, Texas")
    click("#answers button")
    expect(find("#plan")).to_be_visible()
    click(".leave")
    expect(find(".history .run-link")).to_have_count(1)
    click(".history .run-link")
    expect(find("#plan")).to_contain_text("No searches yet")
    page.fill("[name=target]", "7")
    page.fill("[name=days]", "7")
    expect(find("#queries")).to_contain_text("7 days")
    capture("review")
    click("#plan [type=submit]")
    expect(find(".hero h1")).to_have_text("Data Engineer")
    expect(find(".stat.iris strong")).to_have_text("7")
    click(".tabs [data-tab=notes]")
    expect(find(".prose")).to_contain_text("Edited and approved")
    expect(find(".prose")).to_contain_text("Which role")
    page.reload()
    expect(find(".hero h1")).to_have_text("Data Engineer")
    for fmt in ("json", "md"):
        click("[data-action=export]")
        with page.expect_download() as download:
            click(f"[download='brief.{fmt}']")
        file = download.value
        assert file.suggested_filename == f"brief.{fmt}"
        text = file.path().read_text(encoding="utf-8")
        if fmt == "json":
            brief = json.loads(text)
            assert len(brief["sources"]) == 7 and len(brief["run_notes"]["questions"]) == 2
        else:
            assert brief["summary"] in text
    click(".new")
    click("[data-fill='Data Analyst, Austin, Texas']")
    click("#start [type=submit]")
    click("#plan [data-action=cancel]")
    expect(find(".decision")).to_contain_text("Cancelled")
    expect(find(".decision")).to_contain_text("0 searches")
    click(".new")
    page.fill("[name=request]", "Data Analyst, Bangalore")
    page.uncheck("[name=review]")
    click("#start [type=submit]")
    expect(find(".decision")).to_contain_text("No matching postings")
    click("[data-action=review-again]")
    expect(find("#start [name=request]")).to_have_value("Data Analyst, Bangalore")
    expect(find("#start [name=review]")).to_be_checked()
    click("[data-fill='Data Analyst, Austin, Texas']")
    click("#start [type=submit]")
    page.fill("[name=target]", "12")
    click("#plan [type=submit]")
    expect(find(".notice")).to_contain_text("Partial brief")
    click(".notice")
    expect(find(".prose")).to_contain_text("Warnings")
    click("[data-action=review-again]")
    click("#start [type=submit]")
    expect(find("#plan")).to_contain_text("No searches yet")
    click("#plan [type=submit]")
    expect(find(".stat.iris strong")).to_have_text("10")
    click("nav [data-action=history]")
    expect(find(".history .run-link")).to_have_count(5)
    expect(find(".history")).to_contain_text("Partial brief")
    assert not errors, errors
    browser.close()
    print(
        "Passed: 5 viewport widths, source filters, demo limits, clarification, reload, "
        "plan edit, downloads, cancellation, empty results and reviewed recovery."
    )
