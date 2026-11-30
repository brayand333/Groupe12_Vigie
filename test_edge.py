from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    nav = p.chromium.launch(channel="msedge", headless=True)
    page = nav.new_page()
    page.goto("data:text/html,<title>OK Playwright</title>")
    print(page.title(), "|", nav.version)
    nav.close()