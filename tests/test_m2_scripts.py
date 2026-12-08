"""M2 스크립트 테스트: epub_to_md, split_chapters, progress(게이트), check_profile."""
import io
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_profile as CP  # noqa: E402
import epub_to_md as EM  # noqa: E402
import progress as PG  # noqa: E402
import split_chapters as SC  # noqa: E402


def quiet(fn, *a):
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        return fn(*a)


# ---------- epub_to_md ----------

def make_epub(path: Path, broken_anchors: bool) -> None:
    """목차 앵커가 깨진(calibre식) EPUB 또는 정상 EPUB을 만든다."""
    page = lambda body: f'<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>T</title></head><body>{body}</body></html>'
    files = {
        "toc.html": page('<p><a href="#fp1">Introduction</a></p><p><a href="#fp2">ONE - FIRST THINGS</a></p>'
                         '<p><a href="#fp3">TWO - SECOND THINGS</a></p><p><a href="#fp4">Acknowledgements</a></p>'
                         '<a id="fp1"/><a id="fp2"/><a id="fp3"/><a id="fp4"/>'),
        "p1.html": page('<h2 id="i">INTRODUCTION</h2><p>Intro text.</p>'),
        "p2.html": page('<h2 id="c1">ONE</h2><h3>FIRST THINGS</h3><p>Body one.</p><blockquote><p>A quote.</p></blockquote>'),
        "p3.html": page('<h2 id="c2">TWO</h2><h3>SECOND THINGS</h3><p>Body two.</p>'),
        "p4.html": page('<h3 id="a">ACKNOWLEDGMENTS</h3><p>Thanks.</p>'),
    }
    targets = ["toc.html#fp1", "toc.html#fp2", "toc.html#fp3", "toc.html#fp4"] if broken_anchors else \
        ["p1.html#i", "p2.html#c1", "p3.html#c2", "p4.html#a"]
    labels = ["Introduction", "ONE - FIRST THINGS", "TWO - SECOND THINGS", "Acknowledgements"]
    nav = "".join(f'<navPoint id="n{i}"><navLabel><text>{l}</text></navLabel><content src="{t}"/></navPoint>'
                  for i, (l, t) in enumerate(zip(labels, targets)))
    opf = ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0">'
           '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Test Book</dc:title></metadata><manifest>'
           + "".join(f'<item id="{n}" href="{n}" media-type="application/xhtml+xml"/>' for n in files)
           + '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/></manifest><spine toc="ncx">'
           + "".join(f'<itemref idref="{n}"/>' for n in files) + "</spine></package>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="content.opf"/></rootfiles></container>')
        z.writestr("content.opf", opf)
        z.writestr("toc.ncx", f'<?xml version="1.0"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap>{nav}</navMap></ncx>')
        for n, c in files.items():
            z.writestr(n, c)


class TestEpub(unittest.TestCase):
    def check(self, broken):
        with tempfile.TemporaryDirectory() as d:
            ep = Path(d) / "b.epub"
            make_epub(ep, broken)
            with redirect_stderr(io.StringIO()):
                md, report = EM.convert(str(ep))
            self.assertEqual([r[1] for r in report],
                             ["Introduction", "ONE - FIRST THINGS", "TWO - SECOND THINGS", "Acknowledgements"])
            one = md.split("## ONE - FIRST THINGS")[1].split("## TWO")[0]
            self.assertIn("Body one.", one)
            self.assertIn("> A quote.", one)
            self.assertNotIn("FIRST THINGS\n", one.split("Body one.")[0])  # 반복 장 제목 제거
            self.assertNotIn("Thanks.", md.split("## Acknowledgements")[0])

    def test_valid_anchors(self):
        self.check(broken=False)

    def test_broken_anchors_fallback_to_title_match(self):
        self.check(broken=True)


# ---------- split_chapters ----------

BOOK = """---
title: 시험 책
---

## 머리글
서문 내용임

“첫 말씀” 누가복음 15장 1절

![Picture](a.png)

## 1.

첫째 장 제목

본문 하나임
## 머리글

■ “둘째 말씀” 누가 복음 15장 11절 회개에 대한 더 깊은 이해

둘째 장 제목은 번호 헤딩이 없음

본문 둘임
## 머리글

### 3.

셋째 장 제목

본문 셋임

## 감사의 말
감사함
"""


