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
    "china_modern": "ChinaModern",
    "official": "OfficialChronology",
    "wikimedia_selected": "WikimediaSelected",
    "textbook": "Textbook",
    "textbook_extract": "TextbookExtract",
}
SOURCE_PRIORITY = {
    "curated": 100,
    "china_modern": 45,
    "official": 60,
    "wikimedia_selected": 55,
    "textbook": 130,
    "textbook_extract": 125,
    "history_cn": 30,
    "baike": 20,
    "muffin": 10,
}
SOURCE_FAMILY = {
    "history_cn": "wikipedia",
    "muffin": "wikipedia",
    "baike": "baidu",
    "curated": "curated",
    "china_modern": "china_modern",
    "official": "official",
    "wikimedia_selected": "wikimedia",
    "textbook": "textbook",
    "textbook_extract": "textbook",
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

# 中国近现代专题识别（用于 region/era 标签和专题导出；宁可漏标，不硬把世界事件标成中国）
CHINA_TERMS = [
    "中国", "中华", "北京", "上海", "天津", "重庆", "广州", "南京", "武汉", "香港", "澳门", "台湾",
    "清", "民国", "共产党", "国民党", "毛泽东", "周恩来", "邓小平", "孙中山", "蒋介石",
    "李鸿章", "左宗棠", "曾国藩", "慈禧", "光绪", "康有为", "梁启超", "严复", "张之洞",
    "袁世凯", "段祺瑞", "冯国璋", "李大钊", "陈独秀", "鲁迅", "胡适", "宋庆龄", "宋美龄",
    "张学良", "杨虎城", "朱德", "刘少奇", "陈毅", "彭德怀", "林彪", "华国锋", "胡耀邦",
    "江泽民", "胡锦涛", "习近平", "改革开放", "抗战", "抗日", "解放军", "志愿军",
    "人民大会堂", "天安门", "全国人大", "政协", "国务院", "人民日报", "新华社",
    "中国女排", "奥运", "神舟", "嫦娥", "汶川", "唐山", "一国两制", "香港回归", "澳门回归",
    "鸦片战争", "太平天国", "洋务运动", "甲午", "戊戌", "义和团", "辛亥", "五四",
]

# 官方大事记与已有条目做同日合并时使用的“高辨识度关键词”；
# 只用于同一天的同类型事件，降低“同一事件不同措辞”造成的重复。
OFFICIAL_KEYWORDS = [
    "开国大典", "中央人民政府", "抗美援朝", "土地改革", "三大改造", "一五计划",
    "原子弹", "氢弹", "两弹一星", "东方红一号", "南京长江大桥", "大庆油田",
    "恢复联合国", "中美建交", "中日邦交", "十一届三中全会", "改革开放",
    "经济特区", "香港回归", "澳门回归", "加入世界贸易组织", "神舟", "嫦娥",
    "天问", "北斗", "三峡", "青藏铁路", "西气东输", "南水北调", "奥运会",
    "残奥会", "亚运会", "冬奥会", "高铁", "航母", "蛟龙", "脱贫攻坚",
    "一带一路", "亚投行", "汶川", "唐山", "非典", "新冠", "武汉",
]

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
    china_modern_added: int = 0
    china_modern_matched: int = 0
    china_modern_skipped: int = 0
    official_added: int = 0
    official_matched: int = 0
    official_skipped: int = 0
    wikimedia_selected_added: int = 0
    wikimedia_selected_matched: int = 0
    wikimedia_selected_skipped: int = 0
    textbook_event_added: int = 0
    textbook_event_matched: int = 0
    textbook_people_matched: int = 0
    textbook_people_added: int = 0
    textbook_people_missing: int = 0
    textbook_volume_mapped: int = 0
    textbook_extract_event_added: int = 0
    textbook_extract_event_matched: int = 0
    textbook_extract_people_added: int = 0
    textbook_extract_people_matched: int = 0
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
        payload = obj.get("data", {})
        for section, typ in (("Events", "event"), ("Births", "birth"), ("Deaths", "death")):
            for e in payload.get(section, []):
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
                    typ=typ,
                    text=str(e.get("text") or ""),
                    url=url,
                    link_count=len(links),
                )
                if len(rec["event"]) < 3:
                    stats.dropped["too_short"] += 1
                    continue
                # 出生/逝世条目极度海量：保留有实质描述的（>=50 字），避免把 8 万个
                # 只有姓名的短条目塞进主时间线；完整原始响应仍在 data/raw。
                if typ in {"birth", "death"} and len(rec["event"]) < 50:
                    stats.dropped["people_too_short"] += 1
                    continue
                records.append(rec)
                stats.parsed["muffin"] += 1
    return records


def china_modern_config() -> list[dict[str, Any]]:
    path = CONFIG / "china_modern_events.json"
    if not path.exists():
        return []
    try:
        items = load_json(path)
    except Exception as exc:
        print(f"[build] china_modern_events.json invalid: {exc}", file=sys.stderr)
        return []
    return items if isinstance(items, list) else []


