import json, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from harness import feedback
from harness.modes import Practice

POEMS = json.loads((ROOT / "data/library.json").read_text(encoding="utf-8"))["recite"]
P = next(p for p in POEMS if p["title"] == "悯农·其一")
MOON = "床前明月光，疑是地上霜。举头望明月，低头思故乡。"


def start(said):
    s = Practice(P, "test", "recite")
    s.submit(said)
    s.review(said)
    return s, s.log[-1]["text"]


class Feedback(unittest.TestCase):
    def test_wrong_poem_is_named(self):
        """用户试用时遇到的情况：要背《悯农》，背成了《静夜思》。"""
        s, say = start(MOON)
        for x in ("《静夜思》", "《悯农·其一》", "整首", "怎么改", "第一个字是“春”"):
            self.assertIn(x, say)
        self.assertTrue(s.view()["whole"])
        s.answer(P["original"])
        self.assertEqual((s.phase, s.status, s.round1[0]), ("done", ["对"] * 4, "有错"))

    def test_other_poem_with_the_same_title(self):
        self.assertIn("其二", start("锄禾日当午，汗滴禾下土。谁知盘中餐，粒粒皆辛苦。")[1])

    def test_still_blank_goes_back_to_reading(self):
        s, _ = start(MOON)
        s.answer("不会")
        self.assertEqual((s.phase, all(s.told)), ("done", True))
        self.assertIn("辅助记忆", s.view()["note"])

    def test_no_feedback_before_review(self):
        s = Practice(P, "test", "recite")
        s.submit(MOON)
        self.assertNotIn("静夜思", json.dumps(s.view(), ensure_ascii=False).replace(MOON, ""))

    def test_every_kind_says_where_and_how(self):
        cases = {"春种一粒米，秋收万颗子。四海无闲田，农夫犹饿死。": "第 5 个字“米”错了",
                 "春种一粒粟，秋收万颗子。四海闲田，农夫犹饿死。": "少了 1 个字",
                 "春种一粒粟，秋收万颗子。四海无闲田，农夫犹饿死了。": "多了“了”",
                 "春种一粒粟，秋收万颗子。农夫犹饿死。": "漏了",
                 "春种一粒粟，秋收万颗子。四海无闲田，低头思故乡。": "《静夜思》",
                 "秋收万颗子，春种一粒粟。四海无闲田，农夫犹饿死。": "顺序放错了"}
        for said, what in cases.items():
            s, say = start(said)
            self.assertIn(what, say)
            self.assertIn("怎么改", say)
            self.assertRegex(say, "第 [1-4] 小句")
            if "多了" not in what:  # 多字时引用的是学生自己的话，里面本来就有这一句
                self.assertNotIn(s.items[s.current], say)

    def test_second_try_gives_more_but_not_the_answer(self):
        s, first = start("春种一粒米，秋收万颗子。四海无闲田，农夫犹饿死。")
        s.answer("春种一粒米")
        self.assertIn("sù", s.question)
        self.assertNotIn("粟", s.question)

    def test_reciting_right_never_looks_like_another_poem(self):
        for p in POEMS:
            self.assertIsNone(feedback.other_poem(p["original"], p["original"]), p["title"])


if __name__ == "__main__":
    unittest.main()
