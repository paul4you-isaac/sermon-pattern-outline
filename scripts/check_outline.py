#!/usr/bin/env python3
"""03_아웃라인 구조 검사 (PRD AC5·AC6).

AC5  최상위 '## ' 슬롯 제목이 배정 유형의 슬롯과 같은 순서로 일치함.
     유형 슬롯과 다른 자리(빠짐·추가·순서 바뀜)에는 [변형…] 태그가 있음.
     배정표에서 '변형 여부: 아니오'인 장은 [변형] 없이 슬롯이 완전히 일치해야 함.
AC6  모든 '## ' 슬롯 제목에 [구조] 태그가 있음.
     관찰 노트 P4에 복음 전환이 있는(‘없음’이 아닌) 장은 [신학: …] 태그가 1개 이상 있음.
기타 대상 장마다 아웃라인 파일이 있음. 머리 정보(본문·배정 유형·요지)가 있음.

사용법: check_outline.py <작업폴더>     종료 코드 0 = 통과, 1 = 실패, 2 = 파일 없음
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_profile import section, table_rows  # noqa: E402

ROMAN = "ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ"
TAG_RE = re.compile(r"\[[^\]]*\]")


def norm_slot(s: str) -> str:
    """슬롯 이름 비교용 정규화: 태그·로마 숫자·괄호 설명·콜론 뒤 설명·공백을 뺀다.
    예) '두 길 대비(인물 진단)' == '두 길 대비', '열쇠 질문: 표적 질문' == '열쇠 질문'"""
    s = TAG_RE.sub("", s)
    s = re.sub(rf"^[{ROMAN}]+\.?\s*", "", s.strip())
    s = re.sub(r"\s*[\(（][^)）]*[\)）]", "", s)
    s = re.split(r"\s*[:：]\s*", s, maxsplit=1)[0]
    return re.sub(r"\s+", "", s)


def type_slots(profile: str) -> dict[str, list[str]]:
    out = {}
    for tid in re.findall(r"^##\s*유형\s*([A-Z])\s*[:：]", profile, re.M):
        body = section(profile, rf"유형\s*{tid}\s*[:：]") or ""
        m = re.search(r"^-\s*슬롯\s*\(P1\)\s*[:：]\s*(.+)$", body, re.M)
        if m:
            out[tid] = [norm_slot(x) for x in m.group(1).split("→")]
    return out


def check(wd: Path) -> list[str]:
    errs: list[str] = []
    profile = (wd / "02_패턴프로필.md").read_text(encoding="utf-8")
    slots = type_slots(profile)
    assign = {}
    for r in table_rows(section(profile, r"장별 배정표") or ""):
        if r and r[0].strip().isdigit():
            assign[int(r[0])] = (r[2].strip(), (r[3].strip() if len(r) > 3 else "") == "예")

    out_dir = wd / "03_아웃라인"
    files = {int(p.name[:2]): p for p in out_dir.glob("*.md") if p.name[:2].isdigit()} if out_dir.exists() else {}
    notes = {int(p.name[:2]): p for p in (wd / "02a_관찰노트").glob("*.md") if p.name[:2].isdigit()}

    for ch, (tid, is_variant) in sorted(assign.items()):
        f = files.get(ch)
        if not f:
            errs.append(f"{ch:02d}장: 아웃라인 파일 없음")
            continue
        text = f.read_text(encoding="utf-8")
        head = text.split("\n## ", 1)[0]
        for key in ("본문", "배정 유형", "요지"):
            if not re.search(rf"^-\s*{key}\s*:", head, re.M):
                errs.append(f"{ch:02d}장: 머리 정보 '{key}' 없음")

        heads = [l for l in text.splitlines() if l.startswith("## ")]
        for h in heads:
            if "[구조]" not in h:
                errs.append(f"{ch:02d}장 AC6: [구조] 태그 없음 → {h[:40]}")

        expected = slots.get(tid, [])
        got = [(norm_slot(h[3:]), "[변형" in h) for h in heads]
        plain = [g for g, var in got if not var]  # 변형 표시 없는 슬롯은 유형 슬롯의 부분 순서여야 함
        it = iter(expected)
        if not all(any(p == e for e in it) for p in plain):
            errs.append(f"{ch:02d}장 AC5: [변형] 없는 슬롯이 유형 {tid} 슬롯 순서와 맞지 않음 → {[g for g, _ in got]}")
        missing = [e for e in expected if e not in [g for g, _ in got]]
        has_variant_tag = any(var for _, var in got)
        if missing and not has_variant_tag:
            errs.append(f"{ch:02d}장 AC5: 빠진 슬롯 {missing} 자리에 [변형] 표시 없음")
        if not is_variant and (missing or has_variant_tag or len(got) != len(expected)):
            errs.append(f"{ch:02d}장 AC5: 배정표상 변형 아님인데 슬롯이 유형 {tid}와 다름")
        if is_variant and not has_variant_tag:
            errs.append(f"{ch:02d}장 AC5: 배정표상 변형인데 [변형] 태그 없음")

        note = notes.get(ch)
        if note:
            p4 = section(note.read_text(encoding="utf-8"), r"P4") or ""
            first_item = next((l.strip() for l in p4.splitlines() if l.strip().startswith("-")), "")
            has_movement = bool(first_item) and not re.match(r"^-\s*없음", first_item)
            if has_movement and "[신학:" not in text:
                errs.append(f"{ch:02d}장 AC6: 관찰 노트에 신학적 움직임이 있으나 [신학] 태그 없음")
    return errs


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__)
        return 2
    try:
        errs = check(Path(argv[0]))
    except OSError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2
    for e in errs:
        print("✗", e)
    print("통과: AC5·AC6 아웃라인 구조 검사" if not errs else f"\n실패 {len(errs)}건")
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main())