def official_config() -> list[dict[str, Any]]:
    path = CONFIG / "official_chronology_events.json"
    if not path.exists():
        return []
    try:
        items = load_json(path)
    except Exception as exc:
        print(f"[build] official_chronology_events.json invalid: {exc}", file=sys.stderr)
        return []
    return items if isinstance(items, list) else []


def wikimedia_selected_config() -> list[dict[str, Any]]:
    path = CONFIG / "wikimedia_selected_events.json"
    if not path.exists():
        return []
    try:
        items = load_json(path)
    except Exception as exc:
        print(f"[build] wikimedia_selected_events.json invalid: {exc}", file=sys.stderr)
        return []
    return items if isinstance(items, list) else []


def official_similar(a: str, b: str) -> bool:
    """官方大事记文本较长，用覆盖率而非严格 Jaccard，避免同日同事件被拆成两条。"""
    na, nb = normalize_for_match(a), normalize_for_match(b)
    if len(na) < 8 or len(nb) < 8:
        return False
    if na in nb or nb in na:
        return True
    ta, tb = tokens_for(a), tokens_for(b)
    if not ta or not tb:
        return False
    if any(k in a and k in b for k in OFFICIAL_KEYWORDS):
        return True
    return len(ta & tb) / min(len(ta), len(tb)) >= 0.42


def is_china_event(text: str) -> bool:
    return any(term in text for term in CHINA_TERMS)


