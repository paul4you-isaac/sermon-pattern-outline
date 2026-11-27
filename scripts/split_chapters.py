#!/usr/bin/env python3
"""설교집 md를 설교(장) 단위로 나눈다 (PRD F1.3·F1.4).

자동 감지 신호 (OCR md의 불규칙한 헤딩에 대비해 여러 신호를 함께 씀):
  1. 제사(題詞) 줄: 짧은 줄이 “…” 인용으로 시작하고 뒤에 성경 장·절 참조가 옴
     예) “내가 여러 해 아버지를 섬겨” 누가 복음 15장 29절
  2. 번호 헤딩: '## 1.' '### 2.' 처럼 번호만 있는 헤딩
     (제사 줄 뒤 8줄 안에 번호 헤딩이 있으면 같은 장의 시작으로 합침)
  3. 끝 표지: '감사의 말', '주', 'Notes' 헤딩 또는 각주 목록 시작

자동 감지가 틀리면 --boundaries 로 경계를 직접 준다. 첫 실행이 만든
<작업폴더>/boundaries.json 을 고쳐서 다시 넘기면 된다.

사용법:
    python3 split_chapters.py <책.md> <작업폴더> [--boundaries boundaries.json] [--end-line N]

출력: <작업폴더>/source/NN_<제목>.md, 01_목차.md, boundaries.json
표준 라이브러리만 사용.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

EPIGRAPH_RE = re.compile(
    r"^(?:[■□▪●◆\-\*]\s*)?[“\"]([^”\"]{1,60})[”\"]\s*"
    r"(?P<ref>[가-힣]{1,6}\s?[가-힣]{0,4}\s?\d+\s?장(?:\s?\d+(?:[-~,]\d+)?\s?절)?)"
    r"(?P<tail>.*)$"
)
NUM_HEADING_RE = re.compile(r"^#{1,6}\s*(\d{1,2})\.?\s*$")
END_HEADING_RE = re.compile(r"^#{1,6}\s*(감사의\s*말|주|미주|참고\s*문헌|notes?|acknowledg\w*)\s*$", re.I)
NOTE_START_RE = re.compile(r"^1\.\s+.{0,200}(\d{4}\)|쪽\.?|p\.\s?\d)")
IMAGE_RE = re.compile(r"^!\[.*\]\(.*\)\s*$")
EPIGRAPH_MAX_LEN = 160
MERGE_WINDOW = 8


def detect_running_headers(lines: list[str]) -> set[str]:
    """3번 이상 반복되는 헤딩은 쪽 머리글로 보고 지운다."""
    heads = Counter(l.strip() for l in lines if l.startswith("#"))
    return {h for h, n in heads.items() if n >= 3}


def detect_starts(lines: list[str]) -> list[dict]:
    starts: list[dict] = []
    running = detect_running_headers(lines)
    for i, line in enumerate(lines):
        s = line.strip()
        if len(s) <= EPIGRAPH_MAX_LEN and (m := EPIGRAPH_RE.match(s)):
            starts.append({"line": i + 1, "signal": "epigraph", "ref": m.group("ref").strip(),
                           "theme": m.group("tail").strip()})

    def only_filler_between(a: int, b: int) -> bool:
        """a줄과 b줄(1-based) 사이에 빈 줄·그림·머리글만 있는가."""
        return all(not l.strip() or IMAGE_RE.match(l.strip()) or l.strip() in running for l in lines[a:b - 1])

    for i, line in enumerate(lines):
        if (m := NUM_HEADING_RE.match(line.strip())):
            n = i + 1
            owner = next((st for st in starts if st["signal"] == "epigraph"
                          and 0 < n - st["line"] <= MERGE_WINDOW and only_filler_between(st["line"], n)), None)
            if owner:
                owner["number"] = int(m.group(1))
            else:
                starts.append({"line": n, "signal": "number-heading", "number": int(m.group(1)), "ref": "", "theme": ""})
    starts.sort(key=lambda d: d["line"])
    return starts


def detect_end(lines: list[str], after: int) -> int:
    for i in range(after, len(lines)):
        s = lines[i].strip()
        if END_HEADING_RE.match(s) or NOTE_START_RE.match(s):
            return i  # 끝 표지 바로 앞 줄까지가 마지막 장 (1-based 로는 i)
    return len(lines)


def guess_title(lines: list[str], start: int, end: int, running: set[str]) -> str:
    """장 첫 본문 줄에서 제목을 추정한다. 번호 헤딩·그림·머리글·제사 줄은 건너뜀."""
    for i in range(start, min(end, start + 12)):
        s = lines[i].strip()
        if not s or IMAGE_RE.match(s) or s in running or NUM_HEADING_RE.match(s) or EPIGRAPH_RE.match(s):
            continue
        s = re.sub(r"^#+\s*", "", s)
        return s[:30].strip()
    return "제목없음"


def safe_name(title: str) -> str:
    return re.sub(r"[^\w가-힣]+", "_", title).strip("_")[:24] or "장"


def clean_body(chunk: list[str], running: set[str]) -> str:
    kept = [l for l in chunk if not IMAGE_RE.match(l.strip()) and l.strip() not in running]
    text = "\n".join(kept)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


NON_SERMON_RE = re.compile(
    r"title page|copyright|dedicat|contents|epilogue|afterword|acknowledg|^notes?$|endnotes|about the author|index|bibliography|"
    r"also by|praise|epigraph|introduction|preface|foreword|prologue|further reading|appendix|discussion|"
    r"glossary|cover|머리말|서문|들어가는 말|감사의 말|차례|목차|^주$|미주|부록|참고 문헌|저자 소개",
    re.I,
)


def build_boundaries_h2(lines: list[str]) -> dict:
    """epub_to_md.py 출력처럼 '## ' 가 장 제목인 md를 나눈다. 비설교 항목은 include=False."""
    starts = [i + 1 for i, l in enumerate(lines) if l.startswith("## ")]
    if not starts:
        raise ValueError("'## ' 장 제목이 없음")
    chapters = [{"no": 0, "title": "앞부분", "start": 1, "end": starts[0] - 1, "include": False}] if starts[0] > 1 else []
    no = 0
    for k, s in enumerate(starts):
        e = starts[k + 1] - 1 if k + 1 < len(starts) else len(lines)
        title = lines[s - 1][3:].strip()
        include = not NON_SERMON_RE.search(title)
        if include:
            no += 1
        chapters.append({"no": no if include else 90 + k, "title": title, "start": s, "end": e,
                         "signal": "h2", "include": include})
    return {"total_lines": len(lines), "chapters": chapters}


def build_boundaries(lines: list[str], end_line: int | None) -> dict:
    starts = detect_starts(lines)
    if not starts:
        raise ValueError("장 시작 신호를 찾지 못함. --boundaries 로 경계를 직접 주어야 함")
    running = detect_running_headers(lines)
    end = end_line if end_line else detect_end(lines, starts[-1]["line"])
    chapters = []
    for k, st in enumerate(starts):
        s = st["line"]
        e = starts[k + 1]["line"] - 1 if k + 1 < len(starts) else end
        chapters.append({
            "no": k + 1,
            "title": guess_title(lines, s - 1, e, running),
            "start": s,
            "end": e,
            "signal": st["signal"] + ("+number" if "number" in st and st["signal"] == "epigraph" else ""),
            "ref": st.get("ref", ""),
            "theme": st.get("theme", ""),
            "include": True,
        })
    front = {"no": 0, "title": "앞부분", "start": 1, "end": starts[0]["line"] - 1, "include": False}
    back = {"no": 99, "title": "뒷부분", "start": end + 1, "end": len(lines), "include": False}
    return {"total_lines": len(lines), "chapters": [front] + chapters + ([back] if end < len(lines) else [])}


def write_outputs(lines: list[str], bounds: dict, workdir: Path, book_title: str) -> list[dict]:
    running = detect_running_headers(lines)
    src = workdir / "source"
    src.mkdir(parents=True, exist_ok=True)
    rows = []
    for ch in bounds["chapters"]:
        chunk = lines[ch["start"] - 1: ch["end"]]
        body = clean_body(chunk, running)
        nn = f"{ch['no']:02d}"
        fname = f"{nn}_{safe_name(ch['title'])}.md"
        (src / fname).write_text(body, encoding="utf-8")
        rows.append({**ch, "file": f"source/{fname}", "chars": len(body)})
    (workdir / "boundaries.json").write_text(json.dumps(bounds, ensure_ascii=False, indent=2), encoding="utf-8")

    md = [f"# 목차 — 『{book_title}』", "",
          "| 장 | 제목 | 분석 대상 | 분량(자) | 원문 줄 | 감지 신호 | 원문 파일 |",
          "|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['no']:02d} | {r['title']} | {'대상' if r['include'] else '제외'} | {r['chars']:,} | "
                  f"{r['start']}–{r['end']} | {r.get('signal', '-')} | {r['file']} |")
    md += ["", "- 경계가 틀리면 `boundaries.json`의 start·end·title·include를 고친 뒤 `--boundaries`로 다시 실행함."]
    (workdir / "01_목차.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="설교집 md를 장 단위로 분할")
    ap.add_argument("book")
    ap.add_argument("workdir")
    ap.add_argument("--boundaries", help="수정한 boundaries.json")
    ap.add_argument("--end-line", type=int, help="마지막 장의 끝 줄 (자동 감지 대신)")
    ap.add_argument("--title", help="책 제목 (기본: 파일 이름)")
    ap.add_argument("--split-on", choices=["signals", "h2"], default="signals",
                    help="signals: OCR md 신호 감지 (기본) / h2: '## ' 장 제목으로 분할 (epub_to_md.py 출력)")
    args = ap.parse_args(argv)

    book = Path(args.book)
    try:
        lines = book.read_text(encoding="utf-8-sig").splitlines()
        if args.boundaries:
            bounds = json.loads(Path(args.boundaries).read_text(encoding="utf-8"))
        elif args.split_on == "h2":
            bounds = build_boundaries_h2(lines)
        else:
            bounds = build_boundaries(lines, args.end_line)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2

    rows = write_outputs(lines, bounds, Path(args.workdir), args.title or book.stem)
    targets = [r for r in rows if r["include"]]
    for r in rows:
        mark = "대상" if r["include"] else "제외"
        print(f"{r['no']:02d} [{mark}] {r['start']:>5}–{r['end']:<5} {r['chars']:>7,}자  {r['title']}")
    print(f"\n분석 대상 {len(targets)}장 · 01_목차.md, boundaries.json 저장: {args.workdir}")
    if len(targets) < 2:
        print("경고: 분석 대상이 2장 미만이라 패턴 유형을 도출할 수 없음 (F2.1a)", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
