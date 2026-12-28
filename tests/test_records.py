import json, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "evals")]
try:
    import numpy  # noqa: F401
except ImportError:
    raise unittest.SkipTest("没装 numpy，跳过老师评分的统计")
import serve, export_rating, agreement, make_schedule, passages
from test_harness import Fake, judge
INFO = dict(code="s01", grade="初中", session="第一次", consent=True)
V = lambda *r: dict(verdicts=judge(*[("太阳落山", x) for x in r])["verdicts"])


class Records(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / "records"

    def app(self, client=None):
        return serve.App(client, folder=self.dir)

    def test_nothing_saved_without_joining(self):
        a = self.app()
        a.start(dict(mode="test", task="recite", passage=0))
        a.act(dict(do="submit", text="不会"))
        self.assertFalse(self.dir.exists())

    def test_name_or_missing_consent_is_refused(self):
        for bad in (dict(code="张三"), dict(code="13800001111"), dict(consent=False), dict(grade="三年二班")):
            a = self.app()
            self.assertRaises(ValueError, a.start, dict(mode="test", task="recite", passage=0, record=dict(INFO, **bad)))
            self.assertIsNone(a.practice)

    def test_retell_record_to_blind_sheet(self):
        i = next(i for i, p in enumerate(serve.LIB["retell"]) if p["title"] == "登鹳雀楼")
        a = self.app(Fake(V("一致", "没说到", "没说到"), V("一致", "说错", "没说到")))
        a.start(dict(mode="test", task="retell", passage=i, record=INFO))
        a.act(dict(do="submit", text="太阳落山了</script>"))
        a.act(dict(do="review", text="太阳落山了，黄河不流"))
        r = json.loads(next(self.dir.glob("*.json")).read_text(encoding="utf-8"))
        self.assertEqual((r["code"], r["first"], r["reviewed"]), ("S01", "太阳落山了</script>", "太阳落山了，黄河不流"))
        items, key = export_rating.collect([r])
        self.assertEqual({k["stage"] for k in key.values()}, {"round1", "selfcheck"})
        self.assertEqual(set(items[0]), {"id", "title", "original", "text", "points"})
        html = export_rating.write(items, key, "t", Path(self.tmp.name)).read_text(encoding="utf-8")
        self.assertNotIn("S01", html)
        self.assertNotIn(r["id"], html)
        self.assertEqual(html.count("</script>"), 1)


class Schedule(unittest.TestCase):
    def test_every_four_students_are_balanced(self):
        pairs = [("甲", "乙"), ("丙", "丁")]
        plan = make_schedule.make([f"S{i}" for i in range(16)], pairs, 2)
        cells = {}
        for v in plan.values():
            self.assertEqual(len({x["title"] for x in v}), 4)
            for a, b in (v[:2], v[2:]):
                self.assertNotEqual(a["style"], b["style"])
                c = (a["title"], a["style"])
                cells[c] = cells.get(c, 0) + 1
        self.assertEqual((len(cells), set(cells.values())), (8, {4}))

    def test_plan_decides_and_hides_group(self):
        with tempfile.TemporaryDirectory() as d:
            plan = {"S01": [dict(title="登鹳雀楼", style="plain"), dict(title="静夜思", style="guided")]}
            a = serve.App(Fake(*[V("一致", "一致", "一致")] * 2), folder=Path(d), plan=plan)
            go = lambda **k: a.start(dict(mode="assist", task="recite", passage=5, record=dict(INFO, **k)))
            go()
            self.assertEqual((a.practice.p["title"], a.practice.mode, a.practice.style), ("登鹳雀楼", "test", "plain"))
            self.assertNotIn("plain", json.dumps(a.state()))
            go()  # 没交卷，可以重新打开同一篇
            self.assertEqual(a.practice.p["title"], "登鹳雀楼")
            a.act(dict(do="submit", text="太阳落山"))
            self.assertRaises(serve.NotAllowed, go, session="隔天复测")
            go()
            self.assertEqual((a.practice.p["title"], a.practice.style), ("静夜思", "guided"))
            a.act(dict(do="submit", text="太阳落山"))
            self.assertRaises(serve.NotAllowed, go)
            self.assertRaises(serve.NotAllowed, go, session="隔天复测")  # 同一天
            for p in Path(d).glob("*.json"):
                r = json.loads(p.read_text(encoding="utf-8"))
                p.write_text(json.dumps(dict(r, started="2000-01-01 08:00:00")), encoding="utf-8")
            go(session="隔天复测")
            self.assertEqual(a.practice.p["title"], "登鹳雀楼")
            self.assertRaises(ValueError, go, session="隔天复测", consent=False)


class Passages(unittest.TestCase):
    @unittest.skipUnless((ROOT / "data/raw/chinese-poetry/poems.json").exists(), "没有下载原始诗词数据，跳过篇目审核")
    def test_import_checks(self):
        pt = lambda *s: [dict(src=x, ref="意思") for x in s]
        ok = dict(title="陋室铭", use="用", checked=True, original="山不在高，有仙则名。水不在深，有龙则灵。", points=pt("山不在高", "水不在深"))
        good, bad = passages.check(dict(teacher="A", passages=[ok, dict(ok, title="咏雪", checked=False), dict(ok, title="诫子书", points=pt("山不在高", "没有的句子")), dict(ok, title="虽有嘉肴", use="不用")]))
        self.assertEqual([p["title"] for p in good], ["陋室铭"])
        self.assertEqual(len(bad), 4)
        self.assertEqual(passages.check(dict(teacher="", passages=[ok]))[0], [])

    @unittest.skipUnless((ROOT / "data/raw/chinese-poetry/poems.json").exists(), "没有下载原始诗词数据，跳过篇目审核")
    def test_candidates_are_unused(self):
        used = {p["title"].split("（")[0] for p in serve.LIB["retell"]}
        self.assertFalse(used & {t for p in passages.PAIRS for t in p})


class Agreement(unittest.TestCase):
    def test_delayed_mastery(self):
        key, final = {}, {}
        def add(code, title, style, first, later):
            for ses, labs in (("第一次", first), ("隔天复测", later)):
                if labs:
                    i = code + title + ses
                    key[i] = dict(code=code, title=title, style=style, session=ses, stage="round1", scheduled=True)
                    final.update({(i, n + 1): x for n, x in enumerate(labs)})
        add("S1", "甲", "guided", ["说错", "一致", "含糊"], ["一致", "说错", "一致"])
        add("S1", "乙", "plain", ["说错", "没说到"], ["一致", "没说到"])
        add("S2", "甲", "plain", ["说错"], ["说错"])
        add("S2", "乙", "guided", ["说错"], None)
        m = agreement.delayed_mastery(final, key)
        self.assertEqual((m["points"], m["guided"], m["plain"], m["missing_retest"]), (dict(guided=2, plain=3), 1.0, .333, dict(guided=1, plain=0)))
        self.assertIsNone(agreement.delayed_mastery({}, {}))

    def test_kappa(self):
        self.assertEqual(agreement.kappa(list("aabb"), list("aabb")), 1)
        self.assertEqual(agreement.kappa(list("aabb"), list("abab")), 0)
        self.assertIsNone(agreement.kappa(list("aa"), list("aa")))

    def test_false_pass_uses_first_round_only(self):
        key = dict(x=dict(code="S1", stage="round1", system=["一致", "说错", "转老师"]), y=dict(code="S2", stage="round1", system=["一致", "没说到"]), z=dict(code="S1", stage="selfcheck", system=["一致"]))
        final = {("x", 1): "含糊", ("x", 2): "一致", ("x", 3): "一致", ("y", 1): "一致", ("y", 2): "没说到", ("z", 1): "说错"}
        m = agreement.system_metrics(final, key)
        self.assertEqual((m["points"], m["to_teacher"], m["false_pass"]["value"], m["false_fail"]["value"]), (5, 1, .5, .5))


if __name__ == "__main__":
    unittest.main()