def apply_china_modern(records: list[dict[str, Any]], stats: Stats) -> list[dict[str, Any]]:
    """把中国近现代专题条目与现有记录合并；新条目按日期/类型/别名去重。"""
    items = china_modern_config()
    if not items:
        return records
    by_day: dict[tuple[int, int, int], list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        by_day[(rec["year"], rec["month"], rec["day"])].append(rec)
    seen: set[tuple[str, str, str]] = set()
    for item in items:
        date_s = str(item.get("date", "")).strip()
        m = re.fullmatch(r"(-?\d{1,6})-(\d{1,2})-(\d{1,2})", date_s)
        if not m:
            stats.china_modern_skipped += 1
            continue
        y, mo, da = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 1840 or y > 2026 or not valid_month_day(mo, da):
            stats.china_modern_skipped += 1
            continue
        text = clean_text(item.get("event", ""))
        if len(text) < 8:
            stats.china_modern_skipped += 1
            continue
        typ = TYPE_MAP.get(str(item.get("type", "event")))
        if typ != "event":
            stats.china_modern_skipped += 1
            continue
        norm = normalize_for_match(text)
        if (date_s, typ, norm) in seen:
            stats.china_modern_skipped += 1
            continue
        seen.add((date_s, typ, norm))
        aliases_raw = item.get("aliases", [])
        if isinstance(aliases_raw, str):
            aliases_raw = [aliases_raw]
        aliases = [normalize_for_match(str(a)) for a in aliases_raw if str(a).strip()]
        aliases.append(norm)
        aliases = [a for a in aliases if len(a) >= 3]
        candidates = []
        for cand in by_day.get((y, mo, da), []):
            if cand["type"] != typ:
                continue
            if any(a in cand["_norm"] for a in aliases):
                candidates.append(cand)
        if candidates:
            for cand in candidates:
                cand["sources"] = list(dict.fromkeys(cand["sources"] + ["ChinaModern"]))
                cand["families"] = set(cand["families"]) | {"china_modern"}
                cand["_china_modern"] = True
            stats.china_modern_matched += 1
            continue
        url = str(item.get("url") or zh_day_url(mo, da))
        rec = make_record(
            source_key="china_modern",
            year=y,
            month=mo,
            day=da,
            typ="event",
            text=text,
            url=url,
            flags=[],
        )
        if not rec["event"]:
            stats.china_modern_skipped += 1
            continue
        rec["_china_modern"] = True
        rec["_china_priority"] = 55
        rec["note"] = str(item.get("note") or item.get("source") or "")
        records.append(rec)
        by_day[(y, mo, da)].append(rec)
        stats.china_modern_added += 1
    return records


def apply_official_chronology(records: list[dict[str, Any]], stats: Stats) -> list[dict[str, Any]]:
    """2019/2009 版《中华人民共和国大事记》：同事件合并来源，不重复插入。"""
    items = official_config()
    if not items:
        return records
    by_day: dict[tuple[int, int, int], list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        by_day[(rec["year"], rec["month"], rec["day"])].append(rec)
    seen: set[tuple[str, str]] = set()
    for item in items:
        date_s = str(item.get("date", "")).strip()
        m = re.fullmatch(r"(-?\d{1,6})-(\d{1,2})-(\d{1,2})", date_s)
        if not m:
            stats.official_skipped += 1
            continue
        y, mo, da = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 1949 or y > 2019 or not valid_month_day(mo, da):
            stats.official_skipped += 1
            continue
        text = clean_text(item.get("event", ""))
        if len(text) < 8:
            stats.official_skipped += 1
            continue
        key = (date_s, normalize_for_match(text))
        if key in seen:
            stats.official_skipped += 1
            continue
        seen.add(key)
        candidates = [
            cand
            for cand in by_day.get((y, mo, da), [])
            if cand["type"] == "event" and official_similar(cand["event"], text)
        ]
        if candidates:
            for cand in candidates:
                cand["sources"] = list(dict.fromkeys(cand["sources"] + ["OfficialChronology"]))
                cand["families"] = set(cand["families"]) | {"official"}
                cand["_china_modern"] = True
            stats.official_matched += 1
            continue
        rec = make_record(
            source_key="official",
            year=y,
            month=mo,
            day=da,
            typ="event",
            text=text,
            url=str(item.get("url") or "https://www.theorychina.org.cn/c/2019-09-27/1266705.shtml"),
            flags=[],
        )
        rec["_china_modern"] = True
        rec["_official"] = True
        rec["_official_priority"] = 60
        rec["note"] = str(item.get("note") or "中华人民共和国大事记")
        records.append(rec)
        by_day[(y, mo, da)].append(rec)
        stats.official_added += 1
    return records


def apply_wikimedia_selected(records: list[dict[str, Any]], stats: Stats) -> list[dict[str, Any]]:
    """Wikimedia selected feed：同日同事件合并，不重复插入。"""
    items = wikimedia_selected_config()
    if not items:
        return records
    by_day: dict[tuple[int, int, int], list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        by_day[(rec["year"], rec["month"], rec["day"])].append(rec)
    for item in items:
        date_s = str(item.get("date", "")).strip()
        m = re.fullmatch(r"(-?\d{1,6})-(\d{1,2})-(\d{1,2})", date_s)
        if not m:
            stats.wikimedia_selected_skipped += 1
            continue
        y, mo, da = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not valid_month_day(mo, da):
            stats.wikimedia_selected_skipped += 1
            continue
        text = clean_text(item.get("event", ""))
        if len(text) < 8:
            stats.wikimedia_selected_skipped += 1
            continue
        aliases_raw = item.get("aliases", [])
        if isinstance(aliases_raw, str):
            aliases_raw = [aliases_raw]
        aliases = [normalize_for_match(str(a)) for a in aliases_raw if len(normalize_for_match(str(a))) >= 3]
        candidates = [
            cand
            for cand in by_day.get((y, mo, da), [])
            if cand["type"] == "event"
            and (
                any(a in cand["_norm"] for a in aliases)
                or official_similar(cand["event"], text)
            )
        ]
        if candidates:
            for cand in candidates:
                cand["sources"] = list(dict.fromkeys(cand["sources"] + ["WikimediaSelected"]))
                cand["families"] = set(cand["families"]) | {"wikimedia"}
            stats.wikimedia_selected_matched += 1
            continue
        rec = make_record(
            source_key="wikimedia_selected",
            year=y,
            month=mo,
            day=da,
            typ="event",
            text=text,
            url=str(item.get("url") or zh_day_url(mo, da)),
            flags=[],
        )
        rec["_wikimedia_selected"] = True
        rec["_wikimedia_priority"] = 55
        rec["note"] = str(item.get("note") or "Wikimedia selected feed")
        records.append(rec)
        by_day[(y, mo, da)].append(rec)
        stats.wikimedia_selected_added += 1
    return records


def textbook_config() -> dict[str, Any]:
    path = CONFIG / "textbook_index.json"
    if not path.exists():
        return {}
    try:
        data = load_json(path)
    except Exception as exc:
        print(f"[build] textbook_index.json invalid: {exc}", file=sys.stderr)
        return {}
    return data if isinstance(data, dict) else {}


def textbook_volumes_config() -> list[dict[str, Any]]:
    path = CONFIG / "textbook_volumes.json"
    if not path.exists():
        return []
    try:
        data = load_json(path)
    except Exception as exc:
        print(f"[build] textbook_volumes.json invalid: {exc}", file=sys.stderr)
        return []
    return data if isinstance(data, list) else []


def _textbook_tag(
    rec: dict[str, Any],
    *,
    priority: int,
    levels: Iterable[str],
    subjects: Iterable[str],
    must: bool,
    ident: str,
) -> None:
    rec["_textbook"] = True
    rec["_textbook_priority"] = max(int(rec.get("_textbook_priority", 0)), priority)
    rec["_textbook_levels"] = list(dict.fromkeys(list(rec.get("_textbook_levels", [])) + list(levels)))
    rec["_textbook_subjects"] = list(dict.fromkeys(list(rec.get("_textbook_subjects", [])) + list(subjects)))
    rec["_textbook_must"] = bool(rec.get("_textbook_must")) or must
    rec["_textbook_ids"] = list(dict.fromkeys(list(rec.get("_textbook_ids", [])) + [ident]))
    rec["sources"] = list(dict.fromkeys(rec["sources"] + ["Textbook"]))
    rec["families"] = set(rec["families"]) | {"textbook"}


def _person_alias_hit(text: str, aliases: Iterable[str]) -> bool:
    return any(text.startswith(a) for a in aliases)


def apply_textbook(records: list[dict[str, Any]], stats: Stats) -> list[dict[str, Any]]:
    cfg = textbook_config()
    if not cfg:
        return records
    by_day: dict[tuple[int, int, int], list[dict[str, Any]]] = defaultdict(list)
    by_name: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        by_day[(rec["year"], rec["month"], rec["day"])].append(rec)
        if rec["type"] in {"birth", "death"}:
            by_name[rec["_norm"]] = by_name.get(rec["_norm"], []) + [rec]

    for idx, item in enumerate(cfg.get("events", [])):
        date_s = str(item.get("date", ""))
        m = re.fullmatch(r"(-?\d{1,6})-(\d{1,2})-(\d{1,2})", date_s)
        if not m:
            continue
        y, mo, da = map(int, m.groups())
        aliases = [normalize_for_match(str(a)) for a in [item.get("name", "")] + list(item.get("aliases", []))]
        aliases = [a for a in aliases if len(a) >= 2]
        candidates = [
            rec for rec in by_day.get((y, mo, da), [])
            if rec["type"] == "event" and any(a in rec["_norm"] for a in aliases)
        ]
        if candidates:
            for rec in candidates:
                _textbook_tag(
                    rec,
                    priority=130,
                    levels=item.get("levels", []),
                    subjects=item.get("subjects", []),
                    must=bool(item.get("must", True)),
                    ident=f"event-{idx}",
                )
            stats.textbook_event_matched += 1
            continue
        rec = make_record(
            source_key="textbook",
            year=y,
            month=mo,
            day=da,
            typ="event",
            text=f"{item.get('name', '')}（教材常考事件）",
            url=str(item.get("url") or zh_day_url(mo, da)),
            flags=[],
        )
        _textbook_tag(
            rec,
            priority=130,
            levels=item.get("levels", []),
            subjects=item.get("subjects", []),
            must=bool(item.get("must", True)),
            ident=f"event-{idx}",
        )
        rec["note"] = "教材常考事件"
        records.append(rec)
        by_day[(y, mo, da)].append(rec)
        stats.textbook_event_added += 1

    for idx, item in enumerate(cfg.get("people", [])):
        aliases = [normalize_for_match(str(a)) for a in [item.get("name", "")] + list(item.get("aliases", []))]
        aliases = [a for a in aliases if len(a) >= 2]
        candidates = [
            rec for rec in records
            if rec["type"] in {"birth", "death"} and _person_alias_hit(rec["_norm"], aliases)
        ]
        if not candidates:
            for date_field, typ in (("birth_date", "birth"), ("death_date", "death")):
                date_s = str(item.get(date_field, ""))
                m = re.fullmatch(r"(-?\d{1,6})-(\d{1,2})-(\d{1,2})", date_s)
                if not m:
                    continue
                y, mo, da = map(int, m.groups())
                if not valid_month_day(mo, da):
                    continue
                rec = make_record(
                    source_key="textbook",
                    year=y,
                    month=mo,
                    day=da,
                    typ=typ,
                    text=f"{item.get('name', '')}{'出生' if typ == 'birth' else '逝世'}",
                    url=str(item.get("url") or zh_day_url(mo, da)),
                    flags=[],
                )
                _textbook_tag(
                    rec,
                    priority=90,
                    levels=item.get("levels", []),
                    subjects=item.get("subjects", []),
                    must=bool(item.get("must", True)),
                    ident=f"person-{idx}",
                )
                rec["note"] = "教材常考人物（出生/逝世）"
                records.append(rec)
                candidates.append(rec)
                stats.textbook_people_added += 1
            if not candidates:
                stats.textbook_people_missing += 1
                continue
        for rec in candidates:
            _textbook_tag(
                rec,
                priority=90,
                levels=item.get("levels", []),
                subjects=item.get("subjects", []),
                must=bool(item.get("must", True)),
                ident=f"person-{idx}",
            )
        stats.textbook_people_matched += 1
    return records


def apply_textbook_volumes(records: list[dict[str, Any]], stats: Stats) -> list[dict[str, Any]]:
    volumes = textbook_volumes_config()
    cfg = textbook_config()
    if not volumes or not cfg:
        return records
    lesson_rows: list[tuple[str, str, str, str]] = []
    for vol in volumes:
        for lesson in vol.get("lessons", []):
            lesson_rows.append((vol.get("title", ""), str(vol.get("grade", "")), str(vol.get("subject", "")), str(lesson)))
    by_ids: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        for ident in rec.get("_textbook_ids", []):
            by_ids[ident].append(rec)
    for idx, item in enumerate(cfg.get("events", [])):
        aliases = [normalize_for_match(str(a)) for a in [item.get("name", "")] + list(item.get("aliases", []))]
        aliases = [a for a in aliases if len(a) >= 2]
        hit_volumes: list[str] = []
        hit_lessons: list[str] = []
        for title, grade, subject, lesson in lesson_rows:
            n = normalize_for_match(lesson)
            if any(a in n for a in aliases):
                hit_volumes.append(f"{title}（{grade}年级/{subject}）")
                hit_lessons.append(lesson)
        if hit_lessons:
            for rec in by_ids.get(f"event-{idx}", []):
                rec["_textbook_volumes"] = list(dict.fromkeys(list(rec.get("_textbook_volumes", [])) + hit_volumes))
                rec["_textbook_lessons"] = list(dict.fromkeys(list(rec.get("_textbook_lessons", [])) + hit_lessons))
                stats.textbook_volume_mapped += 1
    for idx, item in enumerate(cfg.get("people", [])):
        aliases = [normalize_for_match(str(a)) for a in [item.get("name", "")] + list(item.get("aliases", []))]
        aliases = [a for a in aliases if len(a) >= 2]
        hit_volumes: list[str] = []
        hit_lessons: list[str] = []
        for title, grade, subject, lesson in lesson_rows:
            n = normalize_for_match(lesson)
            if any(a in n for a in aliases):
                hit_volumes.append(f"{title}（{grade}年级/{subject}）")
                hit_lessons.append(lesson)
        if hit_lessons:
            for rec in by_ids.get(f"person-{idx}", []):
                rec["_textbook_volumes"] = list(dict.fromkeys(list(rec.get("_textbook_volumes", [])) + hit_volumes))
                rec["_textbook_lessons"] = list(dict.fromkeys(list(rec.get("_textbook_lessons", [])) + hit_lessons))
                stats.textbook_volume_mapped += 1
    return records


def textbook_extract_config() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    base = CONFIG
    events_path = base / "textbook_extracted_events.json"
    people_path = base / "textbook_extracted_people.json"
    events = load_json(events_path) if events_path.exists() else []
    people = load_json(people_path) if people_path.exists() else []
    return (
        events if isinstance(events, list) else [],
        people if isinstance(people, list) else [],
    )


def apply_textbook_extracted(records: list[dict[str, Any]], stats: Stats) -> list[dict[str, Any]]:
    events, people = textbook_extract_config()
    if not events and not people:
        return records
    by_day: dict[tuple[int, int, int], list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        by_day[(rec["year"], rec["month"], rec["day"])].append(rec)
    for idx, item in enumerate(events):
        date_s = str(item.get("date", ""))
        m = re.fullmatch(r"(-?\d{1,6})-(\d{1,2})-(\d{1,2})", date_s)
        if not m:
            continue
        y, mo, da = map(int, m.groups())
        text = clean_text(item.get("text", ""))
        if len(text) < 8:
            continue
        candidates = [
            rec for rec in by_day.get((y, mo, da), [])
            if rec["type"] == "event" and official_similar(rec["event"], text)
        ]
        if candidates:
            for rec in candidates:
                _textbook_tag(
                    rec,
                    priority=125,
                    levels=[str(item.get("level", ""))] if item.get("level") else [],
                    subjects=[str(item.get("subject", ""))] if item.get("subject") else [],
                    must=True,
                    ident=f"extract-event-{idx}",
                )
            stats.textbook_extract_event_matched += 1
            continue
        rec = make_record(
            source_key="textbook_extract",
            year=y,
            month=mo,
            day=da,
            typ="event",
            text=text,
            url=str(item.get("url") or zh_day_url(mo, da)),
            flags=[],
        )
        _textbook_tag(
            rec,
            priority=125,
            levels=[str(item.get("level", ""))] if item.get("level") else [],
            subjects=[str(item.get("subject", ""))] if item.get("subject") else [],
            must=True,
            ident=f"extract-event-{idx}",
        )
        rec["note"] = f"教材正文抽取：{item.get('subject', '')} {item.get('file', '')}"
        records.append(rec)
        by_day[(y, mo, da)].append(rec)
        stats.textbook_extract_event_added += 1

    for idx, item in enumerate(people):
        date_s = str(item.get("date", ""))
        m = re.fullmatch(r"(-?\d{1,6})-(\d{1,2})-(\d{1,2})", date_s)
        if not m:
            continue
        y, mo, da = map(int, m.groups())
        typ = str(item.get("type", ""))
        if typ not in {"birth", "death"}:
            continue
        name = str(item.get("name", "")).strip()
        if len(name) < 2:
            continue
        candidates = [
            rec for rec in by_day.get((y, mo, da), [])
            if rec["type"] == typ and name in rec["event"][:60]
        ]
        if candidates:
            for rec in candidates:
                _textbook_tag(
                    rec,
                    priority=90,
                    levels=[str(item.get("level", ""))] if item.get("level") else [],
                    subjects=[str(item.get("subject", ""))] if item.get("subject") else [],
                    must=True,
                    ident=f"extract-person-{idx}",
                )
            stats.textbook_extract_people_matched += 1
            continue
        rec = make_record(
            source_key="textbook_extract",
            year=y,
            month=mo,
            day=da,
            typ=typ,
            text=f"{name}{'出生' if typ == 'birth' else '逝世'}",
            url=str(item.get("url") or zh_day_url(mo, da)),
            flags=[],
        )
        _textbook_tag(
            rec,
            priority=90,
            levels=[str(item.get("level", ""))] if item.get("level") else [],
            subjects=[str(item.get("subject", ""))] if item.get("subject") else [],
            must=True,
            ident=f"extract-person-{idx}",
        )
        rec["note"] = f"教材正文抽取：{item.get('subject', '')} {item.get('file', '')}"
        records.append(rec)
        by_day[(y, mo, da)].append(rec)
        stats.textbook_extract_people_added += 1
    return records


def tag_region_era(records: list[dict[str, Any]]) -> None:
    for rec in records:
        text = rec["event"]
        if 1840 <= rec["year"] <= 2026 and (rec.get("_china_modern") or is_china_event(text)):
            rec["region"] = "CN"
            rec["era"] = "近代" if rec["year"] < 1949 else "现代"
        else:
            rec["region"] = ""
            rec["era"] = ""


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
    elif rec.get("_china_priority"):
        total = int(rec["_china_priority"]) + family + links + recommend
        detail = f"china_modern={rec['_china_priority']};family=+{family};links=+{links};recommend=+{recommend};total={total}"
    elif rec.get("_official_priority"):
        total = int(rec["_official_priority"]) + family + links + recommend
        detail = f"official={rec['_official_priority']};family=+{family};links=+{links};recommend=+{recommend};total={total}"
    elif rec.get("_wikimedia_priority"):
        total = int(rec["_wikimedia_priority"]) + family + links + recommend
        detail = f"wikimedia_selected={rec['_wikimedia_priority']};family=+{family};links=+{links};recommend=+{recommend};total={total}"
    elif rec.get("_textbook_priority"):
        total = int(rec["_textbook_priority"]) + family + links + recommend
        detail = f"textbook={rec['_textbook_priority']};family=+{family};links=+{links};recommend=+{recommend};total={total}"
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
    tag_region_era(records)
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
        rec["china_modern"] = bool(rec.get("_china_modern"))
        rec["official_chronology"] = bool(rec.get("_official"))
        rec["wikimedia_selected"] = bool(rec.get("_wikimedia_selected"))
        rec["textbook"] = bool(rec.get("_textbook"))
        rec["textbook_levels"] = "|".join(rec.get("_textbook_levels", []))
        rec["textbook_subjects"] = "|".join(rec.get("_textbook_subjects", []))
        rec["textbook_must"] = bool(rec.get("_textbook_must"))
        rec["textbook_ids"] = "|".join(rec.get("_textbook_ids", []))
        rec["textbook_volumes"] = "|".join(rec.get("_textbook_volumes", []))
        rec["textbook_lessons"] = "|".join(rec.get("_textbook_lessons", []))
        rec["note"] = rec.get("note", "")
        # 清理内部字段
        for key in (
            "_source_key",
            "_priority",
            "_link_count",
            "_recommend",
            "_norm",
            "_tokens",
            "_seed_priority",
            "_china_priority",
            "_official_priority",
            "_official",
            "_wikimedia_priority",
            "_wikimedia_selected",
            "_textbook",
            "_textbook_priority",
            "_textbook_levels",
            "_textbook_subjects",
            "_textbook_must",
            "_textbook_ids",
            "_textbook_volumes",
            "_textbook_lessons",
            "_china_modern",
            "families",
            "date_key",
        ):
            rec.pop(key, None)
        rec["source"] = str(rec["source"])
        cleaned.append(rec)
    cleaned.sort(key=lambda r: (r["year"], r["month"], r["day"], -r["score"], TYPE_RANK.get(r["type"], 9), r["event"]))
    return cleaned


def write_outputs(records: list[dict[str, Any]], stats: Stats) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    # CSV
    fields = [
        "date_full",
        "year",
        "month",
        "day",
        "event",
        "type",
        "score",
        "sources",
        "source",
        "url",
        "score_detail",
        "flags",
        "seed",
        "region",
        "era",
        "china_modern",
        "official_chronology",
        "wikimedia_selected",
        "textbook",
        "textbook_levels",
        "textbook_subjects",
        "textbook_must",
        "textbook_ids",
        "textbook_volumes",
        "textbook_lessons",
        "note",
    ]
    csv_path = OUT / "timeline.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for rec in records:
            writer.writerow(rec)
    # JSON
    # 15 万条记录用紧凑 JSON，避免 100 MB 单文件限制；CSV 仍可读。
    (OUT / "timeline.json").write_text(
        json.dumps(records, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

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
            (BY_DAY / f"{key}.json").write_text(
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                encoding="utf-8",
            )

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
        "china_modern_added": stats.china_modern_added,
        "china_modern_matched": stats.china_modern_matched,
        "china_modern_skipped": stats.china_modern_skipped,
        "official_added": stats.official_added,
        "official_matched": stats.official_matched,
        "official_skipped": stats.official_skipped,
        "wikimedia_selected_added": stats.wikimedia_selected_added,
        "wikimedia_selected_matched": stats.wikimedia_selected_matched,
        "wikimedia_selected_skipped": stats.wikimedia_selected_skipped,
        "textbook_event_added": stats.textbook_event_added,
        "textbook_event_matched": stats.textbook_event_matched,
        "textbook_people_matched": stats.textbook_people_matched,
        "textbook_people_added": stats.textbook_people_added,
        "textbook_people_missing": stats.textbook_people_missing,
        "textbook_volume_mapped": stats.textbook_volume_mapped,
        "textbook_extract_event_added": stats.textbook_extract_event_added,
        "textbook_extract_event_matched": stats.textbook_extract_event_matched,
        "textbook_extract_people_added": stats.textbook_extract_people_added,
        "textbook_extract_people_matched": stats.textbook_extract_people_matched,
        "year_min": min(years) if years else None,
        "year_max": max(years) if years else None,
        "bc_records": sum(1 for r in records if r["year"] < 0),
        "leap_day_records": sum(1 for r in records if r["month"] == 2 and r["day"] == 29),
        "types": dict(Counter(r["type"] for r in records)),
        "sources": dict(Counter(s for r in records for s in str(r["sources"]).split("|") if s)),
        "dates_with_events": len(grouped),
    }
    (OUT / "build_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    # 中国近现代专题导出 + 覆盖报告
    cn = [r for r in records if r.get("region") == "CN" and r["type"] == "event" and 1840 <= r["year"] <= 2026]
    cn.sort(key=lambda r: (r["year"], r["month"], r["day"], -r["score"], r["event"]))
    with (OUT / "china_modern.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for rec in cn:
            writer.writerow(rec)
    as_of = date.today()
    start = date(1840, 1, 1)
    range_days = (as_of - start).days + 1
    unique_ymd = {r["date_full"] for r in cn}
    years = Counter(r["year"] for r in cn)
    month_days = {(r["month"], r["day"]) for r in cn}
    missing_years = [y for y in range(1840, as_of.year + 1) if years[y] == 0]
    missing_month_days = [
        f"{m:02d}-{d:02d}"
        for m in range(1, 13)
        for d in range(1, calendar.monthrange(2024, m)[1] + 1)
        if (m, d) not in month_days
    ]
    by_decade = {}
    for dec in range(1840, 2030, 10):
        rows = [r for r in cn if dec <= r["year"] < dec + 10]
        by_decade[str(dec)] = {"events": len(rows), "unique_ymd": len({r["date_full"] for r in rows})}
    coverage = {
        "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
        "range": f"1840-01-01..{as_of.isoformat()}",
        "range_days": range_days,
        "event_rows": len(cn),
        "unique_ymd": len(unique_ymd),
        "coverage_pct": round(len(unique_ymd) / range_days * 100, 2),
        "curated_entries": len(china_modern_config()),
        "new_main_rows": stats.china_modern_added,
        "merged_existing_rows": stats.china_modern_matched,
        "year_coverage": f"{as_of.year - 1840 + 1 - len(missing_years)}/{as_of.year - 1840 + 1}",
        "missing_years": missing_years,
        "month_day_coverage": f"{366 - len(missing_month_days)}/366",
        "missing_month_days": missing_month_days,
        "by_decade": by_decade,
        "china_modern_sources": dict(Counter(s for r in cn for s in r["sources"].split("|") if s)),
        "official_entries": len(official_config()),
        "official_new_main_rows": stats.official_added,
        "official_merged_rows": stats.official_matched,
        "wikimedia_selected_entries": len(wikimedia_selected_config()),
        "wikimedia_selected_new_main_rows": stats.wikimedia_selected_added,
        "wikimedia_selected_merged_rows": stats.wikimedia_selected_matched,
        "textbook_entries": {
            "events": len(textbook_config().get("events", [])),
            "people": len(textbook_config().get("people", [])),
            "events_new": stats.textbook_event_added,
            "events_matched": stats.textbook_event_matched,
            "people_matched": stats.textbook_people_matched,
            "people_new": stats.textbook_people_added,
            "people_missing": stats.textbook_people_missing,
            "extract_events_new": stats.textbook_extract_event_added,
            "extract_events_matched": stats.textbook_extract_event_matched,
            "extract_people_new": stats.textbook_extract_people_added,
            "extract_people_matched": stats.textbook_extract_people_matched,
        },
        "note": "这是高质量专题口径，不承诺 1840—今天每个具体日期都有广为人知事件；详见 README。",
    }
    (OUT / "china_modern_coverage.json").write_text(json.dumps(coverage, ensure_ascii=False, indent=2), encoding="utf-8")

    # 教材常考事件/人物覆盖率
    tb_events = [r for r in records if r.get("textbook") and r["type"] == "event"]
    tb_people = [r for r in records if r.get("textbook") and r["type"] in {"birth", "death"}]
    cfg = textbook_config()
    volumes = textbook_volumes_config()
    extract_events, extract_people = textbook_extract_config()
    textbook_coverage = {
        "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
        "config_events": len(cfg.get("events", [])),
        "config_people": len(cfg.get("people", [])),
        "textbook_event_rows": len(tb_events),
        "textbook_people_rows": len(tb_people),
        "event_new": stats.textbook_event_added,
        "event_matched": stats.textbook_event_matched,
        "people_new": stats.textbook_people_added,
        "people_matched": stats.textbook_people_matched,
        "people_missing": stats.textbook_people_missing,
        "volumes": len(volumes),
        "units": sum(len(v.get("units", [])) for v in volumes),
        "lessons": sum(len(v.get("lessons", [])) for v in volumes),
        "entities_mapped_to_volumes": stats.textbook_volume_mapped,
        "extracted_events_config": len(extract_events),
        "extracted_people_config": len(extract_people),
        "extracted_events_new": stats.textbook_extract_event_added,
        "extracted_events_matched": stats.textbook_extract_event_matched,
        "extracted_people_new": stats.textbook_extract_people_added,
        "extracted_people_matched": stats.textbook_extract_people_matched,
        "levels": dict(Counter(x for r in tb_events + tb_people for x in str(r.get("textbook_levels", "")).split("|") if x)),
        "subjects": dict(Counter(x for r in tb_events + tb_people for x in str(r.get("textbook_subjects", "")).split("|") if x)),
    }
    (OUT / "textbook_coverage.json").write_text(json.dumps(textbook_coverage, ensure_ascii=False, indent=2), encoding="utf-8")

    # 506 条人工专题条目的独立清单（与主表合并后的记录不重复计数）
    curated = china_modern_config()
    if curated:
        curated_sorted = sorted(curated, key=lambda x: (x["year"], x["month"], x["day"], x["event"]))
        (OUT / "china_modern_curated.json").write_text(json.dumps(curated_sorted, ensure_ascii=False, indent=2), encoding="utf-8")
        with (OUT / "china_modern_curated.csv").open("w", encoding="utf-8-sig", newline="") as fh:
            fields2 = ["date", "year", "month", "day", "event", "aliases", "source", "url", "note"]
            writer = csv.DictWriter(fh, fieldnames=fields2, extrasaction="ignore")
            writer.writeheader()
            for item in curated_sorted:
                row = dict(item)
                row["aliases"] = "|".join(item.get("aliases", []))
                writer.writerow(row)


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
    records = apply_china_modern(records, stats)
    print(
        f"[build] china_modern added={stats.china_modern_added} "
        f"matched={stats.china_modern_matched} skipped={stats.china_modern_skipped}"
    )
    records = apply_official_chronology(records, stats)
    print(
        f"[build] official added={stats.official_added} "
        f"matched={stats.official_matched} skipped={stats.official_skipped}"
    )
    records = apply_wikimedia_selected(records, stats)
    print(
        f"[build] wikimedia_selected added={stats.wikimedia_selected_added} "
        f"matched={stats.wikimedia_selected_matched} skipped={stats.wikimedia_selected_skipped}"
    )
    records = apply_textbook(records, stats)
    print(
        f"[build] textbook events added={stats.textbook_event_added} "
        f"matched={stats.textbook_event_matched} people_matched={stats.textbook_people_matched} "
        f"people_missing={stats.textbook_people_missing}"
    )
    records = apply_textbook_volumes(records, stats)
    print(f"[build] textbook volume mappings={stats.textbook_volume_mapped}")
    records = apply_textbook_extracted(records, stats)
    print(
        f"[build] textbook extract events +{stats.textbook_extract_event_added}"
        f"/{stats.textbook_extract_event_matched} people +{stats.textbook_extract_people_added}"
        f"/{stats.textbook_extract_people_matched}"
    )
    cfg = load_scoring()
    records = finalize(records, cfg, stats)
    write_outputs(records, stats)
    print(f"[build] wrote {OUT / 'timeline.csv'} ({len(records)} rows)")
    print(f"[build] dropped={dict(stats.dropped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
