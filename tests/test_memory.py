"""长期记忆和对外工具，不需要模型。"""
import json, subprocess, sys, unittest
from datetime import date
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import serve
from harness import db, memory, report
from harness.modes import Practice
from test_harness import Fake

LIB = serve.LIB["recite"]
I = next(i for i, p in enumerate(LIB) if p["title"] == "次北固山下")
P = LIB[I]
D = date(2026, 12, 25)


def test_done(text):
    s = Practice(P, "test", "recite", agent=True)
    s.submit(text); s.review(text)
    for _ in range(40):
        if s.phase == "done":
            return s
        s.answer(s.items[s.current])
    raise AssertionError("没有结束")


class Memory(unittest.TestCase):
    def setUp(self):
        self.db = db.DB()
        self.addCleanup(self.db.close)
        self.me = db.Student(self.db, "AAAA2222")

    def dump(self):
        return "\n".join(self.db.con.iterdump())

    def on(self):
        m = memory.Memory(self.me)
        m.switch(True)
        return m

    def test_off_by_default_and_nothing_written(self):
        m = memory.Memory(self.me)
        m.add(test_done("不会"), D)
        self.assertFalse(m.on or self.me.exists() or m.past(P, "recite") or m.due(D))

    def test_remembers_missing_chars_not_words_said(self):
        m, said = self.on(), P["original"].replace("海日生", "海日升")
        m.add(test_done(said), D)
        past = memory.Memory(self.me).past(P, "recite")
        self.assertEqual([x["chars"] for x in past.values()], ["生"])
        self.assertNotIn("海日升", self.dump())

    def test_review_dates_grow_and_reset(self):
        m, due = self.on(), lambda: next(iter(m.data["poems"].values()))["due"]
        m.add(test_done(P["original"]), D)
        self.assertEqual(due(), "2026-12-26")
        m.add(test_done(P["original"]), D)  # 同一天再做一次，不拉长
        self.assertEqual(due(), "2026-12-26")
        self.assertFalse(m.due(D))
        m.add(test_done(P["original"]), date(2026, 12, 26))
        self.assertEqual(due(), "2026-12-29")
        m.add(test_done(P["original"][:20]), date(2026, 12, 29))
        self.assertEqual(due(), "2026-12-30")
        self.assertTrue(m.past(P, "recite"))
        m.add(test_done(P["original"]), date(2026, 12, 30))  # 自己背对了，就不再提醒
        self.assertFalse(m.past(P, "recite"))

    def test_clear_empties_database(self):
        m = self.on()
        m.add(test_done("不会"), D)
        m.clear()
        self.assertFalse(m.on or m.data["poems"] or "次北固山下" in self.dump())

    def test_same_after_reload(self):
        m = self.on()
        for d, said in ((D, P["original"].replace("海日生", "海日升")), (date(2026, 12, 26), "不会")):
            m.add(test_done(said), d)
        self.assertEqual(memory.Memory(self.me).data, m.data)

    def test_reminder_in_assist_only(self):
        a = serve.App(store=self.me)
        a.remember(dict(do="on"))
        a.start(dict(mode="test", task="recite", passage=I))
        said = P["original"].replace("客路", "客道")
        a.act(dict(do="submit", text=said)); a.act(dict(do="review", text=said))
        while a.practice.phase != "done":
            a.act(dict(do="answer", text=a.practice.items[a.practice.current]))
        a.start(dict(mode="test", task="recite", passage=I))
        self.assertFalse(a.practice.past)
        a.start(dict(mode="assist", task="recite", passage=I))
        self.assertNotIn("past", a.state()["practice"])
        a.act(dict(do="ready"))
        self.assertIn("“路”", a.state()["practice"]["past"])
        a.act(dict(do="ready"))
        self.assertNotIn("past", a.state()["practice"])  # 遮住以后，提醒也收起来

    def test_agent_hears_the_past(self):
        c = Fake(dict(thought="t", intent="求助", action="想画面", line="没有提到"))
        s = Practice(P, "assist", "recite", c, agent=True, past={0: dict(times=2, chars="路", word="", worked="联想")})
        s.ready(); s.ready(); s.step("想不起来了")
        self.assertIn("卡住过 2 次", c.seen[0][1]["content"])


