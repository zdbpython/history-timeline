#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 59 册教材 PDF 文字层中抽取「带完整年月日的事件」与「人物」。

输出：
  config/textbook_extracted_events.json
  config/textbook_extracted_people.json
  data/textbook_extracted_events.csv
  data/textbook_extracted_people.csv
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import jieba.posseg as pseg

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data" / "textbook_text"
OUT = ROOT / "data"
TEXTBOOK_INDEX = ROOT / "config" / "textbook_index.json"
TIMELINE = OUT / "timeline.json"

DATE_RE = re.compile(r"(公元前|前|公元)?\s*(\d{1,4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
SENT_SPLIT = re.compile(r"[。；\n]")
NAME_PREFIX = re.compile(r"^([\u4e00-\u9fff·]{2,12})[，,。]")


def clean(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    return s


def level_of(path: Path) -> tuple[int | None, str]:
    m = re.match(r"(\d{2})_", path.name)
    if not m:
        return None, ""
    grade = int(m.group(1))
    return grade, ("小学" if grade <= 6 else "初中" if grade <= 9 else "高中")


def valid_date(y: int, m: int, d: int) -> bool:
    if y == 0 or y < -5000 or y > 2026:
        return False
    if not (1 <= m <= 12):
        return False
    max_d = 29 if (m == 2 and d == 29) else (30 if m in (4, 6, 9, 11) else 31)
    return 1 <= d <= max_d


def text_files() -> list[Path]:
    if not CORPUS.exists():
        return []
    return sorted(CORPUS.glob("*/*.txt"))


def name_index() -> dict[str, dict[str, list[str]]]:
    """从主时间线的 birth/death 记录构建姓名 → 日期索引。"""
    data = json.loads(TIMELINE.read_text(encoding="utf-8"))
    index: dict[str, dict[str, list[str]]] = {}
    for r in data:
        if r.get("type") not in {"birth", "death"}:
            continue
        text = str(r.get("event", ""))
        m = NAME_PREFIX.match(text)
        if not m:
            continue
        name = m.group(1).strip()
        if len(name) < 2:
            continue
        slot = index.setdefault(name, {"birth": [], "death": []})
        slot.setdefault(r["type"], []).append(r["date_full"])
    return index


def extract_events(files: list[Path]) -> list[dict]:
    events: list[dict] = []
    for path in files:
        text = path.read_text(encoding="utf-8", errors="ignore")
        for sent in SENT_SPLIT.split(text):
            sent = clean(sent)
            if len(sent) < 12 or len(sent) > 420:
                continue
            for m in DATE_RE.finditer(sent):
                prefix, y, mo, da = m.groups()
                year = -int(y) if prefix in {"公元前", "前"} else int(y)
                month, day = int(mo), int(da)
                if not valid_date(year, month, day):
                    continue
                events.append({
                    "date": f"-{abs(year):04d}-{month:02d}-{day:02d}" if year < 0 else f"{year:04d}-{month:02d}-{day:02d}",
                    "year": year,
                    "month": month,
                    "day": day,
                    "text": sent[:320],
                    "subject": path.parent.name,
                    "file": path.name,
                    "grade": level_of(path)[0],
                    "level": level_of(path)[1],
                    "kind": "event",
                })
    # 按日期 + 规范化文本去重
    out = []
    seen = set()
    for x in events:
        key = (x["date"], re.sub(r"[^\w\u4e00-\u9fff]+", "", x["text"]))
        if key in seen:
            continue
        seen.add(key)
        out.append(x)
    return out


def extract_people(files: list[Path], names: dict[str, dict[str, list[str]]]) -> list[dict]:
    people: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for path in files:
        text = path.read_text(encoding="utf-8", errors="ignore")
        # 逐句分词，降低内存；nr 为人名
        for sent in SENT_SPLIT.split(text):
            if len(sent) < 4:
                continue
            for word, flag in pseg.cut(sent):
                if flag != "nr":
                    continue
                name = word.strip()
                if name not in names:
                    continue
                for typ in ("birth", "death"):
                    for date in names[name].get(typ, []):
                        key = (name, typ, date)
                        if key in seen:
                            continue
                        seen.add(key)
                        people.append({
                            "name": name,
                            "type": typ,
                            "date": date,
                            "subject": path.parent.name,
                            "file": path.name,
                            "grade": level_of(path)[0],
                            "level": level_of(path)[1],
                        })
    return people


def main() -> int:
    files = text_files()
    if not files:
        print("no textbook txt")
        return 1
    names = name_index()
    events = extract_events(files)
    people = extract_people(files, names)
    OUT.mkdir(parents=True, exist_ok=True)
    (ROOT / "config").mkdir(parents=True, exist_ok=True)
    (ROOT / "config" / "textbook_extracted_events.json").write_text(json.dumps(events, ensure_ascii=False, indent=2), encoding="utf-8")
    (ROOT / "config" / "textbook_extracted_people.json").write_text(json.dumps(people, ensure_ascii=False, indent=2), encoding="utf-8")
    with (OUT / "textbook_extracted_events.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["date", "year", "month", "day", "text", "subject", "grade", "level", "file"])
        w.writeheader()
        for x in events:
            w.writerow({k: x.get(k, "") for k in w.fieldnames})
    with (OUT / "textbook_extracted_people.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["name", "type", "date", "subject", "grade", "level", "file"])
        w.writeheader()
        for x in people:
            w.writerow(x)
    print(f"text_files={len(files)} events={len(events)} people={len(people)}")
    print(f"event_dates={len(set(x['date'] for x in events))} person_names={len(set(x['name'] for x in people))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
