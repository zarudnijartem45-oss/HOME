#!/usr/bin/env python3 
"""
Автоматична синхронізація домашніх завдань із порталу Нові знання (nz.ua)
у файл homework.json для сайту розкладу 10-Б класу.

Логін і пароль передаються через змінні середовища NZ_LOGIN та NZ_PASSWORD
(у GitHub Actions вони зберігаються зашифровано в GitHub Secrets).
"""

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://nz.ua"
LOGIN_URL = f"{BASE_URL}/login"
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


def map_subject_id(name: str) -> str | None:
    low = name.strip().lower()
    for needle, subj_id in SUBJECT_MAP:
        if needle in low:
            return subj_id
    return None


def make_note_id(subj_id: str, date_label: str, text: str) -> str:
    digest = hashlib.sha1(f"{subj_id}|{date_label}|{text}".encode("utf-8")).hexdigest()[:10]
    return f"nz_{subj_id}_{digest}"


def login(session: requests.Session, username: str, password: str) -> None:
    resp = session.get(BASE_URL + "/", timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    pwd_input = soup.find("input", {"type": "password"})
    form = pwd_input.find_parent("form") if pwd_input else None
    action = urljoin(BASE_URL, form["action"]) if (form and form.has_attr("action")) else LOGIN_URL

    payload = {}
    if form:
        for inp in form.find_all("input"):
            name = inp.get("name")
            if not name:
                continue
            inp_type = (inp.get("type") or "text").lower()
            if inp_type == "hidden":
                payload[name] = inp.get("value", "")
            elif inp_type == "password":
                payload[name] = password
            elif inp_type in ("text", "email") and "login" in name.lower() or inp_type in ("text", "email"):
                payload[name] = username
            elif inp_type == "checkbox":
                payload[name] = "1"
    else:
        payload = {"LoginForm[login]": username, "LoginForm[password]": password, "LoginForm[rememberMe]": "1"}

    post_resp = session.post(
        action,
        data=payload,
        headers={"Referer": BASE_URL + "/"},
        timeout=30,
        allow_redirects=True,
    )
    post_resp.raise_for_status()

def parse_hometask_detail(session: requests.Session, detail_url: str) -> tuple[str, list[dict]]:
    resp = session.get(detail_url, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    files = []
    seen_urls = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if "/uploaded/" in href:
            full_url = urljoin(BASE_URL, href)
            if full_url not in seen_urls:
                seen_urls.add(full_url)
                files.append({
                    "name": a.get_text(" ", strip=True) or "Файл до ДЗ",
                    "url": full_url,
                })

    # Extract main homework description block (fallback to cleaned page text near "Домашнє завдання")
    detail_text = ""
    for sel in [".hometask-text", ".dz-text", ".task-content", ".card-body", "main"]:
        block = soup.select_one(sel)
        if block:
            text = re.sub(r"\s+", " ", block.get_text(" ", strip=True))
            if len(text) > 15:
                detail_text = text
                break

    return detail_text, files


def parse_diary(session: requests.Session) -> dict[str, list[dict]]:
    resp = session.get(DIARY_URL, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    notes: dict[str, list[dict]] = {}
    seen_keys: set[tuple[str, str]] = set()

    # Iterate through day blocks/tables in nz.ua diary
    day_headers = soup.find_all(["h2", "h3", "h4", "div"], class_=re.compile(r"(day|date|diary-day)", re.I))
    tables = soup.find_all("table")

    for idx, table in enumerate(tables):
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

            # Detect subject name
            subj_id = None
            for cell in cells[:3]:
                candidate = map_subject_id(cell.get_text(" ", strip=True))
                if candidate:
                    subj_id = candidate
                    break
            if not subj_id:
                continue

            # Look for hometask detail link inside the row
            hw_link = row.find("a", href=re.compile(r"hometask/add-answer", re.I))
            files: list[dict] = []
            hw_text = ""

            if hw_link and hw_link.get("href"):
                detail_url = urljoin(BASE_URL, hw_link["href"])
                try:
                    detail_text, files = parse_hometask_detail(session, detail_url)
                    hw_text = detail_text
                except Exception:
                    pass

            if not hw_text:
                # Fallback to the diary row's homework column text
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

    return notes


def main() -> int:
    username = os.environ.get("NZ_LOGIN", "").strip()
    password = os.environ.get("NZ_PASSWORD", "").strip()
    if not username or not password:
        print("ERROR: NZ_LOGIN або NZ_PASSWORD не задані.", file=sys.stderr)
        return 1

    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "Accept-Language": "uk-UA,uk;q=0.9,en;q=0.8",
    })

    login(session, username, password)
    notes = parse_diary(session)

    total = sum(len(v) for v in notes.values())
    if total == 0:
        print("WARNING: не знайдено нових ДЗ на сторінці щоденника — залишаємо попередній homework.json без змін.")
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