class Report(unittest.TestCase):
    """学习报告和复习计划：全部由代码计算。"""
    def setUp(self):
        self.m = memory.Memory()
        self.m.switch(True)

    def build(self, today):
        return report.build(self.m.data, lambda x: serve.AT[x["task"]].get(x["key"]), today)

    def test_often_wrong_survives_a_right_answer(self):
        bad = P["original"].replace("海日生", "海日升")
        for d, said in ((25, bad), (26, P["original"]), (27, bad), (28, P["original"])):
            self.m.add(test_done(said), date(2026, 12, d))
        r = self.build(date(2026, 12, 28))
        self.assertEqual([(x["text"], x["missed"], x["seen"], x["fixed"], x["chars"]) for x in r["weak"]], [("海日生残夜", 2, 4, True, "生")])
        self.assertEqual((r["times"], r["days"], r["recall"][0]["right"], r["recall"][0]["total"]), (4, 4, 23, 24))
        self.assertNotIn("升", json.dumps(self.m.data, ensure_ascii=False))  # 不留学生的原话

    def test_fixed_single_slip_is_not_often(self):
        self.m.add(test_done(P["original"].replace("海日生", "海日升")), D)
        self.assertEqual(len(self.build(D)["weak"]), 1)
        self.m.add(test_done(P["original"]), date(2026, 12, 26))
        self.assertFalse(self.build(D)["weak"])

    def test_plan_follows_the_real_rule(self):
        """计划推算的日子，要和真的每次都做对时记下的日子一样。"""
        self.m.add(test_done(P["original"]), D)
        days = [d["date"] for d in self.build(D)["plan"]]
        self.assertEqual(days, ["2026-12-26", "2026-12-29", "2027-01-05", "2027-01-20"])
        for x in days:
            self.assertEqual(next(iter(self.m.data["poems"].values()))["due"], x)
            self.m.add(test_done(P["original"]), date.fromisoformat(x))

    def test_overdue_moves_to_today_and_days_are_capped(self):
        for i in range(7):
            k = memory.key(LIB[i]) + "｜recite"
            self.m.data["poems"][k] = dict(title=LIB[i]["title"], task="recite", level=0, last="2026-12-01", due="2026-12-02", lines={})
        p = self.build(D)["plan"]
        self.assertEqual(([len(d["items"]) for d in p[:2]], p[0]["date"], p[0]["items"][0]["late"]), ([5, 2], "2026-12-25", 23))
        self.assertTrue(all(len(d["items"]) <= 5 for d in p))

    def test_assist_does_not_count_as_recall(self):
        self.m.add(test_done(P["original"]), D)
        self.m.data["log"].append(dict(self.m.data["log"][0], date="2026-12-30", mode="assist"))
        self.assertFalse(self.build(date(2026, 12, 30))["recall"])

    def test_old_file_and_sample(self):
        self.assertEqual(report.build(dict(on=True, poems={}), lambda x: 0, D)["times"], 0)  # 以前的文件没有 log
        a = serve.App()
        self.assertTrue(a.report(True)["weak"] and a.report(True)["sample"])
        self.assertEqual(a.memory.data["poems"], {})  # 看示例不碰真实记录


class Mcp(unittest.TestCase):
    def test_real_process(self):
        ask = [dict(id=1, method="initialize", params=dict(protocolVersion="2025-06-18")), dict(method="notifications/initialized"), dict(id=2, method="tools/list"),
               dict(id=3, method="tools/call", params=dict(name="check_recital", arguments=dict(title="次北固山下", text=P["original"].replace("海日生", "海日升")))),
               dict(id=4, method="tools/call", params=dict(name="recall_card", arguments=dict(title="没有这篇", line="x"))),
               dict(id=5, method="tools/call", params=dict(name="find_learned", arguments=dict(title="次北固山下"))), dict(id=6, method="nope")]
        out = subprocess.run([sys.executable, str(ROOT / "mcp_server.py")], input="".join(json.dumps(dict(jsonrpc="2.0", **x), ensure_ascii=False) + "\n" for x in ask) + "{\n", capture_output=True, encoding="utf-8", timeout=30)
        rows = [json.loads(x) for x in out.stdout.splitlines()]
        self.assertEqual([r["id"] for r in rows], [1, 2, 3, 4, 5, 6, None])
        self.assertEqual(len(rows[1]["result"]["tools"]), 3)
        self.assertEqual(json.loads(rows[2]["result"]["content"][0]["text"])["背对"], 7)
        self.assertTrue(rows[3]["result"]["isError"] and rows[4]["result"]["isError"])
        self.assertIn("error", rows[5])


if __name__ == "__main__":
    unittest.main()
