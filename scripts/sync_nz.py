#!/usr/bin/env python3
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

BASE_URL = "https://nz.ua"
DIARY_URL = f"{BASE_URL}/schedule/diary"
OUTPUT_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "homework.json")

SUBJECT_MAP = [
    ("біологі", "biology"),
    ("українська мова", "ukr_lang"),
    ("математик", "math"),
    ("алгебр", "math"),
    ("геометрі", "math"),
    ("інформатик", "informatics"),
    ("хімі", "chemistry"),
    ("українська літератур", "ukr_lit"),
    ("історія україн", "hist_ukr"),
    ("всесвітня історі", "hist_world"),
    ("географі", "geography"),
    ("фінансов", "finance"),
    ("фізик", "physics"),
    ("англійськ", "english"),
    ("іноземна мова", "english"),
    ("громадянськ", "civic"),
    ("зарубіжна літератур", "foreign_lit"),
    ("фізична культур", "pe"),
    ("захист україн", "defense"),
]


def map_subject_id(name: str):
    low = name.strip().lower()
    for needle, subj_id in SUBJECT_MAP:
        if needle in low:
            return subj_id
    return None


def make_note_id(subj_id: str, date_label: str, text: str) -> str:
    digest = hashlib.sha1(f"{subj_id}|{date_label}|{text}".encode("utf-8")).hexdigest()[:10]
    return f"nz_{subj_id}_{digest}"


def parse_detail_html(html: str):
    soup = BeautifulSoup(html, "html.parser")
    files, seen_urls = [], set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if "/uploaded/" in href:
            full_url = urljoin(BASE_URL, href)
            if full_url not in seen_urls:
                seen_urls.add(full_url)
                files.append({"name": a.get_text(" ", strip=True) or "Файл до ДЗ", "url": full_url})

    detail_text = ""
    for sel in [".hometask-text", ".dz-text", ".task-content", ".card-body", "main"]:
        block = soup.select_one(sel)
        if block:
            text = re.sub(r"\s+", " ", block.get_text(" ", strip=True))
            if len(text) > 15:
                detail_text = text
                break
    return detail_text, files


def main() -> int:
    username = os.environ.get("NZ_LOGIN", "").strip()
    password = os.environ.get("NZ_PASSWORD", "").strip()
    if not username or not password:
        print("ERROR: NZ_LOGIN або NZ_PASSWORD не задані.", file=sys.stderr)
        return 1

    notes = {}
    seen_keys = set()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(locale="uk-UA")
        page = context.new_page()

        page.goto(BASE_URL + "/", wait_until="domcontentloaded", timeout=45000)

        # Відкриваємо модальне вікно входу
        pwd_loc = page.locator('input[type="password"]:visible').first
        if pwd_loc.count() == 0:
            for sel in ['a:has-text("Увійти")', 'button:has-text("Увійти")', 'text=Увійти до кабінету']:
                btn = page.locator(sel).first
                if btn.count() > 0 and btn.is_visible():
                    btn.click()
                    page.wait_for_timeout(1000)
                    break

        pwd_loc = page.locator('input[type="password"]:visible').first
        if pwd_loc.count() == 0:
            print(f"DEBUG: форма входу не відкрилась. URL={page.url}, title={page.title()}", file=sys.stderr)
            browser.close()
            return 1

        login_form = pwd_loc.locator("xpath=ancestor::form").first
        login_input = login_form.locator('input:not([type="hidden"]):not([type="password"]):not([type="checkbox"]):not([type="submit"])').first
        login_input.fill(username)
        pwd_loc.fill(password)

        submit_btn = login_form.locator('button[type="submit"], input[type="submit"], button:has-text("Увійти")').first
        if submit_btn.count() > 0:
            submit_btn.click()
        else:
            pwd_loc.press("Enter")

        page.wait_for_load_state("networkidle", timeout=30000)

        page.wait_for_load_state("networkidle", timeout=30000)
        page.goto(DIARY_URL, wait_until="networkidle", timeout=45000)

        diary_html = page.content()
        if "Увійти до кабінету" in diary_html and "/schedule/diary" not in page.url:
            print(f"ERROR: не вдалося увійти в кабінет (поточний URL: {page.url})", file=sys.stderr)
            browser.close()
            return 1

        soup = BeautifulSoup(diary_html, "html.parser")
        for table in soup.find_all("table"):
            date_label = ""
            prev = table.find_previous(["h2", "h3", "h4", "th", "div"])
            if prev:
                raw_date = re.sub(r"\s+", " ", prev.get_text(" ", strip=True))
                if len(raw_date) <= 40:
                    date_label = raw_date

            for row in table.find_all("tr"):
                cells = row.find_all("td")
                if len(cells) < 2:
                    continue

                subj_id = None
                for cell in cells[:3]:
                    cand = map_subject_id(cell.get_text(" ", strip=True))
                    if cand:
                        subj_id = cand
                        break
                if not subj_id:
                    continue

                hw_link = row.find("a", href=re.compile(r"hometask/add-answer", re.I))
                files, hw_text = [], ""

                if hw_link and hw_link.get("href"):
                    detail_url = urljoin(BASE_URL, hw_link["href"])
                    try:
                        page.goto(detail_url, wait_until="domcontentloaded", timeout=30000)
                        hw_text, files = parse_detail_html(page.content())
                    except Exception:
                        pass

                if not hw_text:
                    row_texts = [re.sub(r"\s+", " ", c.get_text(" ", strip=True)) for c in cells]
                    longest = max(row_texts[1:], key=len, default="")
                    if len(longest) > 8 and map_subject_id(longest) is None:
                        hw_text = longest

                hw_text = re.sub(r"\s+", " ", hw_text).strip()
                if not hw_text and not files:
                    continue

                prefix = f"[{date_label}] " if date_label else ""
                full_text = f"{prefix}{hw_text}" if hw_text else f"{prefix}Див. прикріплений файл"
                dedup_key = (subj_id, full_text[:120])
                if dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)

                notes.setdefault(subj_id, []).append({
                    "id": make_note_id(subj_id, date_label, full_text),
                    "text": full_text,
                    "files": files,
                })

        browser.close()

    total = sum(len(v) for v in notes.values())
    if total == 0:
        print("WARNING: нових ДЗ не знайдено — залишаємо попередній homework.json.")
        return 0

    now = datetime.now(timezone.utc)
    payload = {
        "weekKey": now.strftime("%Y-W%W"),
        "updatedAt": now.isoformat(),
        "source": DIARY_URL,
        "notes": notes,
    }
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"OK: збережено {total} завдань по {len(notes)} предметах у homework.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
