#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓取人教版/统编版语文、历史、道德与法治、思想政治的册次目录。

来源：电子课本网 http://www.dzkbw.com/books/rjb/
输出：config/textbook_volumes.json + data/textbook_volumes.csv
"""
from __future__ import annotations

import csv
import html
import json
import re
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "textbook"
CATALOG = RAW / "rjb.html"
OUT_JSON = ROOT / "config" / "textbook_volumes.json"
OUT_CSV = ROOT / "data" / "textbook_volumes.csv"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"

GRADE_MAP = {
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6,
    "七": 7, "八": 8, "九": 9,
    "高一": 10, "高二": 11, "高三": 12,
}


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                return resp.read()
        except Exception as exc:
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"fetch failed {url}: {last}")


def parse_catalog() -> list[dict]:
    if not CATALOG.exists():
        return []
    raw = CATALOG.read_bytes().decode("gb18030", "ignore")
    items = []
    for m in re.finditer(r'<A[^>]+href="([^"]+)"[^>]+title="([^"]+)"[^>]*>(.*?)</A>', raw, re.S | re.I):
        href, title = m.group(1), html.unescape(m.group(2))
        if not href.startswith("/books/rjb/"):
            continue
        if not any(x in href for x in ("/yuwen/", "/lishi/", "/zhengzhi/")):
            continue
        if not any(x in title for x in ("年级", "必修", "选择性", "全一册")):
            continue
        if "历史与社会" in title:
            continue
        if "五四制" in title or "/ws" in href:
            continue
        subject = None
        for s in ("道德与法治", "思想政治", "语文", "历史"):
            if s in title:
                subject = s
                break
        if not subject:
            continue
        grade = None
        for g, n in GRADE_MAP.items():
            if f"{g}年级" in title or title.startswith(f"人教版部编版{g}") or f"{g}语文" in title:
                grade = n
                break
        if grade is None:
            continue
        semester = "全一册" if "全一册" in title else ("上册" if "上册" in title else ("下册" if "下册" in title else "其他"))
        m = re.search(r"(选择性必修|必修)\s*(\d+)", title)
        if m:
            semester = f"{m.group(1)}{m.group(2)}"
        elif "选择性必修" in title:
            semester = "选择性必修" + ("上" if "上册" in title or "(上)" in title else "中" if "中册" in title else "下" if "下册" in title or "(下)" in title else "")
        elif "必修" in title:
            semester = "必修" + ("上" if "上册" in title or "(上)" in title else "下" if "下册" in title or "(下)" in title else "")
        year = 0
        m = re.search(r"\((20\d\d)", title)
        if m:
            year = int(m.group(1))
        items.append({
            "title": title.split("|")[0].strip(),
            "grade": grade,
            "subject": subject,
            "semester": semester,
            "year": year,
            "url": "http://www.dzkbw.com" + href,
            "path": href,
        })
    return items


def choose(items: list[dict]) -> list[dict]:
    best: dict[tuple, dict] = {}
    for x in items:
        key = (x["subject"], x["grade"], x["semester"])
        if key not in best or x["year"] > best[key]["year"]:
            best[key] = x
    return sorted(best.values(), key=lambda x: (x["subject"], x["grade"], x["semester"]))


def parse_toc(page: bytes) -> tuple[list[str], list[str]]:
    raw = page.decode("gb18030", "ignore")
    units, lessons = [], []
    for m in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', raw, re.S | re.I):
        text = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        if not (3 <= len(text) <= 90):
            continue
        if re.match(r"^第[一二三四五六七八九十百0-9]+单元", text) or text in {"单元", "第一单元"}:
            units.append(text)
        elif re.match(r"^第[一二三四五六七八九十百0-9]+课", text):
            lessons.append(text)
    return units, lessons


def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    if not CATALOG.exists():
        CATALOG.write_bytes(fetch("http://www.dzkbw.com/books/rjb/"))
    volumes = choose(parse_catalog())
    books_dir = RAW / "books"
    books_dir.mkdir(parents=True, exist_ok=True)
    for i, vol in enumerate(volumes, 1):
        slug = re.sub(r"[^0-9a-zA-Z]+", "_", vol["path"].strip("/"))[-90:]
        page_path = books_dir / f"{slug}.html"
        if not page_path.exists():
            page_path.write_bytes(fetch(vol["url"]))
        units, lessons = parse_toc(page_path.read_bytes())
        vol["units"] = units
        vol["lessons"] = lessons
        print(f"[{i}/{len(volumes)}] {vol['title']} units={len(units)} lessons={len(lessons)}", flush=True)
        time.sleep(0.8)
    OUT_JSON.write_text(json.dumps(volumes, ensure_ascii=False, indent=2), encoding="utf-8")
    with OUT_CSV.open("w", encoding="utf-8-sig", newline="") as fh:
        fields = ["title", "subject", "grade", "semester", "year", "url", "units", "lessons"]
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for v in volumes:
            row = dict(v)
            row["units"] = "|".join(v.get("units", []))
            row["lessons"] = "|".join(v.get("lessons", []))
            w.writerow(row)
    print(f"volumes={len(volumes)} units={sum(len(v['units']) for v in volumes)} lessons={sum(len(v['lessons']) for v in volumes)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