class TestSplit(unittest.TestCase):
    def test_signals_detects_three_chapters_and_end(self):
        lines = BOOK.splitlines()
        b = SC.build_boundaries(lines, None)
        chs = [c for c in b["chapters"] if c["include"]]
        self.assertEqual(len(chs), 3)
        self.assertEqual([c["signal"] for c in chs], ["epigraph+number", "epigraph", "number-heading"])
        self.assertIn("회개에 대한", chs[1]["theme"])
        self.assertNotEqual(lines[chs[-1]["end"] - 1].strip(), "## 감사의 말")

    def test_running_header_and_images_removed(self):
        with tempfile.TemporaryDirectory() as d:
            book = Path(d) / "b.md"
            book.write_text(BOOK, encoding="utf-8")
            self.assertEqual(quiet(SC.main, [str(book), str(Path(d) / "w")]), 0)
            body = sorted((Path(d) / "w" / "source").glob("*.md"))[1].read_text(encoding="utf-8")
            self.assertNotIn("## 머리글", body)
            self.assertNotIn("![Picture]", body)

    def test_fewer_than_two_chapters_exit3(self):
        with tempfile.TemporaryDirectory() as d:
            book = Path(d) / "b.md"
            book.write_text("“말씀” 누가복음 15장 1절\n본문\n", encoding="utf-8")
            self.assertEqual(quiet(SC.main, [str(book), str(Path(d) / "w")]), 3)

    def test_h2_mode_excludes_non_sermons(self):
        lines = ["---", "t", "---", "## Introduction", "x", "## ONE - A", "a", "## TWO - B", "b",
                 "## Acknowledgements", "c", "## NOTES", "d"]
        b = SC.build_boundaries_h2(lines)
        inc = [(c["no"], c["title"]) for c in b["chapters"] if c["include"]]
        self.assertEqual(inc, [(1, "ONE - A"), (2, "TWO - B")])


# ---------- progress (게이트) ----------

class TestProgressGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.w = str(Path(self.tmp.name) / "w")
        quiet(PG.main, ["init", self.w, "--book", "시험"])

    def tearDown(self):
        self.tmp.cleanup()

    def test_gate_blocks_until_approved(self):  # AC4
        self.assertEqual(quiet(PG.main, ["gate", self.w]), 1)
        self.assertEqual(quiet(PG.main, ["set", self.w, "STEP3", "진행"]), 1)
        self.assertEqual(quiet(PG.main, ["approve", self.w]), 1)  # STEP2 미완료
        quiet(PG.main, ["set", self.w, "STEP2", "완료"])
        self.assertEqual(quiet(PG.main, ["approve", self.w]), 0)
        self.assertEqual(quiet(PG.main, ["gate", self.w]), 0)
        self.assertEqual(quiet(PG.main, ["set", self.w, "STEP3", "진행"]), 0)

    def test_next_resumes_at_gate_when_unapproved(self):  # AC8
        quiet(PG.main, ["set", self.w, "STEP1", "완료"])
        quiet(PG.main, ["set", self.w, "STEP2", "완료"])
        buf = io.StringIO()
        with redirect_stdout(buf):
            PG.main(["next", self.w])
        self.assertEqual(buf.getvalue().strip(), "GATE")

    def test_init_does_not_overwrite(self):
        quiet(PG.main, ["set", self.w, "STEP1", "완료"])
        quiet(PG.main, ["init", self.w, "--book", "다른 책"])
        fm, rows = PG.read(self.w)
        self.assertEqual(fm["책"], "시험")
        self.assertEqual(rows["STEP1"]["state"], "완료")


# ---------- check_profile ----------

PROFILE = """# 패턴 프로필

## 유형 A: 대비형
- 정의: 두 인물을 대비함
- 슬롯(P1): Ⅰ 도입 → Ⅱ 대비 → Ⅲ 적용
- 대표 수사(P2): 두 길 대비 (1·3장)
- 예화·인용(P3): 문학 예화 (1장)
- 신학적 움직임(P4): 참된 맏아들 예수 (3장)
- 해당 장: 1, 3

## 유형 B: 교리형
- 정의: 교리를 풀어 씀
- 슬롯(P1): Ⅰ 질문 → Ⅱ 정의 → Ⅲ 적용
- 대표 수사(P2): 반론-반박 (2장)
- 예화·인용(P3): 인용 중심 (2장)
- 신학적 움직임(P4): 율법에서 은혜로 (2장)
- 해당 장: 2

## 장별 배정표
| 장 | 제목 | 유형 | 변형 여부 | 변형 내용 |
|---|---|---|---|---|
| 01 | 첫째 | A | 아니오 | |
| 02 | 둘째 | B | 아니오 | |
| 03 | 셋째 | A | 예 | 순서 바뀜 |

## 용어집
| 용어 | 정의 | 사용 금지 동의어 |
|---|---|---|
| 맏아들 | 첫째 아들 | 큰아들 |
"""

