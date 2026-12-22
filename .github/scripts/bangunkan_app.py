"""Open a Streamlit Community Cloud app as a real browser visitor."""

import os
import sys
import time

URL = os.environ.get("STREAMLIT_URL", "").strip()
MAX_WAIT_SECONDS = 180


def app_is_visible(page) -> bool:
    """Return whether Streamlit's app container is present in any frame."""
    return any(
        not frame.is_detached()
        and frame.locator(
            '[data-testid="stAppViewContainer"]'
        ).count() > 0
        for frame in page.frames
    )


def main() -> int:
    if not URL:
        print(
            "STREAMLIT_URL is not configured; "
            "skipping dashboard visit."
        )
        return 0

    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        print(f"Opening {URL}")
        page.goto(
            URL,
            wait_until="domcontentloaded",
            timeout=60_000,
        )

        wake_button = page.get_by_role(
            "button",
            name="Yes, get this app back up!",
        )

        try:
            wake_button.wait_for(
                state="visible",
                timeout=15_000,
            )
            print("Dashboard is sleeping; waking it.")
            wake_button.click()
        except PlaywrightTimeout:
            print("Dashboard is not showing its sleep screen.")

        started = time.time()
        while time.time() - started < MAX_WAIT_SECONDS:
            if page.get_by_text(
                "do not have access to this app or it does not exist"
            ).count() > 0:
                print(
                    "The app URL is invalid, private, or unavailable. "
                    "Check STREAMLIT_URL and app visibility."
                )
                browser.close()
                return 1

            if app_is_visible(page):
                print(
                    "Dashboard is visible after "
                    f"{time.time() - started:.0f} seconds."
                )
                page.wait_for_timeout(10_000)
                browser.close()
                return 0

            page.wait_for_timeout(5_000)

        page.screenshot(
            path="gagal_bangun.png",
            full_page=True,
        )
        print(
            f"Dashboard did not appear within "
            f"{MAX_WAIT_SECONDS} seconds."
        )
        browser.close()
        return 1


if __name__ == "__main__":
    sys.exit(main())
