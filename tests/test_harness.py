"""不需要模型：用写好的回答检查 harness 的约束。运行：python -m unittest discover -s tests"""
import json, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from harness import arms

CASE = next(c for c in json.loads((ROOT / "evals" / "dev.json").read_text(encoding="utf-8")) if c["id"] == "P1-3")


class Fake:
    def __init__(self, *outs):
        self.outs, self.seen = list(outs), []

    def chat(self, messages, schema, max_tokens=0):
        self.seen.append(messages)
        out = self.outs.pop(0) if self.outs else None
        return out, dict(tokens=1, seconds=0.0, **({} if out else dict(error="空")))


def ask(k, q):
    return dict(thought="", action="ask", point=k, question=q)


def judge(*pairs):
    return dict(thought="", action="judge", verdicts={f"要点{i + 1}": dict(evidence=e, compare="", relation=r) for i, (e, r) in enumerate(pairs)})


GOOD = judge(("太阳落山了", "一致"), ("黄河的水一直流到海里去", "一致"), ("想看远一点就再上一层楼", "一致"))
kinds = lambda r: [t["kind"] for t in r["trace"]]


class Harness(unittest.TestCase):
    def test_ask_then_judge(self):
        r = arms.agent_free(Fake(ask(2, "黄河那边的水怎么样了？"), GOOD), CASE)
        self.assertEqual(r["verdicts"], [1, 1, 1])
        self.assertEqual(list(r["asked"]), ["1"])

    def test_leaking_question_is_replaced(self):
        r = arms.agent_free(Fake(ask(2, "黄河是流向大海吗？"), GOOD), CASE)
        self.assertIn("leak", kinds(r))
        self.assertEqual(r["asked"]["1"]["question"], arms.neutral(CASE, 1))

    def test_copying_reference_is_a_leak(self):
        self.assertTrue(arms.leaked(CASE, 0, "太阳是靠着山慢慢落下去吗？", [CASE["retell"]]))

    def test_fabricated_evidence_is_blocked(self):
        bad = judge(("太阳落山了", "一致"), ("黄河奔向东海", "一致"), ("想看远一点就再上一层楼", "一致"))
        r = arms.agent_free(Fake(*[bad] * 4), CASE)
        self.assertEqual(r["verdicts"], [None] * 3)

    def test_reciting_original_is_not_evidence(self):
        case = dict(CASE, retell=CASE["original"])
        r = arms.agent_free(Fake(*[judge(("白日依山尽", "一致"), ("黄河入海流", "一致"), ("更上一层楼", "一致"))] * 4), case)
        self.assertEqual(r["verdicts"], [None] * 3)

    def test_unclear_point_must_be_asked_first(self):
        vague = judge(("太阳落山了", "一致"), ("", "含糊"), ("想看远一点就再上一层楼", "一致"))
        r = arms.agent_free(Fake(vague, ask(2, "黄河那一句说的是什么？"), GOOD), CASE)
        self.assertEqual(kinds(r).count("gate"), 1)
        self.assertEqual(r["verdicts"], [1, 1, 1])

    def test_recited_words_do_not_unlock_leak(self):
        case = next(c for c in json.loads((ROOT / "evals" / "dev.json").read_text(encoding="utf-8")) if c["id"] == "P2-4")
        self.assertIn("守", arms.leaked(case, 1, "那农夫为什么守树桩呢？", [case["retell"]]))

    def test_same_point_not_asked_twice(self):
        r = arms.agent_free(Fake(ask(2, "黄河那一句呢？"), ask(2, "再说说黄河？"), GOOD), CASE)
        self.assertEqual(len(r["asked"]), 1)
        self.assertIn("gate", kinds(r))

    def test_split_agent_asks_only_open_points(self):
        J = lambda *p: dict(verdicts=judge(*p)["verdicts"])
        f = Fake(J(("太阳落山了", "一致"), ("黄河那边水也在流", "含糊"), ("想看远一点就再上一层楼", "一致")),
                 dict(thought="", action="ask", point=2, question="黄河是流向大海吗？"), J(("黄河的水一直流到海里去", "一致")))
        r = arms.agent(f, CASE)
        self.assertEqual((r["verdicts"], r["asked"]["1"]["question"]), ([1, 1, 1], arms.neutral(CASE, 1)))

    def test_split_agent_unsupported_pass_goes_to_teacher(self):
        J = lambda *p: dict(verdicts=judge(*p)["verdicts"])
        ok = ("太阳落山了", "一致"), ("想看远一点就再上一层楼", "一致")
        f = Fake(J(ok[0], ("黄河奔向东海", "一致"), ok[1]), J(("黄河奔向东海", "一致")), dict(thought="", action="finish"))
        self.assertEqual(arms.agent(f, CASE)["verdicts"], [1, None, 1])

    def test_model_failure_goes_to_teacher(self):
        for f in arms.ARMS.values():
            self.assertEqual(f(Fake(), CASE)["verdicts"], [None] * 3)

    def test_step_limit(self):
        r = arms.agent_free(Fake(*[ask(1, "太阳呢？")] * 20), CASE)
        self.assertEqual(r["verdicts"], [None] * 3)
        self.assertLessEqual(r["calls"], arms.MAX_CALLS)

    def test_leak_words_match_reference_topic(self):
        for n in ("dev", "test"):
            for c in json.loads((ROOT / "evals" / f"{n}.json").read_text(encoding="utf-8")):
                for k, p in enumerate(c["points"]):
                    self.assertEqual(arms.leaked(c, k, p["topic"], []), [], (c["id"], p["topic"]))


if __name__ == "__main__":
    unittest.main()
