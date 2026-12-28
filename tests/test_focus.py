import importlib.util, os, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import serve
from harness import focus
from harness.modes import NotAllowed


def play(script, quiet=False, item=lambda t: "第 1 句", active=False):
    """script：每秒一个字符，1 看到正脸，0 没看到，- 没有画面。返回 (Focus, 提醒发生在第几秒)。"""
    now, saw = [0], [None]
    f, nudges = focus.Focus(quiet, look=lambda j: saw[0], clock=lambda: now[0]), []
    for t, c in enumerate(script):
        now[0], saw[0] = t, c == "1"
        if c != "-" and f.frame(b"", item(t), active):
            nudges.append(t)
    return f, nudges


class Rules(unittest.TestCase):
    def test_time_adds_up_and_short_blink_is_ignored(self):
        r = play("1" * 10 + "0" + "1" * 10)[0].report()
        self.assertEqual((r["total"], r["seen"], r["away"]), (20, 20, []))

    def test_away_is_counted_with_place(self):
        r = play("1" * 10 + "0" * 9 + "1" * 5, item=lambda t: "第 1 句" if t < 8 else "第 2 句")[0].report()
        self.assertEqual([x["item"] for x in r["away"]], ["第 2 句"])
        self.assertAlmostEqual(r["away"][0]["seconds"], 9, delta=1)
        self.assertEqual(play("1" * 10 + "0" * 4 + "1" * 5)[0].report()["away"], [])

    def test_nudges_once_per_line_only_when_idle(self):
        self.assertEqual(len(play("1" * 5 + "0" * 100)[1]), 1)
        self.assertEqual(play("1" * 5 + "0" * 100, active=True)[1], [])  # 低着头打字、说话都不打扰
        self.assertEqual(play("1" * 60)[1], [])

    def test_test_mode_never_nudges(self):
        self.assertEqual(play("0" * 300, quiet=True)[1], [])

    def test_gap_is_not_counted(self):
        r = play("1" * 12 + "-" * 60 + "1" * 5)[0].report()
        self.assertLessEqual(r["total"], 16)

    def test_too_short_gives_no_numbers(self):
        self.assertNotIn("seen", play("111")[0].report())


class Flow(unittest.TestCase):
    def app(self, **b):
        a = serve.App()
        a.start(dict(dict(mode="test", task="recite", passage=0), **b))
        return a

    def test_off_unless_asked(self):
        a = self.app()
        self.assertIsNone(a.focus)
        self.assertRaises(NotAllowed, a.watch, b"", False)

    def test_not_used_in_recorded_evaluation(self):
        with tempfile.TemporaryDirectory() as d:
            a = serve.App(folder=Path(d))
            a.start(dict(mode="test", task="recite", passage=0, camera=True, record=dict(code="S1", grade="初中", session="第一次", consent=True)))
            self.assertIsNone(a.focus)

    def test_nothing_shown_before_done_and_score_unchanged(self):
        poem = serve.LIB["recite"][0]["original"]
        a, b = self.app(camera=True), self.app()
        t = [0]
        a.focus = focus.Focus(True, look=lambda j: False, clock=lambda: t[0])
        for t[0] in range(60):
            self.assertEqual(a.watch(b"x", False), dict(nudge=False))
        self.assertNotIn("watched", a.state()["practice"])
        for x in (a, b):
            x.act(dict(do="submit", text=poem)); x.act(dict(do="review", text=poem))
        va, vb = a.state()["practice"], b.state()["practice"]
        self.assertEqual(va.pop("watched")["seen"], 0)
        self.assertEqual(va, vb)

    @unittest.skipUnless(all(importlib.util.find_spec(m) for m in ("cv2", "skimage")), "没装 opencv-python 和 scikit-image，跳过真实识别")
    def test_real_detector(self):
        import cv2, numpy as np, skimage
        jpg = lambda im: cv2.imencode(".jpg", im)[1].tobytes()
        man = cv2.imread(os.path.join(os.path.dirname(skimage.__file__), "data", "astronaut.png"))
        self.assertTrue(focus.look(jpg(man)))
        self.assertFalse(focus.look(jpg(np.full((480, 640, 3), 180, np.uint8))))
        for bad in (b"", b"not a picture", b"\xff\xd8broken"):
            self.assertRaises(ValueError, focus.look, bad)


if __name__ == "__main__":
    unittest.main()
