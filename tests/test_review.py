import json, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "evals")]
import serve, similarity
from harness import review
from harness.modes import NotAllowed
from test_harness import Fake
from test_modes import J

I = next(i for i, p in enumerate(serve.LIB["retell"]) if p["title"] == "登鹳雀楼")
ONE = J(("太阳落山", "一致"), ("黄河不流", "说错"), ("", "没说到"))


class Review(unittest.TestCase):
    def test_pasted_text_is_judged_point_by_point(self):
        a = serve.App(Fake(ONE))
        r = a.review(dict(passage=I, text="太阳落山，黄河不流"))
        self.assertEqual([p["suggestion"] for p in r["points"]], ["一致", "说错", "没说到"])
        self.assertEqual(r["points"][0]["evidence"], "太阳落山")
        self.assertIsNone(a.practice)  # 不动学生的练习

    def test_own_passage_is_one_point(self):
        r = serve.App(Fake(J(("从江陵出发", "说错")))).review(dict(title="早发白帝城", original="朝辞白帝彩云间", ref="早晨告别白帝城", text="从江陵出发"))
        self.assertEqual((len(r["points"]), r["points"][0]["suggestion"]), (1, "说错"))

    def test_bad_input_and_missing_model(self):
        self.assertRaises(NotAllowed, serve.App().review, dict(passage=I, text="x"))
        for b in (dict(passage=I, text=""), dict(passage=99, text="x"), dict(title="", original="a", ref="b", text="x"), dict(passage=I, text="字" * 501)):
            self.assertRaises(ValueError, serve.App(Fake()).review, b)

    def test_model_failure_goes_to_teacher(self):
        r = serve.App(Fake()).review(dict(passage=I, text="太阳落山"))
        self.assertEqual({p["suggestion"] for p in r["points"]}, {"转老师"})

    def test_last_practice_only_after_it_is_done(self):
        a = serve.App(Fake(ONE))
        a.start(dict(mode="test", task="retell", passage=I))
        self.assertIsNone(review.last(a.practice))
        a.act(dict(do="submit", text="太阳落山，黄河不流"))
        self.assertIsNone(review.last(a.practice))  # 自查和修订时也不给看
        a.practice.phase = "done"
        r = review.last(a.practice)
        self.assertEqual([p["suggestion"] for p in r["points"]], ["一致", "说错", "没说到"])
        self.assertEqual(r["text"], "太阳落山，黄河不流")

    def test_assist_shows_what_was_said_for_each_line(self):
        a = serve.App(Fake(J(("太阳落山", "一致"), ("", "没说到"), ("", "没说到"))))
        a.start(dict(mode="assist", task="retell", passage=I))
        a.act(dict(do="step", text="太阳落山"))
        a.act(dict(do="next")); a.act(dict(do="next"))
        r = review.last(a.practice)
        self.assertEqual([(p["said"], p["suggestion"]) for p in r["points"]], [("太阳落山", "一致"), ("", "没作答"), ("", "没作答")])


class Similarity(unittest.TestCase):
    def test_scores(self):
        rows = [dict(kind="等义", cosine=.9, relation="一致"), dict(kind="说反", cosine=.95, relation="说错"), dict(kind="漏说", cosine=.7, relation="一致")]
        s = similarity.score(rows)
        self.assertEqual((s["相似度"]["误放"], s["相似度"]["判对"], s["评分工具"]["误放"], s["评分工具"]["判对"]), (1, 2, 1, 2))

    def test_cases_are_complete(self):
        c = json.loads(similarity.FILE.read_text(encoding="utf-8"))
        self.assertEqual((len(c), sum(x["kind"] == "等义" for x in c)), (34, 10))


if __name__ == "__main__":
    unittest.main()
