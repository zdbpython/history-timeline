#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""解析《中华人民共和国大事记》2019/2009 两版全文，输出可入库的逐日条目。

输入（需先抓取到本地，见 README / data/raw/chronicle）：
  * theorychina_2019.html 或 xinhua_2019.html
  * chinanews_2009_*.html

输出：
  * config/official_chronology_events.json
  * data/official_chronology.csv
"""
from __future__ import annotations

import csv
import html
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "chronicle"
OUT_JSON = ROOT / "config" / "official_chronology_events.json"
OUT_CSV = ROOT / "data" / "official_chronology.csv"

DIGITS = {"〇": 0, "零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def text_of(path: Path, encoding: str = "utf-8") -> str:
    raw = path.read_bytes().decode(encoding, "ignore")
    raw = re.sub(r"<script.*?</script>", "", raw, flags=re.S | re.I)
    raw = re.sub(r"<style.*?</style>", "", raw, flags=re.S | re.I)
    raw = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
    raw = re.sub(r"</p>", "\n", raw, flags=re.I)
    raw = re.sub(r"<[^>]+>", " ", raw)
    raw = html.unescape(raw).replace("\xa0", " ")
    raw = re.sub(r"[ \t\r\f\v]+", " ", raw)
    raw = re.sub(r"\n\s*\n+", "\n", raw)
    return raw


def cnyear(s: str) -> int:
    s = s.rstrip("年")
    return int("".join(str(DIGITS[c]) for c in s))


def clean_body(s: str) -> str:
    s = re.sub(r"[\u3000\t ]+", " ", s).strip()
    # 去掉 HTML 换行造成的中文字符间空格，保留数字/英文之间的间距
    s = re.sub(r" (?=[\u4e00-\u9fff])", "", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff]) ", "", s)
    s = re.sub(r"\s*[。；]\s*", lambda m: m.group(0).strip(), s)
    return s


def trim(s: str, limit: int = 320) -> str:
    s = s.strip()
    if len(s) <= limit:
        return s
    cut = max(s.rfind("。", 0, limit), s.rfind("；", 0, limit), s.rfind(".", 0, limit))
    return s[: cut + 1 if cut >= 80 else limit].strip()


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", s)


def tokens(s: str) -> set[str]:
    n = norm(s)
    return {n[i : i + 2] for i in range(max(0, len(n) - 1))}


def similar(a: str, b: str) -> bool:
    na, nb = norm(a), norm(b)
    if len(na) < 8 or len(nb) < 8:
        return False
    if na in nb or nb in na:
        return True
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return False
    # 2019/2009 两版会重写同一事件；用“较短文本覆盖率”而不是严格 Jaccard
    return len(ta & tb) / min(len(ta), len(tb)) >= 0.35


def parse_2019() -> list[dict[str, Any]]:
    path = RAW / "theorychina_2019.html"
    if not path.exists():
        path = RAW / "xinhua_2019.html"
    if not path.exists():
        raise FileNotFoundError("缺少 2019 版大事记 HTML")
    text = text_of(path, "utf-8")
    start = text.find("一九四九年")
    if start < 0:
        start = text.find("1949年")
    if start < 0:
        raise ValueError("2019 版正文起点未找到")
    text = text[start:]
    entries: list[dict[str, Any]] = []
    year: int | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = re.fullmatch(r"([〇零一二三四五六七八九]{2,4})年", line)
        if m:
            year = cnyear(m.group(1))
            continue
        m = re.fullmatch(r"(19|20)\d{2}年", line)
        if m:
            year = int(line[:4])
            continue
        m = re.match(r"^(\d{4})年(\d{1,2})月(\d{1,2})日\s*[　 ]*(.*)$", line)
        if m:
            y, mo, da = map(int, m.groups()[:3])
            body = m.group(4)
        elif year is not None:
            m = re.match(r"^(\d{1,2})月(\d{1,2})日(?:\s*[－—\-至]\s*\d{1,2}日)?\s*[　 ]*(.*)$", line)
            if not m:
                continue
            y, mo, da, body = year, int(m.group(1)), int(m.group(2)), m.group(3)
        else:
            continue
        body = trim(clean_body(body))
        if len(body) >= 8 and 1949 <= y <= 2019 and 1 <= mo <= 12 and 1 <= da <= 31:
            entries.append(
                {
                    "date": f"{y:04d}-{mo:02d}-{da:02d}",
                    "year": y,
                    "month": mo,
                    "day": da,
                    "event": body,
                    "aliases": [],
                    "url": "https://www.theorychina.org.cn/c/2019-09-27/1266705.shtml",
                    "source": "OfficialChronology",
                    "edition": "2019",
                    "note": "《中华人民共和国大事记（1949年10月—2019年9月）》",
                }
            )
    return entries


def parse_2009() -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for path in sorted(RAW.glob("chinanews_2009_*.html")):
        text = text_of(path, "gb18030")
        # 只保留“全文如下”之后、页码导航之前的正文
        idx = text.find("全文如下")
        if idx >= 0:
            text = text[idx:]
        year: int | None = None
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            m = re.fullmatch(r"([〇零一二三四五六七八九]{2,4})年", line)
            if m:
                year = cnyear(m.group(1))
                continue
            m = re.fullmatch(r"(19|20)\d{2}年", line)
            if m:
                year = int(line[:4])
                continue
            m = re.match(r"^(\d{4})年(\d{1,2})月(\d{1,2})日\s*[　 ]*(.*)$", line)
            if m:
                y, mo, da = map(int, m.groups()[:3])
                body = m.group(4)
            elif year is not None:
                m = re.match(r"^(\d{1,2})月(\d{1,2})日(?:\s*[－—\-至]\s*\d{1,2}日)?\s*[　 ]*(.*)$", line)
                if not m:
                    continue
                y, mo, da, body = year, int(m.group(1)), int(m.group(2)), m.group(3)
            else:
                continue
            body = trim(clean_body(body))
            if len(body) >= 8 and 1949 <= y <= 2009 and 1 <= mo <= 12 and 1 <= da <= 31:
                entries.append(
                    {
                        "date": f"{y:04d}-{mo:02d}-{da:02d}",
                        "year": y,
                        "month": mo,
                        "day": da,
                        "event": body,
                        "aliases": [],
                        "url": "http://www.chinanews.com.cn/gn/news/2009/10-03/1897778.shtml",
                        "source": "OfficialChronology",
                        "edition": "2009",
                        "note": "《中华人民共和国大事记（1949年10月—2009年9月）》",
                    }
                )
    return entries


def dedupe_exact(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in items:
        key = (item["date"], norm(item["event"]))
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def main() -> int:
    first = parse_2019()
    second = parse_2009()
    # 2019 版优先；2009 版只补 2019 没有的事件，避免重复
    merged = dedupe_exact(first)
    for item in second:
        if not any(old["date"] == item["date"] and similar(old["event"], item["event"]) for old in first):
            merged.append(item)
    merged = dedupe_exact(merged)
    merged.sort(key=lambda x: (x["year"], x["month"], x["day"], x["event"]))
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", encoding="utf-8-sig", newline="") as fh:
        fields = ["date", "year", "month", "day", "event", "source", "edition", "url", "note"]
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(merged)
    print(f"2019={len(first)} 2009={len(second)} merged={len(merged)} years={merged[0]['year']}..{merged[-1]['year']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
