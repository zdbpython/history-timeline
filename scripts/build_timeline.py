#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 data/raw 的三源数据清洗、去重、打分，生成：
  data/timeline.csv
  data/timeline.json
  data/by_day/MM-DD.json
  data/build_report.json

只依赖 Python 标准库。日期约定：
  * 公元后：YYYY-MM-DD（补零，如 0045-03-15）
  * 公元前：负数年份 + 补零，如 -0045-03-15 表示公元前 45 年 3 月 15 日
  * year 字段为带符号整数；-1 表示公元前 1 年。
"""
from __future__ import annotations

import calendar
import csv
import html
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data"
BY_DAY = OUT / "by_day"
CONFIG = ROOT / "config"

SOURCE_LABELS = {
    "history_cn": "Wikipedia-ZH",
    "baike": "BaiduBaike",
    "muffin": "MuffinLabs",
    "curated": "Curated",
}
SOURCE_PRIORITY = {
    "curated": 100,
    "history_cn": 30,
    "baike": 20,
    "muffin": 10,
}
SOURCE_FAMILY = {
    "history_cn": "wikipedia",
    "muffin": "wikipedia",
    "baike": "baidu",
    "curated": "curated",
}
TYPE_MAP = {
    "events": "event",
    "event": "event",
    "births": "birth",
    "birth": "birth",
    "deaths": "death",
    "death": "death",
}
TYPE_RANK = {"event": 0, "birth": 1, "death": 2}
TYPE_ORDER = {"event", "birth", "death"}

DEFAULT_SCORING = {
    "keyword_groups": [
        {"name": "首次/里程碑", "weight": 10, "terms": ["首次", "第一次", "首个", "第一人", "人类第一", "first", "for the first time"]},
        {"name": "登月/深空", "weight": 10, "terms": ["登月", "月球", "moon landing", "apollo"]},
        {"name": "投降/终战", "weight": 8, "terms": ["投降", "终战", "surrender", "capitulation"]},
        {"name": "建国/成立", "weight": 6, "terms": ["成立", "建国", "建立", "founded", "establish", "proclaimed"]},
        {"name": "独立/解放", "weight": 6, "terms": ["独立", "解放", "independence", "liberation"]},
        {"name": "革命/政变", "weight": 6, "terms": ["革命", "政变", "revolution", "coup"]},
        {"name": "战争/战役", "weight": 3, "terms": ["战争", "战役", "空袭", "war", "battle", "invasion"]},
        {"name": "条约/协定", "weight": 4, "terms": ["条约", "协定", "协议", "treaty", "agreement", "armistice"]},
        {"name": "发明/发现", "weight": 5, "terms": ["发明", "发现", "invention", "discovery", "patent"]},
        {"name": "灾难/事故", "weight": 6, "terms": ["地震", "海啸", "核事故", "空难", "灾难", "earthquake", "tsunami", "disaster", "accident"]},
        {"name": "航天/太空", "weight": 5, "terms": ["航天", "飞船", "卫星", "宇航员", "spacecraft", "satellite", "astronaut"]},
        {"name": "奥运/大会", "weight": 5, "terms": ["奥运会", "奥林匹克", "olympic"]},
        {"name": "王朝/帝国", "weight": 2, "terms": ["王朝", "帝国", "emperor", "dynasty", "empire"]},
        {"name": "国家元首", "weight": 2, "terms": ["总统", "首相", "主席", "president", "prime minister"]},
    ],
    "type_base": {"event": 5, "birth": 0, "death": 0},
    "family_bonus": 6,
    "family_bonus_cap": 12,
    "link_bonus_cap": 3,
    "recommend_bonus": 3,
    "keyword_cap": 40,
}

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
YEAR_PREFIX_RE = re.compile(r"^(?:公元前|前|公元)?\s*(\d{1,6})\s*年(?:\s*[：:，,、\-—\s]*)?")
YEAR_ANY_RE = re.compile(r"(?:公元前|前|公元)\s*(\d{1,6})\s*年")
TAG_RE = re.compile(r"<[^>]+>")


@dataclass
class Stats:
    parsed: Counter = field(default_factory=Counter)
    dropped: Counter = field(default_factory=Counter)
    merged_exact: int = 0
    merged_near: int = 0
    seed_matched: int = 0
    seed_inserted: int = 0
    flags: Counter = field(default_factory=Counter)
    dates: Counter = field(default_factory=Counter)


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.I)
    text = TAG_RE.sub("", text)
    text = html.unescape(text)
    text = text.replace("\u00a0", " ")
    text = re.sub(r"\[\s*(?:注|来源)?\s*\d+\s*\]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = text.replace("更多>>", "").strip()
    text = re.sub(r"\s*更多\s*$", "", text).strip()
    return text


def strip_leading_year(text: str) -> str:
    return YEAR_PREFIX_RE.sub("", text, count=1).strip()


def parse_year(raw: Any, text: str = "") -> tuple[int | None, list[str]]:
    """返回 (带符号年份, flags)。前 221 -> -221；公元前 221 -> -221；公元 70 -> 70。"""
    flags: list[str] = []
    s = unicodedata.normalize("NFKC", str(raw or "")).strip()
    if not s and text:
        m = re.match(r"^(公元前|前|公元)?\s*(\d{1,6})\s*年", text.strip())
        if m:
            s = ("-" if m.group(1) in {"前", "公元前"} else "") + m.group(2)
            flags.append("year_from_text")
    if not s:
        return None, flags
    if s in {"0", "00", "000"}:
        return None, flags + ["year_zero"]
    approx = False
    if re.search(r"约|大约| circa|ca\.|c\.", s, flags=re.I):
        approx = True
        flags.append("year_approx")
    negative = False
    if re.search(r"公元前|前", s) or s.startswith("-"):
        negative = True
    m = re.search(r"(\d{1,6})", s)
    if not m:
        return None, flags + ["year_unparsed"]
    year = int(m.group(1))
    if negative:
        year = -year
    if year == 0:
        return None, flags + ["year_zero"]
    if year < -5000 or year > 2030:
        return None, flags + ["year_out_of_range"]
    return year, flags


def parse_muffin_year(raw: Any) -> int | None:
    s = str(raw or "").strip()
    if not s:
        return None
    m = re.search(r"(\d{1,6})\s*(BC|BCE)", s, flags=re.I)
    if m:
        return -int(m.group(1))
    m = re.search(r"(?:AD|CE)\s*(\d{1,6})", s, flags=re.I)
    if m:
        return int(m.group(1))
    m = re.search(r"(-?\d{1,6})", s)
    return int(m.group(1)) if m else None


def valid_month_day(month: int, day: int) -> bool:
    if not (1 <= month <= 12):
        return False
    if month == 2 and day == 29:
        return True
    return 1 <= day <= calendar.monthrange(2024, month)[1]


def is_leap_year(year: int) -> bool:
    # 公历闰年；公元前年份按天文年/绝对值做近似标记，仅用于质量提示。
    y = abs(year)
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


def date_full(year: int, month: int, day: int) -> str:
    if year < 0:
        return f"-{abs(year):04d}-{month:02d}-{day:02d}"
    return f"{year:04d}-{month:02d}-{day:02d}"


def date_key(month: int, day: int) -> str:
    return f"{month:02d}-{day:02d}"


def zh_day_url(month: int, day: int) -> str:
    from urllib.parse import quote

    return "https://zh.wikipedia.org/wiki/" + quote(f"{month}月{day}日", safe="")


def make_record(
    *,
    source_key: str,
    year: int,
    month: int,
    day: int,
    typ: str,
    text: str,
    url: str,
    link_count: int = 0,
    recommend: bool = False,
    flags: Iterable[str] = (),
) -> dict[str, Any]:
    text = clean_text(text)
    text = strip_leading_year(text)
    if len(text) > 320:
        cut = max(text.rfind("。", 0, 320), text.rfind("；", 0, 320), text.rfind(".", 0, 320))
        text = text[: (cut + 1 if cut >= 80 else 320)].strip()
    fl = list(dict.fromkeys(flags))
    if year < 0:
        fl.append("bc")
    if month == 2 and day == 29:
        fl.append("leap_day")
    if not is_leap_year(year) and month == 2 and day == 29:
        fl.append("nonleap_feb29")
    if re.search(r"农历|正月初|正月十五|八月十五|腊月|除夕", text):
        fl.append("lunar_text")
    if re.search(r"12\s*月\s*31\s*日\s*夜|除夕夜|跨年", text):
        fl.append("cross_year_text")
    norm = normalize_for_match(text)
    return {
        "year": year,
        "month": month,
        "day": day,
        "date_full": date_full(year, month, day),
        "date_key": date_key(month, day),
        "event": text,
        "type": typ,
        "url": url,
        "source": SOURCE_LABELS[source_key],
        "sources": [SOURCE_LABELS[source_key]],
        "families": {SOURCE_FAMILY[source_key]},
        "score": 0,
        "score_detail": "",
        "flags": fl,
        "note": "",
        "seed": False,
        "_source_key": source_key,
        "_priority": SOURCE_PRIORITY[source_key],
        "_link_count": link_count,
        "_recommend": recommend,
        "_norm": norm,
        "_tokens": None,
    }


def normalize_for_match(text: str) -> str:
    t = unicodedata.normalize("NFKC", text).lower()
    t = re.sub(r"^(?:公元前|前|公元)?\s*\d{1,6}\s*年\s*[：:，,、\-—\s]*", "", t)
    t = re.sub(r"\[\s*(?:注|来源)?\s*\d+\s*\]", "", t)
    t = re.sub(r"[^\w\u4e00-\u9fff]+", "", t)
    return t


def tokens_for(text: str) -> set[str]:
    norm = normalize_for_match(text)
    if CJK_RE.search(norm):
        return {norm[i : i + 2] for i in range(max(0, len(norm) - 1))}
    return set(re.findall(r"\w+", norm))


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def choose_canonical(target: dict[str, Any], incoming: dict[str, Any]) -> None:
    """把 incoming 的来源合并进 target；文本/URL 选优先级更高的来源。"""
    if incoming["_priority"] > target["_priority"]:
        for key in ("event", "url", "source", "year", "month", "day", "date_full", "date_key", "_source_key", "_priority"):
            target[key] = incoming[key]
    target["sources"] = list(dict.fromkeys(target["sources"] + incoming["sources"]))
    target["families"] = set(target["families"]) | set(incoming["families"])
    target["flags"] = list(dict.fromkeys(target["flags"] + incoming["flags"]))
    target["_link_count"] = max(target.get("_link_count", 0), incoming.get("_link_count", 0))
    target["_recommend"] = bool(target.get("_recommend")) or bool(incoming.get("_recommend"))
    target["_norm"] = normalize_for_match(target["event"])


def should_near_merge(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if a["year"] != b["year"] or a["type"] != b["type"]:
        return False
    if a["_source_key"] == b["_source_key"]:
        return False
    # 只对同一语言做文本相似度合并；跨语言交给 curated alias。
    a_cjk = bool(CJK_RE.search(a["event"]))
    b_cjk = bool(CJK_RE.search(b["event"]))
    if a_cjk != b_cjk:
        return False
    if a["_tokens"] is None:
        a["_tokens"] = tokens_for(a["event"])
    if b["_tokens"] is None:
        b["_tokens"] = tokens_for(b["event"])
    la, lb = len(a["_norm"]), len(b["_norm"])
    if min(la, lb) < 8:
        return False
    # 标题 vs「标题 + 描述」：包含关系直接视为同一事件
    if min(la, lb) >= 10 and (a["_norm"] in b["_norm"] or b["_norm"] in a["_norm"]):
        return True
    if min(la, lb) / max(la, lb) < 0.40:
        return False
    sim = jaccard(a["_tokens"], b["_tokens"])
    threshold = 0.40 if a_cjk else 0.65
    if sim >= threshold:
        return True
    return False


def parse_history_cn(stats: Stats) -> list[dict[str, Any]]:
    path = RAW / "history-today-cn" / "merged.json"
    if not path.exists():
        print(f"[build] missing {path}", file=sys.stderr)
        return []
    obj = load_json(path)
    records: list[dict[str, Any]] = []
    for dk, day_obj in obj.items():
        m = int(day_obj.get("month") or dk.split("-")[0])
        d = int(day_obj.get("day") or dk.split("-")[1])
        if not valid_month_day(m, d):
            stats.dropped["invalid_date"] += 1
            continue
        for e in day_obj.get("entries", []):
            typ = TYPE_MAP.get(str(e.get("type", "")))
            if typ not in TYPE_ORDER:
                stats.dropped["holiday_or_unknown_type"] += 1
                continue
            text = clean_text(e.get("text", ""))
            year, yflags = parse_year(e.get("year"), text)
            if year is None:
                stats.dropped["unknown_or_invalid_year"] += 1
                continue
            rec = make_record(
                source_key="history_cn",
                year=year,
                month=m,
                day=d,
                typ=typ,
                text=text,
                url=zh_day_url(m, d),
                flags=yflags,
            )
            if len(rec["event"]) < 3:
                stats.dropped["too_short"] += 1
                continue
            records.append(rec)
            stats.parsed["history_cn"] += 1
    return records


def parse_baike(stats: Stats) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for path in sorted((RAW / "baike").glob("*.json")):
        try:
            obj = load_json(path)
        except Exception as exc:
            print(f"[build] baike parse failed {path}: {exc}", file=sys.stderr)
            continue
        month_key = next(iter(obj), "")
        m = int(month_key)
        for day_key, arr in obj[month_key].items():
            d = int(day_key[2:4])
            if not valid_month_day(m, d):
                stats.dropped["invalid_date"] += 1
                continue
            for e in arr:
                typ = TYPE_MAP.get(str(e.get("type", "")))
                if typ not in TYPE_ORDER:
                    stats.dropped["holiday_or_unknown_type"] += 1
                    continue
                title = clean_text(e.get("title", ""))
                desc = clean_text(e.get("desc", ""))
                year, yflags = parse_year(e.get("year"), title)
                if year is None:
                    stats.dropped["unknown_or_invalid_year"] += 1
                    continue
                text = title
                if desc and normalize_for_match(desc) not in normalize_for_match(title):
                    text = f"{title}。{desc}"
                rec = make_record(
                    source_key="baike",
                    year=year,
                    month=m,
                    day=d,
                    typ=typ,
                    text=text,
                    url=str(e.get("link") or f"https://baike.baidu.com/calendar?date={date_full(year, m, d)}"),
                    recommend=bool(e.get("recommend")),
                    flags=yflags,
                )
                if len(rec["event"]) < 3:
                    stats.dropped["too_short"] += 1
                    continue
                records.append(rec)
                stats.parsed["baike"] += 1
    return records


def parse_muffinlabs(stats: Stats) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for path in sorted((RAW / "muffinlabs").glob("*.json")):
        try:
            obj = load_json(path)
        except Exception:
            continue
        day_key = path.stem
        m, d = int(day_key[:2]), int(day_key[3:])
        if not valid_month_day(m, d):
            stats.dropped["invalid_date"] += 1
            continue
        for e in obj.get("data", {}).get("Events", []):
            year = parse_muffin_year(e.get("year"))
            if year is None:
                stats.dropped["unknown_or_invalid_year"] += 1
                continue
            if year < -5000 or year > 2030:
                stats.dropped["year_out_of_range"] += 1
                continue
            links = e.get("links") or []
            url = ""
            if links and isinstance(links[0], dict):
                url = str(links[0].get("link") or "")
            if not url:
                url = f"https://history.muffinlabs.com/date/{m}/{d}"
            rec = make_record(
                source_key="muffin",
                year=year,
                month=m,
                day=d,
                typ="event",
                text=str(e.get("text") or ""),
                url=url,
                link_count=len(links),
            )
            if len(rec["event"]) < 3:
                stats.dropped["too_short"] += 1
                continue
            records.append(rec)
            stats.parsed["muffin"] += 1
    return records


def dedupe_records(records: list[dict[str, Any]], stats: Stats) -> list[dict[str, Any]]:
    # 1) 精确去重：日期 + 年 + 类型 + 规范化文本
    exact: dict[tuple[int, int, int, str, str], dict[str, Any]] = {}
    for rec in records:
        key = (rec["year"], rec["month"], rec["day"], rec["type"], rec["_norm"])
        if key in exact:
            choose_canonical(exact[key], rec)
            stats.merged_exact += 1
        else:
            exact[key] = rec
    records = list(exact.values())

    # 2) 近似去重：按日期分桶，只在中文/英文同语言内比较
    by_day: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        by_day[(rec["month"], rec["day"])].append(rec)
    merged: list[dict[str, Any]] = []
    for (m, d), group in by_day.items():
        # 按年份、类型预排序，减少无意义比较
        group.sort(key=lambda r: (r["year"], r["type"], -len(r["_norm"])))
        kept: list[dict[str, Any]] = []
        for rec in group:
            candidates = [x for x in kept if x["year"] == rec["year"] and x["type"] == rec["type"]]
            hit = None
            for cand in candidates:
                if should_near_merge(cand, rec):
                    hit = cand
                    break
            if hit is not None:
                choose_canonical(hit, rec)
                stats.merged_near += 1
            else:
                kept.append(rec)
        merged.extend(kept)
    return merged


def load_scoring() -> dict[str, Any]:
    path = CONFIG / "scoring.json"
    if path.exists():
        try:
            return load_json(path)
        except Exception as exc:
            print(f"[build] scoring.json invalid, use defaults: {exc}", file=sys.stderr)
    return DEFAULT_SCORING


def term_hit(term: str, lower_text: str) -> bool:
    if term.isascii() and re.fullmatch(r"[a-z0-9 ·\-']+", term):
        return bool(re.search(r"\b" + re.escape(term) + r"\b", lower_text))
    return term in lower_text


def compute_score(rec: dict[str, Any], cfg: dict[str, Any]) -> tuple[int, str]:
    text_lower = rec["event"].lower()
    keyword_points = 0
    hits: list[str] = []
    for group in cfg["keyword_groups"]:
        if any(term_hit(str(t).lower(), text_lower) for t in group["terms"]):
            keyword_points += int(group["weight"])
            hits.append(group["name"])
    keyword_points = min(keyword_points, int(cfg.get("keyword_cap", 40)))
    base = int(cfg.get("type_base", {}).get(rec["type"], 0))
    families = len(rec["families"])
    family = min(max(0, families - 1) * int(cfg.get("family_bonus", 6)), int(cfg.get("family_bonus_cap", 12)))
    links = min(max(0, int(rec.get("_link_count", 0)) - 1), int(cfg.get("link_bonus_cap", 3)))
    recommend = int(cfg.get("recommend_bonus", 3)) if rec.get("_recommend") else 0
    if rec.get("seed"):
        total = int(rec.get("_seed_priority", 100)) + family + links + recommend
        detail = f"seed={rec.get('_seed_priority', 100)};family=+{family};links=+{links};recommend=+{recommend};total={total}"
    else:
        total = base + keyword_points + family + links + recommend
        detail = f"base={base};kw=+{keyword_points}({','.join(hits) or 'none'});family=+{family};links=+{links};recommend=+{recommend};total={total}"
    return total, detail


def seed_aliases_norm(seed: dict[str, Any]) -> list[str]:
    aliases = [normalize_for_match(str(a)) for a in seed.get("aliases", []) if str(a).strip()]
    aliases.append(normalize_for_match(seed.get("text", "")))
    return [a for a in aliases if len(a) >= 2]


def apply_seeds(records: list[dict[str, Any]], stats: Stats) -> list[dict[str, Any]]:
    path = CONFIG / "curated_seeds.json"
    if not path.exists():
        return records
    seeds = load_json(path)
    by_day: dict[tuple[int, int, int], list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        by_day[(rec["year"], rec["month"], rec["day"])].append(rec)
    result = list(records)
    consumed: set[int] = set()

    for seed in seeds:
        if seed.get("type") != "event":
            continue
        y, m, d = int(seed["year"]), int(seed["month"]), int(seed["day"])
        aliases = seed_aliases_norm(seed)
        candidates = []
        for rec in by_day.get((y, m, d), []):
            if rec["type"] != "event" or id(rec) in consumed:
                continue
            if any(a in rec["_norm"] for a in aliases):
                candidates.append(rec)
        if candidates:
            base = candidates[0]
            for other in candidates[1:]:
                choose_canonical(base, other)
                consumed.add(id(other))
            consumed.add(id(base))
            sources = list(base["sources"])
            families = set(base["families"])
            flags = list(base["flags"])
            for c in candidates:
                sources = list(dict.fromkeys(sources + c["sources"]))
                families |= set(c["families"])
                flags = list(dict.fromkeys(flags + c["flags"]))
            source_name = "Curated"
            families.add("curated")
            sources = ["Curated"] + [s for s in sources if s != "Curated"]
            rec = {
                "year": y,
                "month": m,
                "day": d,
                "date_full": date_full(y, m, d),
                "date_key": date_key(m, d),
                "event": seed["text"],
                "type": "event",
                "url": seed["url"],
                "source": source_name,
                "sources": sources,
                "families": families,
                "flags": flags,
                "score": 0,
                "score_detail": "",
                "note": seed.get("note", ""),
                "seed": True,
                "_source_key": "curated",
                "_priority": 100,
                "_link_count": max((c.get("_link_count", 0) for c in candidates), default=0),
                "_recommend": any(c.get("_recommend") for c in candidates),
                "_norm": normalize_for_match(seed["text"]),
                "_tokens": None,
                "_seed_priority": int(seed.get("priority", 100)),
            }
            result.append(rec)
            stats.seed_matched += 1
        else:
            rec = {
                "year": y,
                "month": m,
                "day": d,
                "date_full": date_full(y, m, d),
                "date_key": date_key(m, d),
                "event": seed["text"],
                "type": "event",
                "url": seed["url"],
                "source": "Curated",
                "sources": ["Curated"],
                "families": {"curated"},
                "flags": ["bc"] if y < 0 else [],
                "score": 0,
                "score_detail": "",
                "note": seed.get("note", ""),
                "seed": True,
                "_source_key": "curated",
                "_priority": 100,
                "_link_count": 0,
                "_recommend": False,
                "_norm": normalize_for_match(seed["text"]),
                "_tokens": None,
                "_seed_priority": int(seed.get("priority", 100)),
            }
            result.append(rec)
            stats.seed_inserted += 1

    # 移除被 seed 合并掉的旧记录
    result = [r for r in result if id(r) not in consumed]
    return result


def finalize(records: list[dict[str, Any]], cfg: dict[str, Any], stats: Stats) -> list[dict[str, Any]]:
    as_of = date.today()
    cleaned: list[dict[str, Any]] = []
    for rec in records:
        if rec["year"] == as_of.year and (rec["month"], rec["day"]) > (as_of.month, as_of.day):
            stats.dropped["future_in_current_year"] += 1
            continue
        if rec["year"] > as_of.year:
            stats.dropped["future_year"] += 1
            continue
        score, detail = compute_score(rec, cfg)
        rec["score"] = score
        rec["score_detail"] = detail
        rec["sources"] = "|".join(dict.fromkeys(rec["sources"]))
        rec["flags"] = "|".join(dict.fromkeys(rec["flags"]))
        rec["seed"] = bool(rec.get("seed"))
        rec["note"] = rec.get("note", "")
        # 清理内部字段
        for key in ("_source_key", "_priority", "_link_count", "_recommend", "_norm", "_tokens", "_seed_priority", "families", "date_key"):
            rec.pop(key, None)
        rec["source"] = str(rec["source"])
        cleaned.append(rec)
    cleaned.sort(key=lambda r: (r["year"], r["month"], r["day"], -r["score"], TYPE_RANK.get(r["type"], 9), r["event"]))
    return cleaned


def write_outputs(records: list[dict[str, Any]], stats: Stats) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    # CSV
    fields = ["date_full", "year", "month", "day", "event", "type", "score", "sources", "source", "url", "score_detail", "flags", "seed", "note"]
    csv_path = OUT / "timeline.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for rec in records:
            writer.writerow(rec)
    # JSON
    (OUT / "timeline.json").write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")

    # by_day
    BY_DAY.mkdir(parents=True, exist_ok=True)
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        key = f"{rec['month']:02d}-{rec['day']:02d}"
        grouped[key].append(rec)
    for m in range(1, 13):
        for d in range(1, calendar.monthrange(2024, m)[1] + 1):
            key = f"{m:02d}-{d:02d}"
            events = sorted(grouped.get(key, []), key=lambda r: (-r["score"], r["year"], TYPE_RANK.get(r["type"], 9), r["event"]))
            payload = {
                "date_key": key,
                "month": m,
                "day": d,
                "count": len(events),
                "events": events,
            }
            (BY_DAY / f"{key}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    # build report
    years = [r["year"] for r in records]
    report = {
        "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
        "as_of": date.today().isoformat(),
        "total_records": len(records),
        "parsed": dict(stats.parsed),
        "dropped": dict(stats.dropped),
        "merged_exact": stats.merged_exact,
        "merged_near": stats.merged_near,
        "seed_matched": stats.seed_matched,
        "seed_inserted": stats.seed_inserted,
        "year_min": min(years) if years else None,
        "year_max": max(years) if years else None,
        "bc_records": sum(1 for r in records if r["year"] < 0),
        "leap_day_records": sum(1 for r in records if r["month"] == 2 and r["day"] == 29),
        "types": dict(Counter(r["type"] for r in records)),
        "sources": dict(Counter(s for r in records for s in str(r["sources"]).split("|") if s)),
        "dates_with_events": len(grouped),
    }
    (OUT / "build_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    stats = Stats()
    records: list[dict[str, Any]] = []
    records += parse_history_cn(stats)
    records += parse_baike(stats)
    records += parse_muffinlabs(stats)
    print(f"[build] parsed={len(records)} {dict(stats.parsed)}")
    records = dedupe_records(records, stats)
    print(f"[build] after dedupe={len(records)} exact={stats.merged_exact} near={stats.merged_near}")
    records = apply_seeds(records, stats)
    print(f"[build] seeds matched={stats.seed_matched} inserted={stats.seed_inserted}")
    cfg = load_scoring()
    records = finalize(records, cfg, stats)
    write_outputs(records, stats)
    print(f"[build] wrote {OUT / 'timeline.csv'} ({len(records)} rows)")
    print(f"[build] dropped={dict(stats.dropped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
