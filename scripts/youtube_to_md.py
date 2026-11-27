#!/usr/bin/env python3
"""유튜브 설교 영상의 자막을 받아 작업 폴더의 source/01_<제목>.md 와 01_목차.md 를 만든다.

- yt-dlp 가 있어야 함 (영상은 받지 않고 자막만 받음).
- 사람이 올린 한국어 자막이 있으면 그것을, 없으면 자동 생성 자막을 씀.
- 종료 코드: 0 성공 / 2 입력·환경 오류 / 3 자막 없음 또는 구간 안에 자막 없음
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TS_RE = re.compile(r"(\d+):(\d{2}):(\d{2})[.,](\d{3})\s+-->\s+(\d+):(\d{2}):(\d{2})[.,](\d{3})")
TAG_RE = re.compile(r"<[^>]+>")
BAD_NAME_RE = re.compile(r'[\\/:*?"<>|]')


def parse_time(text):
    """'23:30', '1:02:03', '1410' -> 초. 빈 값이면 None."""
    if text is None or str(text).strip() == "":
        return None
    parts = str(text).strip().split(":")
    if not all(p.isdigit() for p in parts) or len(parts) > 3:
        raise ValueError(f"시간 형식 오류: {text}")
    sec = 0
    for p in parts:
        sec = sec * 60 + int(p)
    return sec


def fmt_time(sec, always_hours=False):
    h, rem = divmod(int(sec), 3600)
    m, s = divmod(rem, 60)
    if h or always_hours:
        return f"{h:02d}:{m:02d}:{s:02d}" if always_hours else f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def parse_vtt(text):
    """VTT -> [(시작 초, 줄)]. 자동 자막의 되풀이 줄(롤업)을 한 번만 남김."""
    out = []
    start = None
    last = None
    for raw in text.lstrip("﻿").splitlines():
        m = TS_RE.search(raw)
        if m:
            h, mi, s = int(m.group(1)), int(m.group(2)), int(m.group(3))
            start = h * 3600 + mi * 60 + s
            continue
        if start is None:
            continue  # 머리말 (WEBVTT, Kind:, Language:)
        line = TAG_RE.sub("", raw).replace("&nbsp;", " ").replace("&amp;", "&")
        line = re.sub(r"\s+", " ", line).strip()
        if not line or line.isdigit() or line == last:
            continue
        out.append((start, line))
        last = line
    return out


def to_paragraphs(cues, start=None, end=None, para_sec=60):
    """구간을 자르고 para_sec 초마다 문단을 나눔 -> [(문단 시작 초, 글)]"""
    paras = []
    cur_start, buf = None, []
    for t, line in cues:
        if start is not None and t < start:
            continue
        if end is not None and t >= end:
            break
        if cur_start is None:
            cur_start = t
        elif t - cur_start >= para_sec:
            paras.append((cur_start, " ".join(buf)))
            cur_start, buf = t, []
        buf.append(line)
    if buf:
        paras.append((cur_start, " ".join(buf)))
    return paras


def safe_name(title):
    name = BAD_NAME_RE.sub("", title).strip()
    return re.sub(r"\s+", "_", name) or "설교"


def pick_track(info, lang):
    """(언어 코드, 자동 여부). 사람이 올린 자막 우선."""
    subs = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}
    for key in (lang, f"{lang}-KR"):
        if key in subs:
            return key, False
    for key in (f"{lang}-orig", lang):
        if key in auto:
            return key, True
    return None, None


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def fetch(url, lang):
    """-> (info, vtt 글, 자동 여부)"""
    if not shutil.which("yt-dlp"):
        print("오류: yt-dlp 가 없음. `brew install yt-dlp` 로 설치함", file=sys.stderr)
        sys.exit(2)
    r = run(["yt-dlp", "-J", "--no-playlist", "--no-warnings", url])
    if r.returncode != 0:
        print(f"오류: 영상 정보를 못 받음\n{r.stderr.strip()[-500:]}", file=sys.stderr)
        sys.exit(2)
    info = json.loads(r.stdout)
    track, is_auto = pick_track(info, lang)
    if track is None:
        print(f"오류: '{lang}' 자막이 없음 (사람 자막·자동 자막 모두 없음)", file=sys.stderr)
        sys.exit(3)
    with tempfile.TemporaryDirectory() as tmp:
        cmd = ["yt-dlp", "--skip-download", "--no-playlist", "--no-warnings",
               "--write-auto-subs" if is_auto else "--write-subs",
               "--sub-langs", track, "--sub-format", "vtt",
               "-o", str(Path(tmp) / "cap"), url]
        r = run(cmd)
        files = sorted(Path(tmp).glob("*.vtt"))
        if r.returncode != 0 or not files:
            print(f"오류: 자막을 못 받음\n{r.stderr.strip()[-500:]}", file=sys.stderr)
            sys.exit(3)
        return info, files[0].read_text(encoding="utf-8"), is_auto


def main():
    ap = argparse.ArgumentParser(description="유튜브 설교 자막 -> source md + 목차")
    ap.add_argument("url")
    ap.add_argument("workdir", nargs="?", help="작업 폴더. --info 일 때는 생략")
    ap.add_argument("--title", help="설교 제목 (없으면 영상 제목)")
    ap.add_argument("--start", help="설교 시작 시각 (예: 23:30)")
    ap.add_argument("--end", help="설교 끝 시각 (예: 50:30)")
    ap.add_argument("--preacher", default="")
    ap.add_argument("--passage", default="", help="성경 본문 (예: 눅 18:9-14)")
    ap.add_argument("--lang", default="ko")
    ap.add_argument("--para-sec", type=int, default=60)
    ap.add_argument("--vtt", help="이미 받은 VTT 파일 (시험용, 내려받기 생략)")
    ap.add_argument("--info", action="store_true", help="영상 정보만 JSON으로 출력")
    a = ap.parse_args()

    try:
        start, end = parse_time(a.start), parse_time(a.end)
    except ValueError as e:
        print(f"오류: {e}", file=sys.stderr)
        sys.exit(2)

    if a.vtt:
        info, vtt, is_auto = {}, Path(a.vtt).read_text(encoding="utf-8"), True
    else:
        info, vtt, is_auto = fetch(a.url, a.lang)

    meta = {
        "영상제목": info.get("title", ""),
        "채널": info.get("channel") or info.get("uploader") or "",
        "날짜": info.get("upload_date", ""),
        "길이": fmt_time(info["duration"]) if info.get("duration") else "",
        "자막": "자동 생성" if is_auto else "사람이 올린 자막",
    }
    if len(meta["날짜"]) == 8:
        meta["날짜"] = f"{meta['날짜'][:4]}-{meta['날짜'][4:6]}-{meta['날짜'][6:]}"
    if a.info:
        print(json.dumps(meta, ensure_ascii=False, indent=2))
        return
    if not a.workdir:
        print("오류: 작업 폴더를 지정함", file=sys.stderr)
        sys.exit(2)

    paras = to_paragraphs(parse_vtt(vtt), start, end, a.para_sec)
    if not paras:
        print("오류: 지정한 구간에 자막이 없음", file=sys.stderr)
        sys.exit(3)

    title = a.title or meta["영상제목"] or "설교"
    work = Path(a.workdir)
    (work / "source").mkdir(parents=True, exist_ok=True)
    rel = f"source/01_{safe_name(title)}.md"
    span = f"{fmt_time(paras[0][0])}–{fmt_time(end) if end else (meta['길이'] or '끝')}"
    chars = sum(len(p) for _, p in paras)

    head = [f"# {title}" + (f" — {meta['채널']}" if meta["채널"] else "")
            + (f" ({meta['날짜']})" if meta["날짜"] else ""), ""]
    head.append(f"- 출처: {a.url}" + (f" (전체 {meta['길이']})" if meta["길이"] else ""))
    head.append(f"- 설교자: {a.preacher or '영상 정보에 이름 없음 — 자막에서 확인'}")
    head.append(f"- 본문: {a.passage or '자막에서 확인'}")
    head.append(f"- 원문: 유튜브 한국어 자막({meta['자막']}), 구간 {span}"
                + (" — 오탈자·띄어쓰기 오류 있음" if is_auto else ""))
    body = [f"[{fmt_time(t, always_hours=True)}] {p}" for t, p in paras]
    (work / rel).write_text("\n".join(head) + "\n\n" + "\n\n".join(body) + "\n", encoding="utf-8")

    book = " ".join(x for x in (meta["채널"], meta["날짜"]) if x) or title
    toc = [f"# 목차 — 『{book}』", "",
           "| 장 | 제목 | 분석 대상 | 분량(자) | 원문 줄 | 감지 신호 | 원문 파일 |",
           "|---|---|---|---|---|---|---|",
           f"| 01 | {title} | 대상 | {chars:,} | {span} | youtube-자막 | {rel} |"]
    (work / "01_목차.md").write_text("\n".join(toc) + "\n", encoding="utf-8")

    print(json.dumps({**meta, "제목": title, "구간": span, "분량": chars,
                      "문단": len(paras), "원문": str(work / rel)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