TOC = """# 목차
| 장 | 제목 | 분석 대상 | 분량(자) | 원문 줄 | 감지 신호 | 원문 파일 |
|---|---|---|---|---|---|---|
| 00 | 앞부분 | 제외 | 1 | 1–5 | - | x |
| 01 | 첫째 | 대상 | 1 | 1–5 | h2 | x |
| 02 | 둘째 | 대상 | 1 | 1–5 | h2 | x |
| 03 | 셋째 | 대상 | 1 | 1–5 | h2 | x |
"""

NOTE = "# 관찰\n## P1 거시 구조\n- a\n## P2 논증\n- b\n## P3 예화\n- c\n## P4 신학\n- d\n"


class TestCheckProfile(unittest.TestCase):
    def make(self, profile=PROFILE, notes=(1, 2, 3)):
        d = tempfile.TemporaryDirectory()
        w = Path(d.name)
        (w / "02_패턴프로필.md").write_text(profile, encoding="utf-8")
        (w / "01_목차.md").write_text(TOC, encoding="utf-8")
        (w / "02a_관찰노트").mkdir()
        for n in notes:
            (w / "02a_관찰노트" / f"{n:02d}_x.md").write_text(NOTE, encoding="utf-8")
        self.addCleanup(d.cleanup)
        return w

    def test_valid_profile_passes(self):
        self.assertEqual(CP.check(self.make()), [])

    def test_one_type_fails(self):
        prof = PROFILE.split("## 유형 B")[0] + "## 장별 배정표" + PROFILE.split("## 장별 배정표")[1]
        self.assertTrue(any("유형 수 1개" in e for e in CP.check(self.make(prof))))

    def test_missing_chapter_ref_and_assignment(self):
        prof = PROFILE.replace("두 길 대비 (1·3장)", "두 길 대비").replace("| 03 | 셋째 | A | 예 | 순서 바뀜 |\n", "")
        errs = CP.check(self.make(prof))
        self.assertTrue(any("P2에 근거 장 번호 없음" in e for e in errs))
        self.assertTrue(any("배정되지 않은 대상 장: [3]" in e for e in errs))
        self.assertTrue(any("'해당 장'" in e for e in errs))

    def test_missing_note(self):
        self.assertTrue(any("관찰 노트 없는 장: [3]" in e for e in CP.check(self.make(notes=(1, 2)))))


if __name__ == "__main__":
    unittest.main()


# ---------- epub: 파일마다 같은 앵커 id ----------

class TestEpubSameAnchor(unittest.TestCase):
    def test_same_anchor_id_in_every_file(self):
        page = lambda b: f'<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><body>{b}</body></html>'
        files = {"a.html": page('<h1 id="x">ONE</h1><p>Alpha.</p>'), "b.html": page('<h1 id="x">TWO</h1><p>Beta.</p>')}
        nav = "".join(f'<navPoint><navLabel><text>{l}</text></navLabel><content src="{f}#x"/></navPoint>'
                      for l, f in [("ONE", "a.html"), ("TWO", "b.html")])
        with tempfile.TemporaryDirectory() as d:
            ep = Path(d) / "s.epub"
            with zipfile.ZipFile(ep, "w") as z:
                z.writestr("wrap/META-INF/container.xml", '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="c.opf"/></rootfiles></container>')
                z.writestr("wrap/c.opf", '<package xmlns="http://www.idpf.org/2007/opf"><metadata/><manifest>'
                           '<item id="a" href="a.html" media-type="application/xhtml+xml"/><item id="b" href="b.html" media-type="application/xhtml+xml"/>'
                           '<item id="n" href="t.ncx" media-type="application/x-dtbncx+xml"/></manifest><spine><itemref idref="a"/><itemref idref="b"/></spine></package>')
                z.writestr("wrap/t.ncx", f'<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap>{nav}</navMap></ncx>')
                for n, c in files.items():
                    z.writestr(f"wrap/{n}", c)
            md, _ = EM.convert(str(ep))  # 폴더 한 겹 감싼 EPUB도 읽음
        self.assertIn("Beta.", md.split("## TWO")[1])
        self.assertNotIn("Beta.", md.split("## TWO")[0])


# ---------- check_corpus ----------

import check_corpus as CC  # noqa: E402

