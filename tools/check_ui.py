"""Exercise the offline report in an isolated browser, with requests blocked."""

from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
MEDIA = ROOT / "media"


def check():
    MEDIA.mkdir(exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 980}, offline=True)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("request", lambda req: errors.append(req.url) if not req.url.startswith("file:") else None)
        page.goto((ROOT / "index.html").as_uri())
        page.wait_for_selector("#miners .active", timeout=3000)
        page.wait_for_timeout(400)
        page.screenshot(path=str(MEDIA / "review.png"), full_page=True)
        assert "43" in page.locator("#finding").inner_text()
        assert page.locator("#tv").inner_text() == "18.0%"
        assert len(page.locator("#strip .late").all()) == 15
        page.get_by_label("Inspect UID 43").click()
        assert "UID 43" in page.locator("#traceTitle").inner_text()
        page.get_by_text("First pass 834 ms").click()
        assert "PASS" in page.locator("#decision").inner_text().upper()
        assert page.locator("#tv").inner_text() == "3.7%"
        page.get_by_text("Guided demo").click()
        for i in range(4):
            assert str(i + 1) in page.locator("#step").inner_text()
            page.locator("#next").click()
        assert not page.locator("#guide").is_visible()
        page.locator("#cutoff").press("Home")
        assert page.locator("#finding").inner_text() == "No positive reward"
        page.locator("#cutoff").press("End")
        assert page.locator("#tv").inner_text() == "0.0%"
        with page.expect_download() as result:
            page.locator("#export").click()
        assert result.value.suggested_filename.endswith(".json")
        page.get_by_text("Candidate 550 ms").click()
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=str(MEDIA / "mobile.png"), full_page=True)
        page.goto((ROOT / "examples" / "measured.html").as_uri())
        page.wait_for_selector("#miners .active", timeout=3000)
        assert "LOCAL HTTP" in page.locator("#metadata").inner_text().upper()
        assert not errors, errors
        browser.close()
    print("Offline UI passed on desktop and mobile widths")


if __name__ == "__main__":
    check()
