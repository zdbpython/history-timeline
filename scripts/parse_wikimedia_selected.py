#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 Cloudflare Worker 抓到的 Wikimedia selected feed 解析成逐日条目。

输入：data/raw/wikimedia-selected/MM-DD.json
输出：config/wikimedia_selected_events.json / data/wikimedia_selected.csv
"""
from __future__ import annotations

import csv
import html
import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "wikimedia-selected"
TRACKED = ROOT / "data" / "wikimedia_selected"
OUT_JSON = ROOT / "config" / "wikimedia_selected_events.json"
OUT_CSV = ROOT / "data" / "wikimedia_selected.csv"


def clean(s: str) -> str:
    s = html.unescape(str(s or ""))
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > 320:
        cut = max(s.rfind("。", 0, 320), s.rfind("；", 0, 320), s.rfind(".", 0, 320))
        s = s[: cut + 1 if cut >= 80 else 320].strip()
    return s


def main() -> int:
    items: list[dict[str, Any]] = []
    paths = []
    for folder in (RAW, TRACKED):
        if folder.exists():
            paths.extend(sorted(folder.glob("*.json")))
    for path in paths:
        m, d = int(path.stem[:2]), int(path.stem[3:])
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        for entry in payload.get("selected", []):
            year = entry.get("year")
            text = clean(entry.get("text", ""))
            if not isinstance(year, int) or year < -5000 or year > 2026 or len(text) < 8:
                continue
            pages = entry.get("pages") or []
            url = ""
            aliases: list[str] = []
            for p in pages[:3]:
                if not isinstance(p, dict):
                    continue
                if not url:
                    url = ((p.get("content_urls") or {}).get("desktop") or {}).get("page", "")
                title = p.get("title")
                if title and len(str(title)) >= 2:
                    aliases.append(str(title))
            if not url:
                from urllib.parse import quote

                url = "https://zh.wikipedia.org/wiki/" + quote(f"{m}月{d}日", safe="")
            items.append(
                {
                    "date": f"{year:04d}-{m:02d}-{d:02d}" if year >= 0 else f"-{abs(year):04d}-{m:02d}-{d:02d}",
                    "year": year,
                    "month": m,
                    "day": d,
                    "event": text,
                    "aliases": aliases,
                    "url": url,
                    "source": "WikimediaSelected",
                    "edition": "selected-feed-zh",
                    "note": "Wikimedia OnThisDay selected feed（中文，可能为繁体）",
                }
            )
    # 同日同文去重
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for x in items:
        key = (x["date"], re.sub(r"[^\w\u4e00-\u9fff]+", "", x["event"].lower()))
        if key in seen:
            continue
        seen.add(key)
        out.append(x)
    out.sort(key=lambda x: (x["year"], x["month"], x["day"], x["event"]))
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", encoding="utf-8-sig", newline="") as fh:
        fields = ["date", "year", "month", "day", "event", "source", "url", "note"]
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(out)
    print(f"raw_days={len(list(RAW.glob('*.json')))} entries={len(out)} years={out[0]['year'] if out else None}..{out[-1]['year'] if out else None}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