CORPUS = """# 설교자 공통 패턴
## 근거 책
| 약칭 | 책 | 장르 | 분석 장 수 | 책 유형 | 승인 |
|---|---|---|---|---|---|
| PG | Book One | 설교 | 3 | A, B | 예 |
| CG | Book Two | 설교 | 2 | A | 예 |

## 공통 유형 K1: 대비형
- 정의: x
- 슬롯(P1): Ⅰ a → Ⅱ b
- 대표 수사(P2): 두 길 대비 (PG 1장, CG 2장)
- 예화·인용(P3): 문학 (PG 1장)
- 신학적 움직임(P4): 참된 ○○ (CG 1·2장)
- 책 유형: PG-A, CG-A

## 공통 유형 K2: 교리형
- 정의: x
- 슬롯(P1): Ⅰ a → Ⅱ b
- 대표 수사(P2): 반론 (PG 2장)
- 예화·인용(P3): 인용 (PG 2장)
- 신학적 움직임(P4): 은혜 (PG 2장)
- 책 유형: PG-B

## 공통 유형 K3: 셋째
- 정의: x
- 슬롯(P1): Ⅰ a → Ⅱ b
- 대표 수사(P2): 반론 (PG 3장)
- 예화·인용(P3): 인용 (CG 1장)
- 신학적 움직임(P4): 은혜 (PG 3장)
- 책 유형: PG-B, CG-A

## 책 유형 대응표
| 책 유형 | 공통 유형 | 일치도 | 차이 |
|---|---|---|---|
| PG-A | K1 | 높음 | |
| CG-A | K1 | 중간 | |

## 통합 용어집
| 용어 | 정의 | 사용 금지 동의어 |
|---|---|---|
| 맏아들 | x | 큰아들 |
"""


class TestCheckCorpus(unittest.TestCase):
    def make(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        c = Path(d.name)
        (c / "00_설교자공통패턴.md").write_text(CORPUS, encoding="utf-8")
        for folder, title, types in [("one", "Book One (첫째)", "AB"), ("two", "Book Two", "A")]:
            (c / folder).mkdir()
            (c / folder / "00_진행상황.md").write_text(f"---\n책: {title}\n패턴승인: 예\n---\n", encoding="utf-8")
            (c / folder / "02_패턴프로필.md").write_text("".join(f"## 유형 {t}: x\n" for t in types), encoding="utf-8")
        return c

    def test_detects_single_book_type_and_missing_mapping(self):
        c = self.make()
        errs = CC.check(c, CC.read_abbrev(c))
        self.assertTrue(any("K2: 서로 다른 책 2권 이상" in e for e in errs), errs)
        self.assertTrue(any("대응표에 없는 승인된 책 유형: ['PG-B']" in e for e in errs), errs)
        self.assertFalse(any(e.startswith("K1") for e in errs), errs)

    def test_abbrev_maps_folders_by_title(self):
        self.assertEqual(CC.read_abbrev(self.make()), {"one": "PG", "two": "CG"})


# ---------- check_outline: 슬롯 이름 정규화 ----------

import check_outline as CO  # noqa: E402


class TestNormSlot(unittest.TestCase):
    def test_parenthetical_and_colon_ignored(self):
        self.assertEqual(CO.norm_slot("Ⅱ 두 길 대비(인물 진단)"), CO.norm_slot("## Ⅱ 두 길 대비 [구조]"[3:]))
        self.assertEqual(CO.norm_slot("Ⅲ 열쇠 질문: 표적 질문 [구조]"), "열쇠질문")
        self.assertEqual(CO.norm_slot("Ⅳ 참된 ○○ 제시 [구조] [변형: x]"), "참된○○제시")


# ---------- build_viewer ----------

import build_viewer as BV  # noqa: E402


class TestViewerLevels(unittest.TestCase):
    def test_argument_style_levels_and_marks(self):
        with tempfile.TemporaryDirectory() as d:
            wd = Path(d)
            (wd / "02_패턴프로필.md").write_text("# 프로필\n", encoding="utf-8")
            (wd / "03_아웃라인").mkdir()
            src = (ROOT / "tests" / "fixtures" / "good_argument_outline.md").read_text(encoding="utf-8")
            (wd / "03_아웃라인" / "01_두_아들.md").write_text(src, encoding="utf-8")
            ch = BV.collect(wd)["chapters"][0]
        self.assertEqual(ch["meta"]["스타일"], "논증")
        items = ch["slots"][0]["items"]
        self.assertEqual([(i["lvl"], i["mark"]) for i in items], [(2, "1."), (3, "1)"), (2, "2."), (3, "1)"), (4, "-")])

    def test_default_style_levels(self):
        with tempfile.TemporaryDirectory() as d:
            wd = Path(d)
            (wd / "02_패턴프로필.md").write_text("# 프로필\n", encoding="utf-8")
            (wd / "03_아웃라인").mkdir()
            src = (ROOT / "tests" / "fixtures" / "good_outline.md").read_text(encoding="utf-8")
            (wd / "03_아웃라인" / "01_두_아들.md").write_text(src, encoding="utf-8")
            items = BV.collect(wd)["chapters"][0]["slots"][1]["items"]
        self.assertEqual([(i["lvl"], i["mark"]) for i in items], [(2, "1."), (3, "가."), (3, "나.")])
