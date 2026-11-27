#!/usr/bin/env python3
"""02_패턴프로필.md 구조 검사 (PRD AC2·AC3, F2.2~F2.5).

검사 항목:
  AC2  유형 2~3개. 유형마다 정의·슬롯(P1)·대표 수사(P2)·예화·인용(P3)·신학적 움직임(P4)·해당 장이 있고,
       P2·P3·P4 줄에 근거 장 번호가 있음. 슬롯은 → 로 구분된 2개 이상.
  AC3  01_목차.md 의 '대상' 장이 장별 배정표에 정확히 한 번씩 나오고, 배정 유형이 정의된 유형임.
       유형별 '해당 장' 목록과 배정표가 일치함.
  기타 관찰노트가 대상 장마다 있음. 용어집 표가 있고 1행 이상.

사용법: check_profile.py <작업폴더>      종료 코드 0 = 통과, 1 = 실패, 2 = 파일 없음
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

FIELDS = {
    "정의": r"정의",
    "P1": r"슬롯\s*\(P1\)",
    "P2": r"대표 수사\s*\(P2\)",
    "P3": r"예화·인용\s*\(P3\)",
    "P4": r"신학적 움직임\s*\(P4\)",
    "해당 장": r"해당 장",
}
NEEDS_CHAPTER_REF = ("P2", "P3", "P4")
CH_REF_RE = re.compile(r"\d+\s*(?:[·,~\-]\s*\d+\s*)*장|\(\s*\d+(?:\s*[·,]\s*\d+)*\s*장?\s*\)")


def parse_chapters_list(s: str) -> list[int]:
    return [int(x) for x in re.findall(r"\d+", s)]


def table_rows(section: str) -> list[list[str]]:
    rows = []
    for line in section.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if set("".join(cells)) <= set("-: "):
            continue
        rows.append(cells)
    return rows[1:]  # 머리행 제외


def section(text: str, title_re: str) -> str | None:
    m = re.search(rf"^##\s*{title_re}.*?$(.*?)(?=^##\s|\Z)", text, re.M | re.S)
    return m.group(1) if m else None


def check(workdir: Path) -> list[str]:
    errs: list[str] = []
    prof = (workdir / "02_패턴프로필.md").read_text(encoding="utf-8")
    toc = (workdir / "01_목차.md").read_text(encoding="utf-8")

    targets = [int(r[0]) for r in table_rows(toc) if len(r) > 2 and r[2] == "대상"]

    # 유형 섹션
    types = re.findall(r"^##\s*유형\s*([A-Z가-힣0-9]+)\s*[:：]\s*(.+)$", prof, re.M)
    if not 2 <= len(types) <= 3:
        errs.append(f"AC2 유형 수 {len(types)}개 (2~3개여야 함)")
    type_chapters: dict[str, list[int]] = {}
    for tid, _name in types:
        body = section(prof, rf"유형\s*{re.escape(tid)}\s*[:：]") or ""
        for key, pat in FIELDS.items():
            m = re.search(rf"^-\s*{pat}\s*[:：]\s*(.+)$", body, re.M)
            if not m:
                errs.append(f"AC2 유형 {tid}: '{key}' 항목 없음")
                continue
            val = m.group(1)
            if key in NEEDS_CHAPTER_REF and not CH_REF_RE.search(val):
                errs.append(f"AC2 유형 {tid}: {key}에 근거 장 번호 없음 → {val[:40]}")
            if key == "P1" and val.count("→") < 1:
                errs.append(f"AC2 유형 {tid}: 슬롯이 '→'로 구분된 2개 이상이 아님")
            if key == "해당 장":
                type_chapters[tid] = parse_chapters_list(val)

    # 장별 배정표
    assign_sec = section(prof, r"장별 배정표")
    if assign_sec is None:
        errs.append("AC3 '장별 배정표' 섹션 없음")
        assigned: dict[int, str] = {}
    else:
        assigned = {}
        for r in table_rows(assign_sec):
            if not r or not r[0].strip().isdigit():
                continue
            ch, ty = int(r[0]), (r[2] if len(r) > 2 else "")
            if ch in assigned:
                errs.append(f"AC3 {ch}장이 배정표에 두 번 이상 나옴")
            assigned[ch] = ty
            if ty not in type_chapters:
                errs.append(f"AC3 {ch}장의 유형 '{ty}'가 정의된 유형이 아님")
        missing = sorted(set(targets) - set(assigned))
        extra = sorted(set(assigned) - set(targets))
        if missing:
            errs.append(f"AC3 배정되지 않은 대상 장: {missing}")
        if extra:
            errs.append(f"AC3 대상이 아닌 장이 배정됨: {extra}")
        for tid, chs in type_chapters.items():
            from_table = sorted(c for c, t in assigned.items() if t == tid)
            if sorted(chs) != from_table:
                errs.append(f"AC3 유형 {tid} '해당 장' {sorted(chs)} ≠ 배정표 {from_table}")

    # 관찰 노트
    notes_dir = workdir / "02a_관찰노트"
    have = {int(p.name[:2]) for p in notes_dir.glob("*.md") if p.name[:2].isdigit()} if notes_dir.exists() else set()
    if missing_notes := sorted(set(targets) - have):
        errs.append(f"F2.1 관찰 노트 없는 장: {missing_notes}")
    for p in sorted(notes_dir.glob("*.md")) if notes_dir.exists() else []:
        t = p.read_text(encoding="utf-8")
        for k in ("P1", "P2", "P3", "P4"):
            if not re.search(rf"^##\s*{k}\b", t, re.M):
                errs.append(f"F2.1 {p.name}: '## {k}' 섹션 없음")

    # 용어집
    glos = section(prof, r"용어집")
    if glos is None or not table_rows(glos):
        errs.append("F2.5 용어집 표가 없거나 비어 있음")

    return errs


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__)
        return 2
    wd = Path(argv[0])
    try:
        errs = check(wd)
    except OSError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2
    for e in errs:
        print("✗", e)
    print("통과: AC2·AC3 구조 검사" if not errs else f"\n실패 {len(errs)}건")
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main())
