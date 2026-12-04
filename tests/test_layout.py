"""排法引擎单元测试（标准库 unittest）。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import layout


def ph(pid, speaker, text, seq=None):
    return {"id": pid, "speaker": speaker, "text": text,
            "seq": seq if seq is not None else pid}


def bb(bid, speaker, width, max_lines):
    return {"id": bid, "speaker": speaker, "width": width,
            "max_lines": max_lines}


class WrapTest(unittest.TestCase):
    def test_wrap_and_line_count(self):
        self.assertEqual(layout.wrap_one("abcdefg", 3),
                         ["abc", "def", "g"])
        self.assertEqual(layout.phrase_line_count("abcdefg", 3), 3)
        self.assertEqual(layout.phrase_line_count("abcdef", 3), 2)
        self.assertEqual(layout.phrase_line_count("你好", 6), 1)

    def test_group_fits_speaker_and_capacity(self):
        a = ph(1, "甲", "一二三四五六七")
        b = bb(1, "甲", 6, 2)  # 7 字折 2 行，可放
        self.assertTrue(layout.group_fits(b, [a]))
        b2 = bb(2, "甲", 6, 1)  # 行数上限 1，放不下
        self.assertFalse(layout.group_fits(b2, [a]))
        b3 = bb(3, "乙", 7, 2)  # 说话人不同
        self.assertFalse(layout.group_fits(b3, [a]))
        self.assertFalse(layout.group_fits(b, []))  # 气泡不能空
        b4 = bb(4, "甲", 3, 2)  # 7 字折 3 行，超上限
        self.assertFalse(layout.group_fits(b4, [a]))

    def test_old_lines_still_valid(self):
        group = [ph(1, "甲", "abcdef")]
        old = [{"phrase_id": 1, "text": "abc"},
               {"phrase_id": 1, "text": "def"}]
        self.assertTrue(layout.old_lines_still_valid(
            group, old, width=3, max_lines=2))
        self.assertFalse(layout.old_lines_still_valid(
            group, old, width=2, max_lines=3))  # 旧行超新宽度
        self.assertFalse(layout.old_lines_still_valid(
            group, old, width=3, max_lines=1))  # 超行数上限
        bad = [{"phrase_id": 1, "text": "ab"},
               {"phrase_id": 1, "text": "xyz"}]  # 拼不回原文
        self.assertFalse(layout.old_lines_still_valid(
            group, bad, width=3, max_lines=2))


class PlanTest(unittest.TestCase):
    def setUp(self):
        # 甲两组（6 字、7 字），乙两组（6 字、7 字）
        self.phrases = [
            ph(1, "甲", "一二三四五六"),
            ph(2, "乙", "abcdef"),
            ph(3, "甲", "甲乙丙丁戊己庚"),
            ph(4, "乙", "ABCDEFG"),
        ]
        self.bubbles = [
            bb(10, "甲", 6, 3),
            bb(11, "乙", 6, 3),
            bb(12, "甲", 6, 3),
            bb(13, "乙", 6, 3),
        ]

    def test_plan_basic_assignment(self):
        r = layout.plan(self.phrases, self.bubbles)
        self.assertIsNotNone(r)
        self.assertEqual(r["assignments"][10], [1])
        self.assertEqual(r["assignments"][11], [2])
        self.assertEqual(r["assignments"][12], [3])
        self.assertEqual(r["assignments"][13], [4])
        # 7 字词组在 width=6 下折两行
        self.assertEqual([l["text"] for l in r["lines"][12]],
                         ["甲乙丙丁戊己", "庚"])
        # 每个词组各用一次
        used = [pid for ids in r["assignments"].values() for pid in ids]
        self.assertEqual(sorted(used), [1, 2, 3, 4])
        # 首次排版无旧排法，全部算变化
        self.assertTrue(all(r["changed"].values()))

    def test_plan_respects_order_and_speaker(self):
        # 把第二个气泡也改成甲：乙的词组无处可去
        bad_bubbles = [bb(10, "甲", 6, 3), bb(11, "甲", 6, 3),
                       bb(12, "甲", 6, 3), bb(13, "乙", 6, 3)]
        self.assertIsNone(layout.plan(self.phrases, bad_bubbles))

    def test_plan_more_bubbles_than_phrases(self):
        bubbles = self.bubbles + [bb(14, "甲", 6, 3)]
        self.assertIsNone(layout.plan(self.phrases, bubbles))

    def test_plan_grouping_two_phrases_one_bubble(self):
        phrases = [ph(1, "甲", "一二三四"), ph(2, "甲", "五六七八"),
                   ph(3, "乙", "abcd")]
        bubbles = [bb(10, "甲", 4, 2), bb(11, "乙", 4, 1)]
        r = layout.plan(phrases, bubbles)
        self.assertIsNotNone(r)
        self.assertEqual(r["assignments"][10], [1, 2])  # 同气泡放两组
        self.assertEqual(r["assignments"][11], [3])

    def test_min_change_prefers_kept_bubble(self):
        # 旧排法：气泡 10=[1], 11=[2], 12=[3], 13=[4]
        old = {
            10: {"phrase_ids": [1], "lines": [
                {"phrase_id": 1, "text": "一二三四五六"}]},
            11: {"phrase_ids": [2], "lines": [
                {"phrase_id": 2, "text": "abcdef"}]},
            12: {"phrase_ids": [3], "lines": [
                {"phrase_id": 3, "text": "甲乙丙丁戊己"},
                {"phrase_id": 3, "text": "庚"}]},
            13: {"phrase_ids": [4], "lines": [
                {"phrase_id": 4, "text": "ABCDEF"},
                {"phrase_id": 4, "text": "G"}]},
        }
        # 气泡 13 加宽到 7：旧断行仍有效（每行<=7 且 2 行<=3）
        bubbles = [bb(10, "甲", 6, 3), bb(11, "乙", 6, 3),
                   bb(12, "甲", 6, 3), bb(13, "乙", 7, 3)]
        r = layout.plan(self.phrases, bubbles, old)
        self.assertEqual(r["cost"], 0)
        self.assertEqual(r["changed"], {10: False, 11: False,
                                        12: False, 13: False})

    def test_resize_forces_new_break(self):
        old = {
            12: {"phrase_ids": [3], "lines": [
                {"phrase_id": 3, "text": "甲乙丙丁戊己"},
                {"phrase_id": 3, "text": "庚"}]},
        }
        # 气泡 12 改 width=4：旧行 6 字超出，断行必变
        bubbles = [bb(10, "甲", 6, 3), bb(11, "乙", 6, 3),
                   bb(12, "甲", 4, 3), bb(13, "乙", 6, 3)]
        phrases = [ph(1, "甲", "一二三四五六"), ph(2, "乙", "abcdef"),
                   ph(3, "甲", "甲乙丙丁戊己庚"), ph(4, "乙", "ABCDEFG")]
        r = layout.plan(phrases, bubbles, old)
        self.assertIsNotNone(r)
        self.assertTrue(r["changed"][12])
        self.assertEqual([l["text"] for l in r["lines"][12]],
                         ["甲乙丙丁", "戊己庚"])

    def test_min_change_with_reassignment(self):
        # 三个甲气泡变两个，仍要覆盖三个甲词组，必有气泡归属变化
        phrases = [ph(1, "甲", "一二"), ph(2, "甲", "三四"),
                   ph(3, "甲", "五六"), ph(4, "乙", "ab")]
        bubbles = [bb(10, "甲", 6, 3), bb(11, "甲", 6, 3),
                   bb(12, "乙", 6, 1)]
        old = {
            10: {"phrase_ids": [1], "lines": [{"phrase_id": 1, "text": "一二"}]},
            11: {"phrase_ids": [2], "lines": [{"phrase_id": 2, "text": "三四"}]},
            12: {"phrase_ids": [4], "lines": [{"phrase_id": 4, "text": "ab"}]},
        }
        r = layout.plan(phrases, bubbles, old)
        self.assertIsNotNone(r)
        # 气泡 12 不动；甲侧只能保住一个旧单组气泡，另一个变成双组
        self.assertFalse(r["changed"][12])
        self.assertEqual(r["cost"], 1)

    def test_diagnose_phrase_too_long(self):
        # 10 字词组按最宽气泡（每行 6 字）要折 2 行；气泡上限 1 行 → 放不下
        phrases = [ph(1, "甲", "一二三四五六七八九十")]
        bubbles = [bb(10, "甲", 6, 1)]
        self.assertIsNone(layout.plan(phrases, bubbles))
        diag = layout.diagnose(phrases, bubbles)
        self.assertEqual(diag["phrase"]["id"], 1)
        self.assertIn("行数上限", diag["reason"])

    def test_diagnose_speaker_without_bubble(self):
        phrases = [ph(1, "神秘人", "你好")]
        bubbles = [bb(10, "甲", 6, 3)]
        diag = layout.diagnose(phrases, bubbles)
        self.assertEqual(diag["phrase"]["id"], 1)
        self.assertIn("没有对应气泡", diag["reason"])

    def test_diagnose_capacity_exhausted(self):
        # 两个 2 字词组，气泡只允许 1 行且每行 2 字，只能放一组
        phrases = [ph(1, "甲", "一二"), ph(2, "甲", "三四")]
        bubbles = [bb(10, "甲", 2, 1)]
        self.assertIsNone(layout.plan(phrases, bubbles))
        diag = layout.diagnose(phrases, bubbles)
        self.assertIsNotNone(diag["phrase"])


if __name__ == "__main__":
    unittest.main()
