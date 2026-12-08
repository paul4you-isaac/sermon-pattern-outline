#!/usr/bin/env python3
"""작업 폴더의 패턴 프로필과 03_아웃라인을 묶어 HTML 아웃라인 뷰어를 만든다.

사용법:
    python3 build_viewer.py <작업폴더> --title "탕부 하나님 설교 아웃라인" \
        [--eyebrow "Tim Keller · The Prodigal God · 설교 패턴 아웃라인"] [--source-note "원문은 영어판 EPUB."] [--out outline_viewer.html]

출력: <작업폴더>/outline_viewer.html (기본). 템플릿: <플러그인>/templates/outline_viewer.html
표준 라이브러리만 사용.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_profile import section  # noqa: E402

TEMPLATE = HERE.parent / "templates" / "outline_viewer.html"
TAG_RE = re.compile(r"\[(구조|수사|예화|인용|신학|변형)(?:\s*:\s*([^\]]*))?\]")
ITEM_RE = re.compile(r"^(\s*)(\d+\.|[가-하]\.|\d+\)|-)\s*(.*)$")
ITEM_LVL = {".": 2, ")": 3, "-": 4}  # 1. → 2단계, 가. 와 1) → 3단계, - → 4단계 (논증 스타일)


def collect(wd: Path) -> dict:
    prof = (wd / "02_패턴프로필.md").read_text(encoding="utf-8")
    types = []
    for tid, name in re.findall(r"^##\s*유형\s*([A-Z])\s*[:：]\s*(.+)$", prof, re.M):
        body = section(prof, rf"유형\s*{tid}\s*[:：]") or ""

        def get(key: str) -> str:
            m = re.search(rf"^-\s*{key}\s*[:：]\s*(.+)$", body, re.M)
            return m.group(1).strip() if m else ""

        types.append({"id": tid, "name": name.strip(), "def": get("정의"),
                      "slots": [s.strip() for s in get(r"슬롯\s*\(P1\)").split("→") if s.strip()],
                      "chapters": get("해당 장")})
    m = re.search(r"^-\s*책 전체 흐름\s*[:：]\s*(.+)$", prof, re.M)
    chapters = []
    for f in sorted((wd / "03_아웃라인").glob("*.md")):
        ch = {"title": "", "meta": {}, "slots": []}
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.startswith("# "):
                ch["title"] = line[2:].strip()
                continue
            mm = re.match(r"^-\s*(본문|배정 유형|공통 유형|스타일|요지)\s*:\s*(.+)$", line)
            if mm and not ch["slots"]:
                ch["meta"][mm.group(1)] = mm.group(2).strip()
                continue
            tags = [{"k": k, "v": (v or "").strip()} for k, v in TAG_RE.findall(line)]
            if line.startswith("## "):
                ch["slots"].append({"text": TAG_RE.sub("", line[3:]).strip(),
                                    "tags": [t for t in tags if t["k"] != "구조"], "items": []})
                continue
            mi = ITEM_RE.match(line)
            if mi and ch["slots"]:
                ch["slots"][-1]["items"].append({"lvl": 3 if mi.group(2)[0] in "가나다라마바사아자차카타파하" else ITEM_LVL[mi.group(2)[-1]],
                                                 "mark": mi.group(2),
                                                 "text": TAG_RE.sub("", mi.group(3)).strip(), "tags": tags})
        chapters.append(ch)
    return {"types": types, "flow": m.group(1).strip() if m else "", "chapters": chapters}


def to_standalone(html: str) -> str:
    """Artifact용 조각을 완전한 HTML 문서로 감싼다. 외부 글꼴 연결과 Artifact 전용 메타는 뺀다."""
    html = re.sub(r'<link rel="(?:preconnect|stylesheet)" href="https://fonts\.[^"]*"[^>]*>\n?', "", html)
    html = re.sub(r'<meta name="claude:[^"]*"[^>]*>\n?', "", html)
    title_m = re.search(r"<title>.*?</title>", html, re.S)
    style_m = re.search(r"<style>.*?</style>", html, re.S)
    head = title_m.group(0) + "\n" + style_m.group(0)
    body = html.replace(title_m.group(0), "", 1).replace(style_m.group(0), "", 1).strip()
    return ("<!doctype html>\n<html lang=\"ko\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1, viewport-fit=cover\">\n"
            f"{head}\n</head>\n<body>\n{body}\n</body>\n</html>\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="아웃라인 뷰어 HTML 생성")
    ap.add_argument("workdir")
    ap.add_argument("--title", required=True)
    ap.add_argument("--eyebrow", default="설교 패턴 아웃라인")
    ap.add_argument("--sub", default="")
    ap.add_argument("--source-note", default="")
    ap.add_argument("--out", default="outline_viewer.html")
    ap.add_argument("--standalone", action="store_true",
                    help="브라우저에서 바로 여는 단독 HTML: 문서 구조를 갖추고 외부 글꼴 연결을 뺌 (오프라인 동작)")
    args = ap.parse_args(argv)
    wd = Path(args.workdir)
    try:
        data = collect(wd)
        tpl = TEMPLATE.read_text(encoding="utf-8")
    except OSError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2
    if not data["chapters"]:
        print("오류: 03_아웃라인에 파일이 없음", file=sys.stderr)
        return 2
    sub = args.sub or f"승인된 패턴 유형 {len(data['types'])}개를 뼈대로, {len(data['chapters'])}장의 설교를 STE 개조식으로 정리함"
    key = "outline-ch-" + re.sub(r"[^a-z0-9]+", "-", wd.resolve().name.lower()).strip("-")
    html = (tpl.replace("__TITLE__", args.title).replace("__EYEBROW__", args.eyebrow).replace("__SUB__", sub)
            .replace("__SOURCE_NOTE__", args.source_note).replace("__STORE_KEY__", key)
            .replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/")))
    if args.standalone:
        html = to_standalone(html)
    out = wd / args.out
    out.write_text(html, encoding="utf-8")
    print(f"뷰어 생성: {out} (유형 {len(data['types'])}개, 장 {len(data['chapters'])}개)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
