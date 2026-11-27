#!/usr/bin/env python3
"""<코퍼스>/00_설교자공통패턴.md 구조 검사.

검사 항목:
  - 공통 유형(## 공통 유형 K<n>: …) 3~5개. 유형마다 정의·슬롯(P1)·대표 수사(P2)·예화·인용(P3)·신학적 움직임(P4)·책 유형 줄이 있음
  - P2·P3·P4 줄에 '책약칭 + 장' 근거가 있음 (예: PG 3·4장)
  - 공통 유형마다 서로 다른 책 2권 이상의 책 유형이 묶임
  - 승인된 책(00_진행상황.md 패턴승인: 예)의 02_패턴프로필.md 유형이 모두 대응표에 정확히 한 번 나옴
  - 근거 책 표와 통합 용어집 표가 있음

사용법: check_corpus.py <코퍼스폴더>    종료 코드 0 = 통과, 1 = 실패, 2 = 파일 없음
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_profile import section, table_rows  # noqa: E402

FILE = "00_설교자공통패턴.md"
FIELDS = {"정의": r"정의", "P1": r"슬롯\s*\(P1\)", "P2": r"대표 수사\s*\(P2\)", "P3": r"예화·인용\s*\(P3\)",
          "P4": r"신학적 움직임\s*\(P4\)", "책 유형": r"책 유형"}
REF_RE = re.compile(r"\b[A-Z]{2,4}\s*\d+(?:\s*[·,~\-]\s*\d+)*\s*장")
BOOKTYPE_RE = re.compile(r"\b([A-Z]{2,4})-([A-Z]|\d+)\b")  # 단일 설교 책은 FSF-1처럼 숫자


def approved_book_types(corpus: Path, abbrev: dict[str, str]) -> set[str]:
    """승인된 책 폴더의 프로필 유형을 '약칭-유형' 집합으로 돌려준다. abbrev: 폴더명→약칭."""
    out = set()
    for folder, ab in abbrev.items():
        prog = corpus / folder / "00_진행상황.md"
        prof = corpus / folder / "02_패턴프로필.md"
        if not prog.exists() or "패턴승인: 예" not in prog.read_text(encoding="utf-8") or not prof.exists():
            continue
        for tid in re.findall(r"^##\s*유형\s*([A-Z])\s*[:：]", prof.read_text(encoding="utf-8"), re.M):
            out.add(f"{ab}-{tid}")
    return out


def check(corpus: Path, abbrev: dict[str, str] | None = None) -> list[str]:
    errs: list[str] = []
    text = (corpus / FILE).read_text(encoding="utf-8")

    types = re.findall(r"^##\s*공통 유형\s*(K\d+)\s*[:：]\s*(.+)$", text, re.M)
    if not 3 <= len(types) <= 5:
        errs.append(f"공통 유형 수 {len(types)}개 (3~5개여야 함)")
    for kid, _ in types:
        body = section(text, rf"공통 유형\s*{kid}\s*[:：]") or ""
        for key, pat in FIELDS.items():
            m = re.search(rf"^-\s*{pat}\s*[:：]\s*(.+)$", body, re.M)
            if not m:
                errs.append(f"{kid}: '{key}' 항목 없음")
                continue
            val = m.group(1)
            if key in ("P2", "P3", "P4") and not REF_RE.search(val):
                errs.append(f"{kid}: {key}에 '책약칭 장' 근거 없음 → {val[:40]}")
            if key == "책 유형":
                books = {b for b, _t in BOOKTYPE_RE.findall(val)}
                if len(books) < 2:
                    errs.append(f"{kid}: 서로 다른 책 2권 이상이 묶이지 않음 ({val.strip()})")

    books_sec = section(text, r"근거 책")
    if not books_sec or not table_rows(books_sec):
        errs.append("'근거 책' 표가 없거나 비어 있음")
    glos = section(text, r"통합 용어집")
    if not glos or not table_rows(glos):
        errs.append("'통합 용어집' 표가 없거나 비어 있음")

    map_sec = section(text, r"책 유형 대응표")
    if not map_sec:
        errs.append("'책 유형 대응표' 섹션 없음")
    else:
        seen: dict[str, int] = {}
        kids = {k for k, _ in types}
        for r in table_rows(map_sec):
            bt = r[0].strip()
            seen[bt] = seen.get(bt, 0) + 1
            target = r[1].strip() if len(r) > 1 else ""
            if target not in kids and not target.startswith("독립"):
                errs.append(f"대응표 {bt}: 공통 유형 '{target}'이 정의되지 않음")
        for bt, n in seen.items():
            if n > 1:
                errs.append(f"대응표 {bt}가 {n}번 나옴")
        if abbrev:
            missing = sorted(approved_book_types(corpus, abbrev) - set(seen))
            if missing:
                errs.append(f"대응표에 없는 승인된 책 유형: {missing}")
    return errs


def read_abbrev(corpus: Path) -> dict[str, str]:
    """근거 책 표의 약칭과 책 제목을 코퍼스 하위 폴더의 00_진행상황.md 책 제목과 맞춰 폴더→약칭을 만든다."""
    text = (corpus / FILE).read_text(encoding="utf-8")
    sec = section(text, r"근거 책") or ""
    rows = [(r[0].strip(), r[1].strip()) for r in table_rows(sec) if len(r) > 1]
    out = {}
    for prog in corpus.glob("*/00_진행상황.md"):
        m = re.search(r"^책:\s*(.+)$", prog.read_text(encoding="utf-8"), re.M)
        if not m:
            continue
        title = re.sub(r"\s*\(.*\)$", "", m.group(1)).strip().lower()
        for ab, book in rows:
            if re.sub(r"\s*\(.*\)$", "", book).strip().lower() == title:
                out[prog.parent.name] = ab
    return out


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__)
        return 2
    corpus = Path(argv[0])
    try:
        errs = check(corpus, read_abbrev(corpus))
    except OSError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2
    for e in errs:
        print("✗", e)
    print("통과: 공통 패턴 구조 검사" if not errs else f"\n실패 {len(errs)}건")
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main())
