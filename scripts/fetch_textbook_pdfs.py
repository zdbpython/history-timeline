#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从电子课本网跳转到国家中小学智慧教育平台，下载 PDF 并提取文字层。

用法：
  python scripts/fetch_textbook_pdfs.py --subject 历史
  python scripts/fetch_textbook_pdfs.py --subject 语文 --limit 2
  python scripts/fetch_textbook_pdfs.py --subject all

输出：
  data/textbook_text/<subject>/<grade>_<semester>.txt
  data/textbook_text/manifest.json
"""
from __future__ import annotations

import argparse
import html
import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "textbook"
VOLUMES = ROOT / "config" / "textbook_volumes.json"
OUT = ROOT / "data" / "textbook_text"
DOWNLOADER = RAW / "downloader"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"

sys.path.insert(0, str(DOWNLOADER))
try:
    from jiaocai_core import SmartEduClient  # type: ignore
except Exception:
    SmartEduClient = None


def fetch(url: str, timeout: int = 45) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def decode_dzkbw(s: str) -> str:
    n = len(s)
    half = n // 2
    s = s[n - half :] + s[: n - half]
    m = 3 + n % 4
    out = ""
    fac = n * 7
    for i in range(1, n + 1):
        out += chr(ord(s[i - 1 : i]) + fac % m + m // 2)
        fac = ord(out[i - 1 : i])
    return out


def resolve_detail(vol: dict) -> tuple[str, str] | None:
    """返回 (detail_url, content_id)。"""
    path = vol.get("path", "")
    slug = re.sub(r"[^0-9a-zA-Z]+", "_", path.strip("/"))[-90:]
    page = RAW / "books" / f"{slug}.html"
    if not page.exists():
        return None
    raw = page.read_bytes().decode("gb18030", "ignore")
    # 取该册页面里第一个“课/单元”链接，跳到 lesson 页，再解析 gourl
    book_prefix = path.rstrip("/") + "/"
    hrefs = [html.unescape(x) for x in re.findall(r'href="([^"]+)"', raw, re.I)]
    lesson = next((h for h in hrefs if h.startswith(book_prefix) and re.search(r"/\d+\.htm$", h)), None)
    if not lesson:
        return None
    lesson_url = "http://www.dzkbw.com" + lesson
    try:
        page2 = fetch(lesson_url, 45).decode("gb18030", "ignore")
    except Exception:
        return None
    m = re.search(r'<a id="gourl" href="([^"]+)"', page2)
    if not m:
        return None
    go = html.unescape(m.group(1))
    qs = urllib.parse.parse_qs(urllib.parse.urlparse(go).query)
    encoded = qs.get("url", [""])[0]
    if not encoded:
        return None
    detail = decode_dzkbw(encoded)
    qs2 = urllib.parse.parse_qs(urllib.parse.urlparse(detail).query)
    content_id = qs2.get("contentId", [""])[0]
    return (detail, content_id) if content_id else None


def extract_text(pdf: Path, txt: Path) -> tuple[int, int]:
    import fitz  # PyMuPDF

    doc = fitz.open(str(pdf))
    parts = []
    for page in doc:
        parts.append(page.get_text("text"))
    text = "\n".join(parts)
    txt.write_text(text, encoding="utf-8")
    return doc.page_count, len(text)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--subject", default="all")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    volumes = json.loads(VOLUMES.read_text(encoding="utf-8"))
    manifest_tag = args.subject if args.subject != "all" else "all"
    if args.subject != "all":
        volumes = [v for v in volumes if v.get("subject") == args.subject]
    if args.limit:
        volumes = volumes[: args.limit]
    if SmartEduClient is None:
        print("缺少下载器 jiaocai_core.py / requests", file=sys.stderr)
        return 1
    manifest_path = OUT / f"manifest-{manifest_tag}.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    for i, vol in enumerate(volumes, 1):
        subject_dir = OUT / str(vol["subject"])
        subject_dir.mkdir(parents=True, exist_ok=True)
        stem = f"{vol['grade']:02d}_{vol['semester']}"
        txt = subject_dir / f"{stem}.txt"
        pdf = subject_dir / f"{stem}.pdf"
        if txt.exists() and not args.force and txt.stat().st_size > 1000:
            print(f"[{i}/{len(volumes)}] skip {vol['title']}", flush=True)
            continue
        resolved = resolve_detail(vol)
        if not resolved:
            print(f"[{i}/{len(volumes)}] no detail {vol['title']}", file=sys.stderr)
            continue
        detail, cid = resolved
        try:
            with SmartEduClient() as client:
                res = client.resolve(detail)
                resources = [r for r in res.resources if r.file_format.lower() == "pdf"]
                if not resources:
                    raise RuntimeError("no pdf resource")
                resource = resources[0]
                url = resource.urls[0]
                resp = client.get(url)
                if resp.status_code != 200 or not resp.content.startswith(b"%PDF"):
                    raise RuntimeError(f"bad pdf HTTP {resp.status_code}")
                pdf.write_bytes(resp.content)
        except Exception as exc:
            print(f"[{i}/{len(volumes)}] download FAILED {vol['title']}: {exc}", file=sys.stderr)
            if pdf.exists():
                pdf.unlink()
            continue
        try:
            pages, chars = extract_text(pdf, txt)
        except Exception as exc:
            print(f"[{i}/{len(volumes)}] extract FAILED: {exc}", file=sys.stderr)
            continue
        manifest[cid] = {
            "title": vol["title"],
            "subject": vol["subject"],
            "grade": vol["grade"],
            "semester": vol["semester"],
            "content_id": cid,
            "pdf": str(pdf.relative_to(ROOT)),
            "txt": str(txt.relative_to(ROOT)),
            "pages": pages,
            "chars": chars,
        }
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[{i}/{len(volumes)}] OK {vol['title']} pages={pages} chars={chars}", flush=True)
        time.sleep(0.3)
    print(f"done volumes={len(volumes)} text_dir={OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
