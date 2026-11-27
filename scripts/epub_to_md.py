#!/usr/bin/env python3
"""EPUB을 목차(TOC) 기준으로 장 제목(## )이 들어간 md 한 파일로 바꾼다 (PRD F1.2).

- EPUB 2 (toc.ncx) 와 EPUB 3 (nav.xhtml) 목차를 모두 읽음.
- calibre 등이 만든 깨진 앵커(파일은 틀리고 id만 맞는 경우)는 id를 전체 spine에서 찾아 바로잡음.
- --depth 1 이면 목차 1단계 항목이 '## ', 더 깊은 항목은 '### ' 이하가 됨.
- 출력 md는 split_chapters.py --split-on h2 로 장 단위 분할함.

사용법:
    python3 epub_to_md.py <책.epub> <출력.md> [--depth 1]
표준 라이브러리만 사용. 저작물이므로 출력은 개인 연구용 작업 폴더에만 둠.
"""
from __future__ import annotations

import argparse
import posixpath
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from difflib import SequenceMatcher
from html import unescape
from html.parser import HTMLParser
from urllib.parse import unquote

BLOCK_TAGS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "tr", "dt", "dd", "pre"}
SKIP_TAGS = {"script", "style", "head", "title"}


class BlockParser(HTMLParser):
    """HTML을 (kind, text) 블록 목록으로 바꾸고, id가 처음 나타난 블록 번호를 기록한다."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[tuple[str, str]] = []
        self.ids: dict[str, int] = {}
        self.buf: list[str] = []
        self.kind = "p"
        self.skip = 0
        self.quote = 0

    def flush(self) -> None:
        text = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        if text:
            self.blocks.append((("quote" if self.quote else self.kind), text))
        self.buf = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        for key in ("id", "name"):
            if a.get(key) and a[key] not in self.ids:
                self.ids[a[key]] = len(self.blocks) + (1 if "".join(self.buf).strip() else 0)
        if tag in SKIP_TAGS:
            self.skip += 1
        elif tag == "br":
            self.buf.append(" ")
        elif tag in BLOCK_TAGS:
            self.flush()
            if tag == "blockquote":
                self.quote += 1
            self.kind = tag if tag.startswith("h") else "p"

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS:
            self.skip = max(0, self.skip - 1)
        elif tag in BLOCK_TAGS:
            self.flush()
            if tag == "blockquote":
                self.quote = max(0, self.quote - 1)
            self.kind = "p"

    def handle_data(self, data):
        if not self.skip:
            self.buf.append(data)


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def read_opf(z: zipfile.ZipFile) -> tuple[str, list[str], dict, str | None, str | None, str]:
    # 압축 안에 폴더가 한 겹 더 있는 EPUB도 있음 (예: book/META-INF/container.xml)
    cpath = next(n for n in z.namelist() if n == "META-INF/container.xml" or n.endswith("/META-INF/container.xml"))
    prefix = cpath[: -len("META-INF/container.xml")]
    container = ET.fromstring(z.read(cpath))
    opf_path = prefix + next(e.get("full-path") for e in container.iter() if local(e.tag) == "rootfile")
    base = posixpath.dirname(opf_path)
    opf = ET.fromstring(z.read(opf_path))
    manifest = {}
    ncx = nav = None
    title = ""
    for e in opf.iter():
        t = local(e.tag)
        if t == "item":
            href = posixpath.normpath(posixpath.join(base, unquote(e.get("href"))))
            manifest[e.get("id")] = href
            if e.get("media-type") == "application/x-dtbncx+xml":
                ncx = href
            if "nav" in (e.get("properties") or "").split():
                nav = href
        elif t == "title" and not title:
            title = (e.text or "").strip()
    spine = [manifest[e.get("idref")] for e in opf.iter() if local(e.tag) == "itemref" and e.get("idref") in manifest]
    return base, spine, manifest, ncx, nav, title


def read_toc(z: zipfile.ZipFile, ncx: str | None, nav: str | None) -> list[tuple[int, str, str]]:
    """[(깊이, 제목, 대상 경로#앵커)]"""
    out: list[tuple[int, str, str]] = []
    if ncx:
        root = ET.fromstring(z.read(ncx))
        nav_map = next(e for e in root.iter() if local(e.tag) == "navMap")
        ncx_dir = posixpath.dirname(ncx)

        def walk(node, depth):
            for np in node:
                if local(np.tag) != "navPoint":
                    continue
                label = " ".join("".join(t.itertext()) for t in np.iter() if local(t.tag) == "text").strip()
                label = re.sub(r"\s+", " ", label.split("  ")[0]) if label else ""
                src = next((c.get("src") for c in np if local(c.tag) == "content"), "")
                text_el = next((t for t in np.iter() if local(t.tag) == "text"), None)
                label = (text_el.text or "").strip() if text_el is not None else label
                out.append((depth, label, posixpath.normpath(posixpath.join(ncx_dir, unquote(src)))))
                walk(np, depth + 1)

        walk(nav_map, 1)
    elif nav:
        html = z.read(nav).decode("utf-8", "replace")
        m = re.search(r'<nav[^>]*epub:type="toc"[^>]*>(.*?)</nav>', html, re.S)
        body = m.group(1) if m else html
        depth = 0
        nav_dir = posixpath.dirname(nav)
        for tok in re.finditer(r"<(/?)ol\b|<a[^>]*href=\"([^\"]+)\"[^>]*>(.*?)</a>", body, re.S):
            if tok.group(2) is None:
                depth += -1 if tok.group(1) else 1
            else:
                label = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", "", tok.group(3)))).strip()
                out.append((max(depth, 1), label, posixpath.normpath(posixpath.join(nav_dir, unquote(tok.group(2))))))
    return out


def convert(epub_path: str, depth: int = 1) -> tuple[str, list[tuple[int, str, int, int]]]:
    with zipfile.ZipFile(epub_path) as z:
        _base, spine, _m, ncx, nav, title = read_opf(z)
        parsed = []
        for href in spine:
            p = BlockParser()
            p.feed(z.read(href).decode("utf-8", "replace"))
            p.flush()
            parsed.append((href, p))
        toc = read_toc(z, ncx, nav)

    # 전체 블록 시퀀스와 위치 색인
    seq: list[tuple[str, str]] = []
    file_start: dict[str, int] = {}
    id_pos: dict[str, int] = {}                 # 책 전체에서 처음 나온 id 위치 (깨진 경로용)
    file_id_pos: dict[tuple[str, str], int] = {}  # (파일, id) 위치 — 파일마다 같은 id를 쓰는 EPUB 대비
    for href, p in parsed:
        file_start[href] = len(seq)
        for ident, idx in p.ids.items():
            id_pos.setdefault(ident, len(seq) + idx)
            file_id_pos[(href, ident)] = len(seq) + idx
        seq.extend(p.blocks)
    file_end = {href: file_start[href] + len(p.blocks) for href, p in parsed}

    def norm(s: str) -> str:
        return re.sub(r"[\W_]+", "", s).lower()

    def find_by_title(label: str, after: int, before: int | None = None) -> int | None:
        """앵커가 깨졌을 때: 목차 제목과 같은 짧은 블록(연속 1~3개)을 [after, before) 안에서 찾는다."""
        key = norm(label)
        stop = len(seq) if before is None else before
        if not key:
            return None
        for i in range(after, stop):
            if len(seq[i][1]) > 120 or in_toc_page(i):
                continue
            joined = ""
            for j in range(i, min(i + 3, len(seq))):
                if len(seq[j][1]) > 120:
                    break
                joined += norm(seq[j][1])
                if joined == key:
                    return i
                if not key.startswith(joined):
                    break
        # 철자 변이 허용 (예: Acknowledgements ↔ ACKNOWLEDGMENTS): 짧은 블록 하나와 유사도 0.88 이상
        if len(key) >= 6:
            for i in range(after, stop):
                t = norm(seq[i][1])
                if 0 < len(seq[i][1]) <= 120 and not in_toc_page(i) and SequenceMatcher(None, t, key).ratio() >= 0.88:
                    return i
        return None

    # HTML 목차 페이지 감지: 목차 제목의 절반 이상(최소 3개)이 짧은 블록으로 들어 있는 spine 파일
    keys = {norm(label) for _d, label, _t in toc if norm(label)}
    toc_ranges: list[tuple[int, int]] = []
    for href, p in parsed:
        hits = sum(1 for _k, text in p.blocks if len(text) <= 120 and norm(text) in keys)
        # 주석 파일처럼 장 제목을 소제목으로 품은 긴 파일은 제외: 블록 대부분이 목차 항목이어야 목차 페이지
        if hits >= max(3, len(keys) // 2) and hits >= 0.4 * len(p.blocks):
            s = file_start[href]
            toc_ranges.append((s, s + len(p.blocks)))

    def in_toc_page(pos: int) -> bool:
        return any(s <= pos < e for s, e in toc_ranges)

    # 1차: 앵커·파일 경로로 확실한 위치를 정함
    strong: list[int | None] = []
    for _d, _label, target in toc:
        path, _, anchor = target.partition("#")
        pos = None
        if anchor and (path, anchor) in file_id_pos and not in_toc_page(file_id_pos[(path, anchor)]):
            pos = file_id_pos[(path, anchor)]            # 그 파일 안의 id
        elif anchor and anchor in id_pos and not in_toc_page(id_pos[anchor]) \
                and not (path in file_start and file_start[path] <= id_pos[anchor] < file_end[path]):
            pos = id_pos[anchor]                          # 경로가 깨졌지만 id는 다른 파일에 있음
        elif path in file_start and not in_toc_page(file_start[path]) and not anchor:
            pos = file_start[path]
        elif path in file_start and not in_toc_page(file_start[path]) and anchor and (path, anchor) not in file_id_pos \
                and anchor not in id_pos:
            pos = file_start[path]                        # id가 아예 없으면 파일 시작
        strong.append(pos)
    # 순서가 어긋난 확실한 위치는 버림 (단조 증가만 인정)
    last = -1
    for k, pos in enumerate(strong):
        if pos is not None:
            if pos <= last:
                strong[k] = None
            else:
                last = pos

    # 2차: 나머지는 앞뒤 확실한 위치 사이에서 제목 대조로 찾음
    marks: list[tuple[int, str, int]] = []  # (깊이, 제목, 블록 위치)
    cursor = 0
    for k, (d, label, _target) in enumerate(toc):
        pos = strong[k]
        if pos is None:
            nxt = next((p for p in strong[k + 1:] if p is not None), None)
            pos = find_by_title(label, cursor, nxt)
        if pos is not None:
            marks.append((d, label, pos))
            cursor = pos + 1
        else:
            print(f"경고: 목차 항목 위치를 찾지 못해 건너뜀 — {label}", file=sys.stderr)
    marks.sort(key=lambda m: m[2])

    lines = ["---", f"title: {title}", f"source: {posixpath.basename(epub_path)}", "converter: epub_to_md.py", "---", ""]
    report = []
    for i, (d, label, pos) in enumerate(marks):
        end = marks[i + 1][2] if i + 1 < len(marks) else len(seq)
        hashes = "#" * min(6, depth + 1 + (d - depth)) if d > depth else "##"
        if d < depth:
            hashes = "#"  # 상위 부(部) 제목
        lines += [f"{hashes} {label}", ""]
        body_blocks = seq[pos:end]
        # 장 첫 블록들이 장 제목을 반복하면 건너뜀 (예: 'ONE' + 'THE PEOPLE AROUND JESUS')
        while body_blocks and len(body_blocks[0][1]) <= 120 and norm(body_blocks[0][1]) and norm(body_blocks[0][1]) in norm(label):
            body_blocks = body_blocks[1:]
        chars = 0
        for kind, text in body_blocks:
            chars += len(text)
            if kind.startswith("h") and len(kind) == 2:
                lines += [f"{'#' * min(6, max(3, int(kind[1]) + 1))} {text}", ""]
            elif kind == "quote":
                lines += [f"> {text}", ""]
            else:
                lines += [text, ""]
        report.append((d, label, pos, chars))
    return "\n".join(lines).rstrip() + "\n", report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="EPUB → 장 제목(## ) md")
    ap.add_argument("epub")
    ap.add_argument("out")
    ap.add_argument("--depth", type=int, default=1, help="'## '로 만들 목차 깊이 (기본 1)")
    args = ap.parse_args(argv)
    try:
        md, report = convert(args.epub, args.depth)
    except (OSError, zipfile.BadZipFile, ET.ParseError, StopIteration, KeyError) as e:
        print(f"오류: EPUB을 읽을 수 없음 — {e}", file=sys.stderr)
        return 2
    if not report:
        print("오류: 목차 항목을 찾지 못함", file=sys.stderr)
        return 2
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(md)
    for d, label, _pos, chars in report:
        print(f"{'  ' * (d - 1)}{label}  ({chars:,}자)")
    print(f"\n목차 {len(report)}항목 → {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
