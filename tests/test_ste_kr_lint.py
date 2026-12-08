"""ste_kr_lint 단위 테스트. 실행: python3 -m unittest discover -s tests"""
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import ste_kr_lint as L  # noqa: E402

FIX = ROOT / "tests" / "fixtures"
CFG = L.load_config(ROOT / "references" / "ste-kr-rules.md")
GLOSSARY = L.load_glossary(FIX / "glossary_profile.md")

HEAD = ["# 시험", "- 본문: 눅 15장", "", "## Ⅰ 도입 [구조]"]


def lint(*body: str, glossary=None):
    found = L.lint_text(HEAD + list(body), CFG, glossary if glossary is not None else {})
    return [f for f in found if f.kind == "violation"], [f for f in found if f.kind == "candidate"]


def rules(findings):
    return [f.rule for f in findings]


class TestConfig(unittest.TestCase):
    def test_config_loaded_from_rules_doc(self):
        self.assertEqual(CFG.max_length, 40)
        self.assertEqual(CFG.allowed_final_jong, ["ㅁ", "ㄻ"])
        self.assertIn("되어짐", CFG.passive_forbidden)
        self.assertIn("신학", CFG.tag_names)

    def test_glossary_reads_only_glossary_section(self):
        self.assertEqual(GLOSSARY, {"큰아들": "맏아들", "형": "맏아들", "양자 비교": "두 길 대비"})


class TestFinalJong(unittest.TestCase):
    def test_m_endings(self):
        for s in ["제시함", "탕자임", "필요함을 보여줌", "떠남", "봄", "바뀜", "드러남", "인정됨", "죽음"]:
            self.assertEqual(L.final_jong(s), "ㅁ", s)

    def test_strips_trailing_paren_and_punct(self):
        self.assertEqual(L.final_jong("해석을 따름 (눅 15:12)"), "ㅁ")
        self.assertEqual(L.final_jong("해석을 따름."), "ㅁ")

    def test_non_m_and_non_hangul(self):
        self.assertEqual(L.final_jong("떠났다"), "")
        self.assertEqual(L.final_jong("문제 제기"), "")
        self.assertIsNone(L.final_jong("Luke 15"))


class TestGoodFixture(unittest.TestCase):
    def test_good_outline_has_no_violations(self):
        lines = (FIX / "good_outline.md").read_text(encoding="utf-8").splitlines()
        found = L.lint_text(lines, CFG, GLOSSARY)
        violations = [f for f in found if f.kind == "violation"]
        self.assertEqual(violations, [], [f"{f.line} {f.rule} {f.text}" for f in violations])


