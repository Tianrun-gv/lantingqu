import json, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from evals import build_graph
from harness import graph, tutor
from harness.modes import NotAllowed, Practice
from test_harness import Fake
from test_modes import D, J

LIB = json.loads((ROOT / "data/library.json").read_text(encoding="utf-8"))["retell"]
P = next(p for p in LIB if p["title"] == "静夜思")
SAID = "地上真的下霜了"
MISS = J((SAID, "说错"), ("", "没说到"))
DIAG = D("", "疑", "真的下霜了")
act = lambda name, **k: dict(thought="t", action=name, **k)


def start(*outs):
    s = Practice(P, "assist", "retell", Fake(*outs), agent=True)
    s.current = 1
    return s


class Tutor(unittest.TestCase):
    def test_only_lines_learned_before_with_the_same_meaning(self):
        look = lambda c, src, p, term=None: [f["诗句"] for f in graph.learned(c, src, p["original"], graph.limit(p["original"], term))]
        self.assertEqual(look("疑", "疑是地上霜", P), ["又疑瑶台镜"])  # 二年级的《望庐山瀑布》还没学
        self.assertEqual(look("疑", "疑是地上霜", P, 5), ["疑是银河落九天", "又疑瑶台镜"])  # 学到二年级下册，最近学的在前
        self.assertEqual(look("疑", "疑是地上霜", P, 2), [])  # 一年级上册的学生提前练：正在学的这一册不算学过
        self.assertNotIn("山重水复疑无路", look("疑", "疑是地上霜", P, 20))  # 同一个字，意思不同
        self.assertEqual(look("明", "床前明月光", P), [])  # 《出塞》四年级才学
        p = next(p for p in LIB if p["title"] == "郑人买履")
        self.assertIsNone(graph.limit(p["original"]))  # 课本里没有这一篇，不知道学到哪里就不引

    def test_never_cites_unlearned_for_any_passage_or_term(self):
        n, at = 0, {q["title"]: (q["term"], q["page"]) for q in graph.load()["poems"]}
        for p in LIB:
            for term in (None, *graph.TERMS):
                until = graph.limit(p["original"], term)
                for x in p["points"]:
                    for c in set(tutor.plain(x["src"])):
                        for f in graph.learned(c, x["src"], p["original"], until):
                            self.assertLess(at[f["篇名"]], tuple(until))
                            n += 1
        self.assertGreater(n, 100)

    def test_contextual_senses_and_missing_examples(self):
        def lookup(char, line):
            poem = next(p for p in graph.load()["poems"] if line in p["lines"])
            original = "".join(poem["lines"])
            return [x["诗句"] for x in graph.learned(char, line, original, graph.limit(original))]

        self.assertIn("泥融飞燕子", lookup("泥", "松间沙路净无泥"))
        self.assertEqual(lookup("餐", "唤渠朝餐歇半霎"), [])
        self.assertEqual(lookup("思", "悠悠我思"), ["不知秋思落谁家"])
        self.assertNotIn("小时不识月", lookup("月", "二月春风似剪刀"))
        self.assertIn("小时不识月", lookup("月", "湖光秋月两相和"))

    @unittest.skipUnless((ROOT / "data/raw/chinese-poetry/poems.json").exists(), "没有下载原始诗词数据，跳过图谱重建")
    def test_graph_file_matches_its_sources(self):
        self.assertEqual(json.loads(json.dumps(build_graph.build())), graph.load())

    def test_no_lookup_when_nothing_was_learned(self):
        s = Practice(P, "assist", "retell", Fake(MISS, DIAG, act("指错词", word="疑")), agent=True, term=2)
        s.current = 1
        s.step(SAID)
        self.assertNotIn("查诗", json.loads(s.client.seen[-1][1]["content"])["现在可以选的动作"])

    def test_looks_up_then_uses_the_line(self):
        s = start(MISS, DIAG, act("查诗", char="疑"), act("学过的诗", word="疑", line="又疑瑶台镜"))
        s.step(SAID)
        say = s.log[-1]
        self.assertEqual(say["move"], "学过的诗")
        self.assertIn("一年级上册的《古朗月行（节选）》里有一句“又疑瑶台镜”", say["text"])
        self.assertEqual([e["kind"] for e in s.steps], ["see", "tool", "act"])
        self.assertNotIn("steps", s.view())  # 想法里可能有答案，做完才给看

    def test_moves_open_step_by_step(self):
        can = lambda *m: tutor.allowed([dict(move=x, say="") for x in m], [], True)
        self.assertNotIn("二选一", can())
        self.assertNotIn("学过的诗", can())  # 没查到就不能用
        self.assertNotIn("讲解", can("指错词"))
        self.assertIn("二选一", can("指错词"))
        self.assertNotIn("指错词", can("指错词"))
        self.assertIn("讲解", can("指错词", "拆开说"))

    def test_fields_can_only_come_from_the_text(self):
        s = tutor.schema(["指错词", "联系上下文"], "疑是地上霜", ["床前明月光"], [], "疑")
        self.assertEqual(s["anyOf"][0]["properties"]["word"]["enum"], ["疑", "疑是"])
        self.assertEqual(s["anyOf"][1]["properties"]["line"]["enum"], ["床前明月光"])

    def test_bad_choice_is_blocked_then_replaced(self):
        s = start(MISS, DIAG, act("指错词", word="疑"), MISS, DIAG, act("二选一", word="疑", his="不知道", better="好像"), act("联系上下文", word="疑", line="床前明月光"))
        s.step(SAID); s.step(SAID)
        self.assertEqual(s.log[-1]["move"], "联系上下文")
        self.assertIn("blocked", [e["kind"] for e in s.steps])

    def test_model_failure_falls_back_to_fixed_guidance(self):
        s = start(MISS, DIAG)
        s.step(SAID)
        self.assertEqual(s.log[-1]["move"], "固定引导")
        self.assertIn("怎么改", s.log[-1]["text"])

    def test_three_guides_then_explain_then_move_on(self):
        one = lambda a: (MISS, DIAG, a)
        s = start(*one(act("指错词", word="疑")), *one(act("联系上下文", word="疑", line="床前明月光")), *one(act("二选一", word="疑", his="真的", better="好像")), MISS, DIAG, MISS, DIAG)
        for _ in range(5):
            s.step(SAID)
        self.assertEqual([m["move"] for m in s.log if m["who"] == "ai"], ["指错词", "联系上下文", "二选一", "讲解", "先放一放"])
        self.assertEqual(s.hints[1], 3)
        s.next(); s.next()
        self.assertTrue(s.view()["steps"])

    def test_test_mode_uses_agent_only_after_self_check(self):
        ok = [("床前有月光", "一致"), (SAID, "说错"), *[("抬头看月亮低头想家", "一致")] * (len(P["points"]) - 2)]
        s = Practice(P, "test", "retell", Fake(J(*ok), J(*ok), *[J(*ok)] * 4), agent=True)
        s.submit("床前有月光，地上真的下霜了，抬头看月亮低头想家")
        self.assertNotIn("log", s.view())
        s.status[1:] = ["说错"] + ["一致"] * (len(s.items) - 2)
        s.review(s.first)
        self.assertEqual((s.phase, s.current, s.steps), ("round2", 1, []))
        before = s.round1
        s.client = s.run.client = Fake(act("指错词", word="疑"))
        s.answer("疑是什么意思？")  # 求助：不评分，直接请 agent 决定下一步
        self.assertEqual((s.log[-1]["move"], s.status[1], s.telling, s.round1), ("指错词", "说错", False, before))
        s = Practice(P, "test", "retell", Fake(), agent=True)
        self.assertRaises(NotAllowed, s.step, "x")
        self.assertRaises(NotAllowed, s.hint)
        self.assertEqual(s.steps, [])


if __name__ == "__main__":
    unittest.main()
