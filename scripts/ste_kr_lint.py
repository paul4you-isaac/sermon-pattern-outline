#!/usr/bin/env python3
"""STE-KR lint: 아웃라인 md 파일을 STE-KR 규칙(STE-1~8)으로 검사한다.

표준 라이브러리만 사용한다. 규칙 값은 references/ste-kr-rules.md 의
```json ste-config 블록에서 읽는다.

사용법:
    python3 ste_kr_lint.py <파일 또는 폴더>... [--rules PATH] [--glossary PATH] [--json]

종료 코드: 0 = 위반 없음, 1 = 위반 있음, 2 = 입력/설정 오류.
STE-1 후보(candidates)는 위반 수에 들어가지 않는다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

DEFAULT_RULES = Path(__file__).resolve().parent.parent / "references" / "ste-kr-rules.md"

HANGUL_BASE = 0xAC00
HANGUL_LAST = 0xD7A3
JONG_LIST = [
    "", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ", "ㄻ", "ㄼ", "ㄽ", "ㄾ",
    "ㄿ", "ㅀ", "ㅁ", "ㅂ", "ㅄ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ",
]

ROMAN = "ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩⅪⅫ"
GANADA = "가나다라마바사아자차카타파하"

SLOT_HEADING_RE = re.compile(r"^##\s+(?P<body>.*)$")
DEEP_HEADING_RE = re.compile(r"^#{3,}\s+")
L2_RE = re.compile(r"^(?P<indent>[ \t]*)\d+\.(?!\d)\s*(?P<body>.*)$")
L3_RE = re.compile(rf"^(?P<indent>[ \t]*)[{GANADA}]\.\s*(?P<body>.*)$")
L2_MAX_INDENT = 2   # 1. 은 들여쓰지 않음
L3_MAX_INDENT = 5   # 가. 는 공백 1~5칸 (권장 3칸). 6칸 이상은 4단계로 봄
# 논증 스타일: ## Ⅰ → 1. → 1) → - (1) 은 공백 1~5칸, - 는 공백 6~9칸)
ARG_L3_RE = re.compile(r"^(?P<indent>[ \t]*)\d+\)\s*(?P<body>.*)$")
ARG_L4_RE = re.compile(r"^(?P<indent>[ \t]*)-\s+(?P<body>.*)$")
ARG_L4_MIN_INDENT, ARG_L4_MAX_INDENT = 6, 9
STYLE_RE = re.compile(r"^-\s*스타일\s*[:：]\s*(?P<style>\S+)")
OTHER_LIST_RE = re.compile(r"^(?P<indent>\s*)(?:[-*+]|\(\d+\)|[①-⑳]|[a-zA-Z]\.|\d+\))\s+(?P<body>.*)$")
ROMAN_MARKER_RE = re.compile(rf"^[{ROMAN}]+\.?\s*")
TRAILING_PAREN_RE = re.compile(r"\s*[\(（][^()（）]*[\)）]\s*$")
PARTICLES = "이가을를은는의도와과로에"
TRAILING_PUNCT =" \t.,;:!?…·\"'“”‘’」』》〉"


@dataclass
class Finding:
    file: str
    line: int
    rule: str
    text: str
    detail: str
    kind: str = "violation"  # violation | candidate


@dataclass
class Config:
    max_length: int = 40
    allowed_final_jong: list[str] = field(default_factory=lambda: ["ㅁ", "ㄻ"])
    passive_forbidden: list[str] = field(default_factory=list)
    vague_forbidden: list[str] = field(default_factory=list)
    double_negation_forbidden: list[str] = field(default_factory=list)
    one_idea_candidates: list[str] = field(default_factory=list)
    tag_names: list[str] = field(default_factory=lambda: ["구조", "수사", "예화", "인용", "신학", "변형"])
    argument_evidence_max_length: int = 60


def load_config(path: Path) -> Config:
    text = path.read_text(encoding="utf-8")
    m = re.search(r"```json\s+ste-config\s*\n(.*?)```", text, re.S)
    if not m:
        raise ValueError(f"ste-config 블록을 찾을 수 없음: {path}")
    data = json.loads(m.group(1))
    cfg = Config()
    for key, value in data.items():
        if hasattr(cfg, key):
            setattr(cfg, key, value)
    return cfg


def load_glossary(path: Path) -> dict[str, str]:
    """용어집 표(| 용어 | 정의 | 사용 금지 동의어 |)에서 {금지어: 표준 용어}를 만든다."""
    text = path.read_text(encoding="utf-8")
    section = re.split(r"^##\s*용어집\s*$", text, maxsplit=1, flags=re.M)
    if len(section) < 2:
        return {}
    banned: dict[str, str] = {}
    for line in section[1].splitlines():
        if line.startswith("## "):
            break
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or cells[0] in ("용어", "") or set(cells[0]) <= set("-: "):
            continue
        for syn in re.split(r"[,，、]", cells[2]):
            syn = syn.strip()
            if syn:
                banned[syn] = cells[0]
    return banned


def strip_tags(text: str, tag_names: list[str]) -> str:
    """패턴 태그를 지운다. 태그 안의 중첩 대괄호를 깊이로 추적하고, 닫히지 않은 태그는 줄 끝까지 지운다."""
    start_re = re.compile(rf"\[(?:{'|'.join(map(re.escape, tag_names))})(?=[\s:\]])")
    out, i = [], 0
    while (m := start_re.search(text, i)):
        out.append(text[i:m.start()])
        depth, j = 0, m.start()
        while j < len(text):
            if text[j] == "[":
                depth += 1
            elif text[j] == "]":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        i = j + 1
    out.append(text[i:])
    return re.sub(r"\s{2,}", " ", "".join(out)).strip()


def final_jong(text: str) -> str | None:
    """끝 괄호·문장부호를 뗀 뒤 마지막 글자의 종성을 돌려준다. 한글이 아니면 None."""
    t = text.strip()
    while True:
        new = TRAILING_PAREN_RE.sub("", t).rstrip(TRAILING_PUNCT)
        if new == t:
            break
        t = new
    if not t:
        return None
    code = ord(t[-1])
    if not (HANGUL_BASE <= code <= HANGUL_LAST):
        return None
    return JONG_LIST[(code - HANGUL_BASE) % 28]


def lint_text(lines: list[str], cfg: Config, glossary: dict[str, str], fname: str = "<text>") -> list[Finding]:
    out: list[Finding] = []
    in_body = False
    in_code = False
    in_comment = False
    has_l2_in_slot = False
    has_l3_in_slot = False
    argument = False  # 머리 정보에 '- 스타일: 논증'이 있으면 논증 스타일로 검사

    for no, raw in enumerate(lines, start=1):
        line = raw.rstrip("\n").lstrip("﻿") if no == 1 else raw.rstrip("\n")
        stripped = line.strip()

        if stripped.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if in_comment:
            if "-->" in stripped:
                in_comment = False
            continue
        if stripped.startswith("<!--"):
            if "-->" not in stripped:
                in_comment = True
            continue
        if not stripped or stripped.startswith(">"):
            continue

        m_slot = SLOT_HEADING_RE.match(line)
        if m_slot:
            in_body = True
        if not in_body:
            if (ms := STYLE_RE.match(stripped)):
                argument = ms.group("style").startswith("논증")
            continue

        if DEEP_HEADING_RE.match(line):
            out.append(Finding(fname, no, "STE-8", stripped, "### 이하 제목은 쓸 수 없음. 슬롯 하위는 1. → 가. 목록을 씀"))
            continue

        if m_slot:
            kind = "slot"
            body = ROMAN_MARKER_RE.sub("", m_slot.group("body"))
            has_l2_in_slot = has_l3_in_slot = False
        elif (m := L2_RE.match(line)):
            kind, body = "item", m.group("body")
            has_l2_in_slot = True
            has_l3_in_slot = False
            if len(m.group("indent").expandtabs(4)) > L2_MAX_INDENT:
                out.append(Finding(fname, no, "STE-8", stripped, "1. 항목은 들여쓰지 않음 (들여 쓴 번호는 4단계로 봄)"))
        elif argument and (m := ARG_L3_RE.match(line)):
            kind, body = "item", m.group("body")
            indent = len(m.group("indent").expandtabs(4))
            has_l3_in_slot = True
            if not has_l2_in_slot:
                out.append(Finding(fname, no, "STE-8", stripped, "1) 항목 앞에 1. 항목이 없음"))
            elif indent == 0 or indent > L3_MAX_INDENT:
                out.append(Finding(fname, no, "STE-8", stripped, f"1) 항목은 공백 1~{L3_MAX_INDENT}칸 들여씀 (현재 {indent}칸)"))
        elif argument and (m := ARG_L4_RE.match(line)):
            kind, body = "evidence", m.group("body")
            indent = len(m.group("indent").expandtabs(4))
            if not has_l3_in_slot:
                out.append(Finding(fname, no, "STE-8", stripped, "- 근거 줄 앞에 1) 항목이 없음"))
            elif not ARG_L4_MIN_INDENT <= indent <= ARG_L4_MAX_INDENT:
                out.append(Finding(fname, no, "STE-8", stripped, f"- 근거 줄은 공백 {ARG_L4_MIN_INDENT}~{ARG_L4_MAX_INDENT}칸 들여씀 (현재 {indent}칸)"))
        elif argument and L3_RE.match(line):
            out.append(Finding(fname, no, "STE-8", stripped, "논증 스타일의 마커는 ## Ⅰ → 1. → 1) → - 뿐임 (가. 대신 1) 씀)"))
            kind, body = "item", L3_RE.match(line).group("body")
        elif (m := L3_RE.match(line)):
            kind, body = "item", m.group("body")
            indent = len(m.group("indent").expandtabs(4))
            if not has_l2_in_slot:
                out.append(Finding(fname, no, "STE-8", stripped, "가. 항목 앞에 1. 항목이 없음"))
            elif indent == 0 or indent > L3_MAX_INDENT:
                out.append(Finding(fname, no, "STE-8", stripped, f"가. 항목은 공백 1~{L3_MAX_INDENT}칸 들여씀 (현재 {indent}칸)"))
        elif (m := OTHER_LIST_RE.match(line)):
            out.append(Finding(fname, no, "STE-8", stripped, "허용 마커는 ## Ⅰ → 1. → 가. 뿐임 (최대 3단계)"))
            kind, body = "item", m.group("body")
        else:
            continue  # 일반 문단 줄은 검사하지 않음

        text = strip_tags(body, cfg.tag_names)
        if not text:
            continue

        # STE-2 길이 (논증 스타일의 - 근거 줄은 따로 정한 길이)
        limit = cfg.argument_evidence_max_length if kind == "evidence" else cfg.max_length
        if len(text) > limit:
            out.append(Finding(fname, no, "STE-2", text, f"{len(text)}자 (최대 {limit}자)"))

        # STE-3 명사형 종결 (목록 항목만). 논증 스타일은 반문(?으로 끝남)도 허용
        if kind in ("item", "evidence") and not (argument and text.rstrip().endswith(("?", "？"))):
            jong = final_jong(text)
            if jong not in cfg.allowed_final_jong:
                why = "마지막 글자가 한글이 아님" if jong is None else f"종성 '{jong or '없음'}'"
                out.append(Finding(fname, no, "STE-3", text, f"받침 {'/'.join(cfg.allowed_final_jong)} 명사형으로 끝나야 함 ({why})"))

        # STE-4 피동 금지 문자열
        for term in cfg.passive_forbidden:
            if term in text:
                out.append(Finding(fname, no, "STE-4", text, f"피동 표현 '{term}'"))
                break

        # STE-5 용어집 금지 동의어
        for syn, canon in glossary.items():
            tail = rf"(?=[{PARTICLES}]|[^가-힣]|$)" if len(syn) == 1 else ""
            if re.search(rf"(?<![가-힣]){re.escape(syn)}{tail}", text):
                out.append(Finding(fname, no, "STE-5", text, f"'{syn}' 대신 '{canon}'을 씀"))

        # STE-6 모호한 수식어 (앞뒤 경계)
        for term in cfg.vague_forbidden:
            if re.search(rf"(?<![가-힣]){re.escape(term)}(?![가-힣])", text):
                out.append(Finding(fname, no, "STE-6", text, f"모호한 수식어 '{term}'"))

        # STE-7 이중 부정
        for term in cfg.double_negation_forbidden:
            if term in text:
                out.append(Finding(fname, no, "STE-7", text, f"이중 부정 '{term}'"))
                break

        # STE-1 후보 (위반 아님)
        if kind in ("item", "evidence"):
            for term in cfg.one_idea_candidates:
                if term in text:
                    out.append(Finding(fname, no, "STE-1", text, f"접속 표현 '{term.strip()}' — 생각이 둘인지 검수자가 판정", kind="candidate"))
                    break

    if not in_body:
        out.append(Finding(fname, 1, "STE-8", "", "## 슬롯 제목이 없어 검사할 본문이 없음 (제목 단계 오류 의심)"))

    return out


def collect_files(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            files.extend(sorted(p.rglob("*.md")))
        elif p.is_file():
            files.append(p)
        else:
            raise FileNotFoundError(str(p))
    return files


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="STE-KR 개조식 규칙 검사")
    ap.add_argument("paths", nargs="+", help="아웃라인 md 파일 또는 폴더")
    ap.add_argument("--rules", default=str(DEFAULT_RULES), help="ste-kr-rules.md 경로")
    ap.add_argument("--glossary", help="용어집이 있는 02_패턴프로필.md 경로")
    ap.add_argument("--json", action="store_true", help="JSON으로 출력")
    args = ap.parse_args(argv)

    try:
        cfg = load_config(Path(args.rules))
        glossary = load_glossary(Path(args.glossary)) if args.glossary else {}
        files = collect_files(args.paths)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2

    findings: list[Finding] = []
    for f in files:
        findings.extend(lint_text(f.read_text(encoding="utf-8-sig").splitlines(), cfg, glossary, str(f)))

    violations = [x for x in findings if x.kind == "violation"]
    candidates = [x for x in findings if x.kind == "candidate"]

    if args.json:
        print(json.dumps({
            "files": len(files),
            "violations": [asdict(x) for x in violations],
            "candidates": [asdict(x) for x in candidates],
            "summary": {"violation_count": len(violations), "candidate_count": len(candidates)},
        }, ensure_ascii=False, indent=2))
    else:
        for x in violations:
            print(f"{x.file}:{x.line}: {x.rule} {x.detail} | {x.text}")
        for x in candidates:
            print(f"{x.file}:{x.line}: [후보] {x.rule} {x.detail} | {x.text}")
        print(f"\n검사 파일 {len(files)}개 · 위반 {len(violations)}건 · STE-1 후보 {len(candidates)}건")

    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