class TestRules(unittest.TestCase):
    def test_ste2_length(self):
        v, _ = lint("1. " + "가" * 40 + "함")
        self.assertIn("STE-2", rules(v))

    def test_ste2_excludes_tags_and_markers(self):
        v, _ = lint("1. " + "가" * 37 + "함 [수사: 아주 긴 기법 이름이 들어가도 길이에 들어가지 않음]")
        self.assertNotIn("STE-2", rules(v))

    def test_ste2_applies_to_slot_heading(self):
        v, _ = L.lint_text(["## Ⅱ " + "가" * 41 + " [구조]"], CFG, {}), None
        self.assertIn("STE-2", rules(v))

    def test_ste3_da_ending(self):
        v, _ = lint("1. 둘째 아들은 아버지를 떠났다")
        self.assertIn("STE-3", rules(v))

    def test_ste3_not_applied_to_slot_heading(self):
        v, _ = lint("## Ⅱ 문제 제기 [구조]")
        self.assertNotIn("STE-3", rules(v))

    def test_ste4_passive(self):
        v, _ = lint("1. 분노가 드러나지게 됨")
        self.assertIn("STE-4", rules(v))
        v, _ = lint("1. 은혜가 보여짐")
        self.assertIn("STE-4", rules(v))

    def test_ste4_allows_plain_doem(self):
        v, _ = lint("1. 아들로 인정됨")
        self.assertEqual(v, [])

    def test_ste5_glossary(self):
        v, _ = lint("1. 큰아들이 분노함", glossary=GLOSSARY)
        self.assertIn("STE-5", rules(v))

    def test_ste5_word_boundary(self):
        # '형'은 금지 동의어지만 '유형' 안의 '형'은 위반이 아님
        v, _ = lint("1. 첫째 유형을 제시함", glossary=GLOSSARY)
        self.assertNotIn("STE-5", rules(v))
        # 한 글자 동의어는 뒤에 조사가 와야 위반: '형식'은 통과, '형이'는 위반
        v, _ = lint("1. 형식을 갖춤", glossary=GLOSSARY)
        self.assertNotIn("STE-5", rules(v))
        v, _ = lint("1. 형이 분노함", glossary=GLOSSARY)
        self.assertIn("STE-5", rules(v))

    def test_ste3_rieul_mieum_ending(self):
        for s in ["1. 아버지가 잔치를 베풂", "1. 우상을 만듦", "1. 새 삶"]:
            v, _ = lint(s)
            self.assertNotIn("STE-3", rules(v), s)

    def test_ste6_vague(self):
        v, _ = lint("1. 매우 중요한 전환점을 제시함")
        self.assertIn("STE-6", rules(v))

    def test_ste6_word_boundary(self):
        v, _ = lint("1. 아주머니의 예화를 씀")
        self.assertNotIn("STE-6", rules(v))

    def test_ste7_double_negation(self):
        v, _ = lint("1. 회개하지 않을 수 없음")
        self.assertIn("STE-7", rules(v))

    def test_ste8_bad_markers(self):
        for line in ["      - 네 번째 단계를 씀", "(1) 괄호 번호를 씀", "① 원 번호를 씀", "### 하위 제목"]:
            v, _ = lint(line)
            self.assertIn("STE-8", rules(v), line)

    def test_ste1_candidate_not_violation(self):
        v, c = lint("1. 아버지가 달려가고 아들을 안음")
        self.assertEqual(rules(c), [])  # '가고 '는 후보 목록에 없음
        v, c = lint("1. 아버지가 달려가며 아들을 안음")
        self.assertEqual(v, [])
        v, c = lint("1. 아버지가 용서하며 잔치를 베풂")
        self.assertEqual(rules(c), ["STE-1"])
        self.assertEqual(v, [])

    def test_header_block_not_linted(self):
        found = L.lint_text(["# 제목", "- 요지: 매우 길고 종결도 자유로운 머리 정보 줄이다 " * 3, "## Ⅰ 도입 [구조]"], CFG, {})
        self.assertEqual(found, [])

    def test_file_without_slot_heading_is_flagged(self):
        found = L.lint_text(["# 제목", "### Ⅰ 도입", "1. 떠났다"], CFG, {})
        self.assertEqual(rules(found), ["STE-8"])

    def test_bom_first_line(self):
        found = L.lint_text(["﻿## Ⅰ 도입 [구조]", "1. 떠났다"], CFG, {})
        self.assertIn("STE-3", rules(found))

    def test_nested_and_unclosed_tags(self):
        v, _ = lint("1. 통념을 제시함 [수사: 통념 [A] 제시]")
        self.assertEqual(v, [])
        v, _ = lint("1. 통념을 제시함 [변형: 순서 바뀜")
        self.assertEqual(v, [])

    def test_marker_without_space(self):
        v, _ = lint("1.은혜를 받았다")
        self.assertIn("STE-3", rules(v))

    def test_ste8_indentation_depth(self):
        cases = {
            ("1. 첫 항목임", "   가. 둘째 단계임", "      나. 넷째 단계로 들여씀"): True,
            ("1. 첫 항목임", "   가. 둘째 단계임", "         1. 깊은 번호임"): True,
            ("   가. 1. 없이 나온 항목임",): True,
            ("1. 첫 항목임", "가. 들여쓰지 않은 항목임"): True,
            ("1. 첫 항목임", "   가. 바른 항목임", "   나. 바른 항목임", "2. 다음 항목임"): False,
        }
        for body, expect in cases.items():
            v, _ = lint(*body)
            self.assertEqual("STE-8" in rules(v), expect, body)

    def test_ste4_more_passive_forms(self):
        for s in ["1. 은혜가 나뉘어짐", "1. 우상이 만들어짐", "1. 말씀이 되어짐"]:
            v, _ = lint(s)
            self.assertIn("STE-4", rules(v), s)
        v, _ = lint("1. 말씀을 알게 됨")
        self.assertNotIn("STE-4", rules(v))

    def test_ste5_multichar_synonym(self):
        v, _ = lint("1. 양자 비교로 설득함", glossary=GLOSSARY)
        self.assertIn("STE-5", rules(v))

    def test_ste3_english_or_number_ending(self):
        for s in ["1. 루이스를 인용함 C. S. Lewis", "1. 장 수는 7"]:
            v, _ = lint(s)
            self.assertIn("STE-3", rules(v), s)

    def test_ste7_more_forms(self):
        v, _ = lint("1. 회개하지 않으면 안 됨")
        self.assertIn("STE-7", rules(v))

    def test_code_block_not_linted(self):
        v, _ = lint("```", "1. 떠났다", "```")
        self.assertEqual(v, [])


