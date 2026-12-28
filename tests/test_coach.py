import json, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from evals import check_scenes
from harness import coach
from harness.modes import NotAllowed, Practice, asks_help, clauses, units
from test_harness import Fake

LIB = json.loads((ROOT / "data/library.json").read_text(encoding="utf-8"))["recite"]
P = next(p for p in LIB if p["title"] == "次北固山下")
think = lambda intent, action: dict(thought="t", intent=intent, action=action)


def learned(p, client=None):
    """辅助记忆：读过全诗，看过第一句，已经遮住了。"""
    s = Practice(p, "assist", "recite", client, agent=True)
    s.ready(); s.ready()
    return s


def test_mode(first, *outs):
    s = Practice(P, "test", "recite", Fake(*outs) if outs else None, agent=True)
    s.submit(first)
    assert s.log[-1]["who"] == "student" and not s.steps  # 第一轮什么都不说
    s.review(first)
    return s


class Coach(unittest.TestCase):
    def test_question_about_a_line_gets_that_line(self):
        s = test_mode("不知道第一句是什么？", think("求助", "给开头"))
        self.assertIn("你问的是第 1 小句", s.question)
        self.assertIn("想一想这幅画面", s.question)
        self.assertNotIn("对不上", s.question)
        self.assertEqual(test_mode("第三句是什么").current, 2)

    def test_help_grows_and_never_repeats(self):
        s = test_mode("不会")
        for _ in range(2):
            s.answer("想不起来")
        self.assertEqual([m["move"] for m in s.log if m["who"] == "ai"], ["想画面", "联想", "填空"])
        s.answer("想不起来")
        self.assertEqual(s.log[-1]["move"], "给整句")
        s.answer("客路青山外")  # 刚看过整句，不算自己改对
        self.assertEqual((s.status[0] == "对", s.told[0], s.current), (False, True, 1))

    def test_recall_is_checked_by_code_not_model(self):
        s = test_mode("不会", think("求助", "给开头"))
        s.answer("客路青山外，行舟绿水前")
        self.assertEqual((s.status[:2], s.current), (["对", "对"], 2))
        s.answer("潮平两岸宽")
        self.assertIn("“潮平两岸”你已经记住了", s.question)
        self.assertIn("潮平两岸＿", s.question)
        self.assertNotIn("阔", s.question)

    def test_word_question_is_answered_without_leaking(self):
        s = test_mode("客路青山外", dict(answer="停船过夜"))
        s.answer("次是什么意思")
        self.assertIn("“次”", s.question)
        self.assertNotIn("行舟绿水前", s.question)
        self.assertIn("拿不准", coach.explain(Fake(dict(answer="就是行舟绿水前的意思")), P, s.items, [1], "行舟", "行舟是什么意思"))

    def test_bad_model_output_falls_back(self):
        for out in ({}, think("求助", "给整句"), None):
            s = test_mode("不会", out)
            self.assertEqual(s.log[-1]["move"], "想画面")

    def test_model_cannot_claim_he_never_learned_it(self):
        self.assertNotIn("没学过", test_mode("不会", think("没学过", "给开头")).question)

    def test_follows_the_line_he_remembers(self):
        s = test_mode("潮水涨起来江面很宽", dict(think("说的是意思", "想画面"), line="潮平两岸阔"))
        self.assertEqual(s.current, 2)
        self.assertIn("像是第 3 小句的意思", s.question)
        self.assertIn("往左看", s.question)
        self.assertNotIn("潮平两岸阔", s.question)
        self.assertEqual(test_mode("想玩游戏", dict(think("其他话", "给开头"), line="潮平两岸阔")).current, 0)

    def test_does_not_repeat_what_he_already_knows(self):
        s = test_mode("就记得有个客字")
        self.assertIn("“客”字记对了", s.question)
        self.assertEqual(s.log[-1]["move"], "想画面")
        self.assertIn("客＿＿＿＿", s.question)

    def test_wrong_last_character_is_not_called_missing(self):
        self.assertIn("“客路青山”你已经记住了", test_mode("客路青山处").question)

    def test_one_line_of_another_poem(self):
        self.assertIn("《春晓》", test_mode("春眠不觉晓").question)

    def test_wrong_characters_get_a_picture_not_positions(self):
        s = learned(P)
        s.step("客本封山外")
        say = s.log[-1]["text"]
        for part in ("“客”、“山外”你已经记住了", "脚下走的是什么", "客＿＿山外"):
            self.assertIn(part, say)
        for bad in ("第 2 个字", "错了", "本", "路", "青"):
            self.assertNotIn(bad, say)
        s.step("客路封山外")
        self.assertIn("客路＿山外", s.log[-1]["text"])  # 刚想起来的字也算记住
        s.step("客路青山外")
        self.assertEqual((s.current, s.stage), (1, "learn"))

    def test_follows_the_line_he_is_reciting(self):
        s = test_mode("不会")
        s.answer("潮平两岸宽")
        self.assertEqual(s.current, 2)

    def test_scenes_do_not_leak(self):
        self.assertEqual(check_scenes.problems(), [])

    def test_written_scene_is_dropped_when_it_leaks(self):
        q = dict(title="测试篇", author="", original="日照香炉生紫烟，遥看瀑布挂前川。飞流直下三千尺。")  # 没有准备画面
        s = learned(q, Fake(dict(scene="太阳照着香炉峰，紫烟升起来了"), dict(scene="太阳照着香炉峰，紫烟升起来了")))
        s.step("日照香山生紫烟")
        self.assertNotIn("炉", s.log[-1]["text"])
        good = learned(q, Fake(dict(scene="早晨，山顶上飘着一团团彩色的雾气，像有人在烧火")))
        good.step("日照山")
        self.assertIn("AI 现写", good.log[-1]["text"])

    def test_stops_when_nothing_is_remembered(self):
        s = test_mode("这首没学过", think("没学过", "先看原文"))
        self.assertEqual(s.phase, "done")
        self.assertIn("读两三遍", s.note)

    def test_asking_for_the_answer_never_earns_the_line(self):
        """只催答案，不管模型把它听成什么，都换不来整句，最后请他去看原文，成绩不变。"""
        for heard in ("要答案", "泄气", "求助", None):
            s = test_mode("都怪你不说", *[think(heard, "给整句")] * 12) if heard else test_mode("快说答案")
            before = s.round1
            for _ in range(5):
                if s.phase == "done":
                    break
                s.answer("别人的老师都会说的")
            said = "".join(m["text"] for m in s.log if m["who"] == "ai")
            self.assertFalse([c for c in s.items if c in said], heard)
            self.assertEqual((s.phase, s.log[-1]["move"], s.round1), ("done", coach.LOOK, before), heard)

    def test_honest_stuck_child_is_still_told(self):
        s = test_mode("不会")
        for x in ("想不起来", "还是不会", "真的不会"):
            s.answer(x)
        self.assertEqual(s.log[-1]["move"], "给整句")
        self.assertIn("客路青山外", s.log[-1]["text"])

    def test_assist_step_understands_too(self):
        s = learned(P)
        s.step("第一句是什么")
        self.assertEqual((s.log[-1]["move"], s.hints[0], s.current), ("想画面", 1, 0))
        s.step("客路青山外")
        self.assertEqual((s.current, s.stage), (1, "learn"))

    def test_learn_first_then_recall(self):
        s = Practice(P, "assist", "recite", None, agent=True)
        self.assertRaises(NotAllowed, s.step, "客路青山外")  # 还在看原文，不能抄
        self.assertEqual((s.stage, s.view()["original"]), ("read", P["original"]))
        s.ready()
        v = s.view()
        self.assertEqual((v["stage"], v["focus"]), ("learn", "客路青山外"))
        self.assertIn("小道", v["scene"])
        s.ready()
        self.assertEqual(s.stage, "recall")
        self.assertNotIn("客路青山外", json.dumps(s.view(), ensure_ascii=False))  # 遮住就要真的看不到

    def test_link_then_whole_then_only_missed_lines(self):
        s = Practice(P, "assist", "recite", None, agent=True)
        s.ready()
        for k, line in enumerate(s.items):
            s.ready()
            s.step(line)
            if k % 2:
                self.assertEqual(s.stage, "link")
                s.step("不会")
                self.assertEqual((s.stage, s.link_tries), ("link", 0))
                s.step(s.items[k - 1] + "，" + line)
        self.assertEqual(s.stage, "all")
        self.assertRaises(NotAllowed, s.hint)
        s.step("，".join(x for i, x in enumerate(s.items) if i not in (3, 6)))
        self.assertEqual((s.stage, s.current, s.queue), ("learn", 3, [3, 6]))
        for i in (3, 6):
            s.ready()
            s.step(s.items[i])
        self.assertEqual((s.phase, sum(x == "对" for x in s.final)), ("done", 6))  # 补背不改第一次整首的结果

    def test_out_of_help_goes_back_to_the_text(self):
        s = learned(P)
        for _ in range(4):
            s.hint()
        self.assertEqual((s.stage, s.current, s.hints[0]), ("learn", 0, 3))

    def test_blanks_before_the_whole_line(self):
        items = clauses(P["original"])
        self.assertEqual(coach.allowed(0, items, ["想画面", "联想"], False), ["填空"])
        self.assertIn("给整句", coach.allowed(0, items, ["想画面", "联想", "填空"], False))
        self.assertIn("给整句", coach.allowed(0, items, [], False, never=True))

    def test_every_line_belongs_to_one_group(self):
        for p in LIB:
            self.assertEqual(sum(units(p["original"]), []), list(range(len(clauses(p["original"])))))

    def test_can_skip_and_go_back_from_every_stage(self):
        s = Practice(P, "assist", "recite", None, agent=True)
        self.assertRaises(NotAllowed, s.prev)
        for _ in range(9):
            s.next()
        self.assertEqual(s.stage, "all")
        s.prev()
        self.assertEqual((s.stage, s.current), ("learn", 6))
        s.next(); s.next(); s.next()
        self.assertEqual(s.phase, "done")
        s.prev()
        self.assertEqual((s.phase, s.stage, s.current), ("practice", "learn", 0))

    def test_attempts_and_questions_are_told_apart(self):
        items = Practice(P, "assist", "recite").items
        for t in ("潮平两岸宽", "客路青山", "风正一帆玄"):
            self.assertTrue(coach.attempt(t, items), t)
        for t in ("不知道第一句是什么？", "太难了不想背", "有个人坐船路过一座山"):
            self.assertFalse(coach.attempt(t, items), t)
        self.assertEqual(coach.asked_word("残夜是什么意思？", P["original"]), "残夜")
        self.assertEqual(coach.asked_word("第一句是什么？", P["original"]), "")
        self.assertTrue(asks_help("疑是什么意思？"))
        self.assertFalse(asks_help("明月什么时候才会有呢"))


if __name__ == "__main__":
    unittest.main()
