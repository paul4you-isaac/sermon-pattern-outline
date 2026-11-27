import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import youtube_to_md as y  # noqa: E402

VTT = """WEBVTT
Kind: captions
Language: ko

00:00:01.000 --> 00:00:03.000 align:start position:0%
 
안녕하십니까<00:00:01.500><c> 여러분</c>

00:00:03.000 --> 00:00:03.010 align:start position:0%
안녕하십니까 여러분
 

00:00:03.010 --> 00:01:05.000 align:start position:0%
안녕하십니까 여러분
오늘<00:00:04.000><c> 본문은</c>

00:01:05.000 --> 00:01:08.000
누가복음 18장입니다

01:00:00.000 --> 01:00:02.000
광고입니다
"""


class T(unittest.TestCase):
    def test_parse_time(self):
        self.assertEqual(y.parse_time("23:30"), 1410)
        self.assertEqual(y.parse_time("1:02:03"), 3723)
        self.assertIsNone(y.parse_time(None))
        with self.assertRaises(ValueError):
            y.parse_time("23분")

    def test_rollup_dedup(self):
        cues = y.parse_vtt(VTT)
        self.assertEqual([c[1] for c in cues],
                         ["안녕하십니까 여러분", "오늘 본문은", "누가복음 18장입니다", "광고입니다"])

    def test_paragraphs_and_range(self):
        cues = y.parse_vtt(VTT)
        paras = y.to_paragraphs(cues, start=0, end=3000, para_sec=60)
        self.assertEqual(len(paras), 2)
        self.assertEqual(paras[1], (65, "누가복음 18장입니다"))
        self.assertEqual(y.to_paragraphs(cues, start=3600)[0][1], "광고입니다")
        self.assertEqual(y.to_paragraphs(cues, start=9999), [])

    def test_names(self):
        self.assertEqual(y.safe_name("정문의 삶을 살아라: 1/2"), "정문의_삶을_살아라_12")
        self.assertEqual(y.fmt_time(1410), "23:30")
        self.assertEqual(y.fmt_time(1412, always_hours=True), "00:23:32")

    def test_pick_track(self):
        self.assertEqual(y.pick_track({"subtitles": {"ko": []}, "automatic_captions": {"ko": []}}, "ko"), ("ko", False))
        self.assertEqual(y.pick_track({"automatic_captions": {"ko-orig": [], "ko": []}}, "ko"), ("ko-orig", True))
        self.assertEqual(y.pick_track({}, "ko"), (None, None))


if __name__ == "__main__":
    unittest.main()