class TestCli(unittest.TestCase):
    def test_cli_exit_codes_and_json(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = L.main([str(FIX / "good_outline.md"), "--glossary", str(FIX / "glossary_profile.md"), "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(buf.getvalue())["summary"]["violation_count"], 0)

    def test_cli_bad_file_exit1_and_rules(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = L.main([str(FIX / "bad_outline.md"), "--glossary", str(FIX / "glossary_profile.md"), "--json"])
        self.assertEqual(code, 1)
        found = {v["rule"] for v in json.loads(buf.getvalue())["violations"]}
        self.assertEqual(found, {"STE-2", "STE-3", "STE-4", "STE-5", "STE-6", "STE-7", "STE-8"})

    def test_cli_directory_and_text_output(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = L.main([str(FIX)])
        self.assertEqual(code, 1)  # bad_outline.md 포함
        self.assertIn("검사 파일", buf.getvalue())

    def test_cli_bad_glossary_path(self):
        with redirect_stdout(io.StringIO()), unittest.mock.patch("sys.stderr", new=io.StringIO()):
            self.assertEqual(L.main([str(FIX / "good_outline.md"), "--glossary", "/no/such.md"]), 2)

    def test_cli_missing_path(self):
        with redirect_stdout(io.StringIO()), unittest.mock.patch("sys.stderr", new=io.StringIO()):
            self.assertEqual(L.main(["/no/such/file.md"]), 2)


import unittest.mock  # noqa: E402

ARG_HEAD = ["# 시험", "- 본문: 눅 15장", "- 스타일: 논증", "", "## Ⅰ 도입 [구조]"]


def lint_arg(*body: str):
    found = L.lint_text(ARG_HEAD + list(body), CFG, {})
    return [f for f in found if f.kind == "violation"]


class TestArgumentStyle(unittest.TestCase):
    def test_template_example_passes(self):
        lines = (FIX / "good_argument_outline.md").read_text(encoding="utf-8").splitlines()
        v = [f for f in L.lint_text(lines, CFG, {}) if f.kind == "violation"]
        self.assertEqual(v, [], [f"{f.line} {f.rule} {f.text}" for f in v])

    def test_four_levels_allowed(self):
        v = lint_arg("1. 통념 왈: 둘째 아들만 탕자임", "   1) 전통 해석을 따름", "      - 2016년 알파고가 바둑 대국에서 이김")
        self.assertEqual(v, [], [f"{f.rule} {f.detail}" for f in v])

    def test_question_ending_allowed(self):
        self.assertEqual(lint_arg("1. 그렇다면, 맏아들은 곁에 있었는가?"), [])

    def test_question_ending_not_allowed_in_default_style(self):
        v, _ = lint("1. 그렇다면, 맏아들은 곁에 있었는가?")
        self.assertIn("STE-3", rules(v))

    def test_evidence_length_60(self):
        ok = "      - " + "가" * 58 + "함"
        self.assertEqual(lint_arg("1. 주장함", "   1) 논점임", ok), [])
        long = "      - " + "가" * 60 + "함"
        self.assertIn("STE-2", rules(lint_arg("1. 주장함", "   1) 논점임", long)))
        self.assertIn("STE-2", rules(lint_arg("1. " + "가" * 40 + "함")))

    def test_ganada_is_violation(self):
        self.assertIn("STE-8", rules(lint_arg("1. 주장함", "   가. 하위 논점임")))

    def test_order_and_indent(self):
        self.assertIn("STE-8", rules(lint_arg("   1) 1. 없이 나온 논점임")))
        self.assertIn("STE-8", rules(lint_arg("1. 주장함", "      - 1) 없이 나온 근거임")))
        self.assertIn("STE-8", rules(lint_arg("1. 주장함", "   1) 논점임", "   - 덜 들여 쓴 근거임")))
        self.assertIn("STE-8", rules(lint_arg("1. 주장함", "1) 들여 쓰지 않은 논점임")))
        # 새 1. 이 나오면 앞 1) 은 이어지지 않음
        self.assertIn("STE-8", rules(lint_arg("1. 주장함", "   1) 논점임", "2. 다음 주장임", "      - 근거임")))


if __name__ == "__main__":
    unittest.main()
