#!/usr/bin/env python3
"""00_진행상황.md 관리 (유일한 상태 저장소, PRD F5.4) 와 패턴 승인 게이트 (F2.6, AC4, AC8).

사용법:
    progress.py init <작업폴더> --book 제목 --preacher 설교자 --input 경로
    progress.py set <작업폴더> <단계키> <상태> [--note 비고]
    progress.py approve <작업폴더>            # 패턴승인: 예
    progress.py revoke <작업폴더>             # 패턴승인: 아니오
    progress.py gate <작업폴더>               # 종료 코드 0 = 승인됨, 1 = 미승인 → STEP 3 금지
    progress.py next <작업폴더>               # 재진입 시 이어갈 단계 출력

단계키: STEP1 STEP2 GATE STEP3 STEP4 STEP5
상태: 대기 진행 완료 중단
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

FILE = "00_진행상황.md"
STEPS = [
    ("STEP1", "STEP 1 입력·분할"),
    ("STEP2", "STEP 2 패턴 분석"),
    ("GATE", "GATE 패턴 승인"),
    ("STEP3", "STEP 3 아웃라인"),
    ("STEP4", "STEP 4 STE 검사"),
    ("STEP5", "STEP 5 최종 보고"),
]
STATES = {"대기", "진행", "완료", "중단"}


def path_of(workdir: str) -> Path:
    return Path(workdir) / FILE


def read(workdir: str) -> tuple[dict, dict]:
    text = path_of(workdir).read_text(encoding="utf-8")
    fm_match = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not fm_match:
        raise ValueError(f"{FILE} 머리말(frontmatter)이 없음")
    fm = dict(line.split(": ", 1) for line in fm_match.group(1).splitlines() if ": " in line)
    rows = {}
    for key, label in STEPS:
        m = re.search(rf"^\| {re.escape(label)} \| (\S+) \| ([^|]*)\| ([^|]*)\|", text, re.M)
        rows[key] = {"state": m.group(1), "time": m.group(2).strip(), "note": m.group(3).strip()} if m else \
            {"state": "대기", "time": "", "note": ""}
    return fm, rows


def write(workdir: str, fm: dict, rows: dict) -> None:
    out = ["---"] + [f"{k}: {v}" for k, v in fm.items()] + ["---", "", "# 진행 상황", "",
                                                          "| 단계 | 상태 | 완료 시각 | 비고 |", "|---|---|---|---|"]
    for key, label in STEPS:
        r = rows[key]
        out.append(f"| {label} | {r['state']} | {r['time']} | {r['note']} |")
    path_of(workdir).write_text("\n".join(out) + "\n", encoding="utf-8")


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="00_진행상황.md 관리")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init"); p.add_argument("workdir"); p.add_argument("--book", required=True)
    p.add_argument("--preacher", default=""); p.add_argument("--input", default="")
    p = sub.add_parser("set"); p.add_argument("workdir"); p.add_argument("step", choices=[k for k, _ in STEPS])
    p.add_argument("state", choices=sorted(STATES)); p.add_argument("--note", default="")
    for name in ("approve", "revoke", "gate", "next"):
        sub.add_parser(name).add_argument("workdir")
    args = ap.parse_args(argv)

    try:
        if args.cmd == "init":
            Path(args.workdir).mkdir(parents=True, exist_ok=True)
            if path_of(args.workdir).exists():
                print(f"이미 있음: {path_of(args.workdir)} (덮어쓰지 않음)")
                return 0
            fm = {"책": args.book, "설교자": args.preacher, "입력": args.input,
                  "작업폴더": str(Path(args.workdir).resolve()), "패턴승인": "아니오"}
            write(args.workdir, fm, {k: {"state": "대기", "time": "", "note": ""} for k, _ in STEPS})
            print(f"생성: {path_of(args.workdir)}")
            return 0

        fm, rows = read(args.workdir)

        if args.cmd == "set":
            if args.step in ("STEP3", "STEP4", "STEP5") and fm.get("패턴승인") != "예" and args.state != "대기":
                print("거부: 패턴승인이 '예'가 아니므로 STEP 3 이후로 진행할 수 없음", file=sys.stderr)
                return 1
            rows[args.step] = {"state": args.state, "time": now() if args.state == "완료" else "",
                               "note": args.note or rows[args.step]["note"]}
            write(args.workdir, fm, rows)
        elif args.cmd == "approve":
            if rows["STEP2"]["state"] != "완료":
                print("거부: STEP 2 패턴 분석이 완료되지 않음", file=sys.stderr)
                return 1
            fm["패턴승인"] = "예"
            rows["GATE"] = {"state": "완료", "time": now(), "note": "사용자 승인"}
            write(args.workdir, fm, rows)
        elif args.cmd == "revoke":
            fm["패턴승인"] = "아니오"
            rows["GATE"] = {"state": "대기", "time": "", "note": "승인 취소"}
            write(args.workdir, fm, rows)
        elif args.cmd == "gate":
            ok = fm.get("패턴승인") == "예"
            print("승인됨" if ok else "미승인 — STEP 3 진행 금지")
            return 0 if ok else 1
        elif args.cmd == "next":
            # GATE는 패턴승인 값으로 판정 (AC8: STEP 2 완료 + 미승인 → GATE부터)
            for key, label in STEPS:
                done = fm.get("패턴승인") == "예" if key == "GATE" else rows[key]["state"] == "완료"
                if not done:
                    print(key)
                    return 0
            print("DONE")
        return 0
    except (OSError, ValueError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
