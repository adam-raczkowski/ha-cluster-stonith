#!/usr/bin/env python3
"""Zrzuty ekranu wszystkich stron dashboardu Zabbix (Playwright + Chromium bez ekranu).

Loguje się kontem tylko do odczytu „podglad” (cluster/zabbix/viewer.py) i zapisuje każdą
stronę dashboardu jako PNG. Do sprawdzania wyglądu po zmianach i do ilustracji w pracy.

    python3 -m venv venv && venv/bin/pip install playwright
    venv/bin/playwright install chromium-headless-shell
    venv/bin/python tools/zabbix_screenshots.py --password-file plik --out katalog \\
        [--dashboard "Klaster STONITH"] [--theme dark-theme] [--width 1920]
"""
import argparse
import pathlib
import re

from playwright.sync_api import sync_playwright


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower().translate(str.maketrans("ąćęłńóśźż", "acelnoszz"))).strip("-")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://192.168.0.30:8080")
    ap.add_argument("--user", default="podglad")
    ap.add_argument("--password-file", required=True)
    ap.add_argument("--dashboard", default="Klaster STONITH")
    ap.add_argument("--out", default="zrzuty")
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--wait", type=float, default=6, help="sekundy na doładowanie widżetów")
    ap.add_argument("--map", action="store_true", help="dodatkowo zrzut samej mapy sieci")
    args = ap.parse_args()
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    password = pathlib.Path(args.password_file).read_text().strip()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": args.width, "height": args.height})
        page.goto(f"{args.url}/index.php")
        page.fill("#name", args.user)
        page.fill("#password", password)
        page.click("#enter")
        page.wait_for_load_state("networkidle")
        page.goto(f"{args.url}/zabbix.php?action=dashboard.list")
        page.get_by_role("link", name=args.dashboard, exact=True).first.click()
        page.wait_for_load_state("networkidle")
        # rozwinięty panel wyboru czasu zasłania pół ekranu — zwinąć (klik w aktywną zakładkę)
        active = page.locator(".filter-space .ui-tabs-nav li.ui-tabs-active a")
        if active.count() and page.locator(".filter-space .ui-tabs-panel:visible").count():
            active.first.click()
            page.wait_for_timeout(500)
        tabs = page.locator(".dashboard-navigation-tabs li")
        names = [tabs.nth(i).inner_text().strip() for i in range(tabs.count())] or ["dashboard"]
        for n, name in enumerate(names, start=1):
            if tabs.count():
                tabs.nth(n - 1).click()
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(args.wait * 1000)
            path = out / f"{n:02d}-{slug(name)}.png"
            page.screenshot(path=str(path), full_page=True)
            print(path)
        if args.map:
            page.goto(f"{args.url}/zabbix.php?action=map.view")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(args.wait * 1000)
            page.screenshot(path=str(out / "mapa.png"), full_page=True)
            print(out / "mapa.png")
        browser.close()


if __name__ == "__main__":
    main()
