"""Optional browser check: run the server first, then python tests/browser_check.py."""
import asyncio
import os
import tempfile
from pathlib import Path
from playwright.async_api import async_playwright


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        screenshots = Path(os.environ.get("WORKFLOW_SCREENSHOT_DIR", tempfile.mkdtemp(prefix="weekwise-")))
        screenshots.mkdir(parents=True, exist_ok=True)
        page = await browser.new_page(viewport={"width": 1440, "height": 1080})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        await page.goto("http://127.0.0.1:8000")
        await page.get_by_role("button", name="Run workflow").click()
        await page.wait_for_function("document.querySelector('#badge').textContent.includes('ready for review')")
        assert await page.locator(".day.active").count() == 3
        assert await page.locator(".event.rejected").count() >= 1
        assert await page.locator("#minutes").inner_text() == "120"
        async with page.expect_download() as download_info:
            await page.get_by_role("button", name="Download calendar").click()
        download = await download_info.value
        calendar = Path(await download.path()).read_text()
        assert calendar.count("BEGIN:VEVENT") == 3
        assert "DTSTART;VALUE=DATE:20270104" in calendar
        await page.get_by_role("button", name="Run workflow").click()
        await page.wait_for_function("document.querySelector('#badge').textContent.includes('cached')")
        await page.screenshot(path=str(screenshots / "weekwise-desktop.png"), full_page=True)
        await page.select_option("#scenario", "repair_exhausted")
        await page.get_by_role("button", name="Run workflow").click()
        await page.wait_for_function("document.querySelector('#badge').textContent.includes('blocked')")
        assert await page.get_by_role("button", name="Download calendar").count() == 0
        assert await page.get_by_role("button", name="Download plan").count() == 0
        await page.locator("#professional").check()
        await page.get_by_role("button", name="Run workflow").click()
        await page.wait_for_function("document.querySelector('#calls').textContent === '0'")
        await page.locator("#professional").uncheck()
        await page.select_option("#scenario", "malformed")
        await page.get_by_role("button", name="Run workflow").click()
        await page.wait_for_function("document.querySelector('#badge').textContent.includes('ready for review')")
        assert await page.locator("#calls").inner_text() == "3"
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.screenshot(path=str(screenshots / "weekwise-mobile.png"), full_page=True)
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors
        print("PASS: repaired export, downloaded ICS, cached retry, blocked export, review flag, malformed handoff and mobile layout; no browser errors.")
        await browser.close()


asyncio.run(main())
