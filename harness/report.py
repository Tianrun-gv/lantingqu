"""学习报告：从长期记忆里的练习历史，算出常错的地方和复习计划。全部由代码计算，不用模型。

复习为什么先密后疏：刚学完忘得最快，之后越来越慢（Ebbinghaus，1885；Murre 与 Dros 2015 年重做，结果相近）。
那两次实验都只有一个人、背的是没有意义的音节，所以这里不推算“还记得百分之几”，只借用先密后疏这个规律。
具体的 1、3、7、15、30 天是经验值，没有用真实学生验证过。隔了几天还记得多少，用学生自己的测试成绩来看。"""
from datetime import date, timedelta

from .memory import DAYS, Memory, key

AHEAD, A_DAY, OFTEN = 30, 5, 2  # 计划排多少天；一天最多复习几篇，多的往后挪；错过几次算“常错”
GAPS = [(1, 1, "隔 1 天"), (2, 6, "隔 2 到 6 天"), (7, 13, "隔 7 到 13 天"), (14, 9999, "隔两周以上")]
day = date.fromisoformat


def weak(log):
    """常错的句子：错过几次、怎么错的、最近一次对了没有。还没改过来的、错得多的在前。"""
    rows = {}
    for e in log:
        for k, x in e["missed"].items():
            r = rows.setdefault((e["key"], e["task"], k), dict(title=e["title"], task=e["task"], key=e["key"], line=int(k), missed=0, whole=0, chars={}, word=""))
            r.update(missed=r["missed"] + 1, text=x["text"], word=x["word"] or r["word"])
            for c in x["chars"]:
                r["chars"][c] = r["chars"].get(c, 0) + 1
            r["whole"] += not x["chars"]
    for (k, task, line), r in rows.items():
        mine = [e for e in log if (e["key"], e["task"]) == (k, task)]
        r.update(seen=len(mine), fixed=line not in mine[-1]["missed"], last=mine[-1]["date"], chars="".join(sorted(r["chars"], key=lambda c: -r["chars"][c])))
    kept = [r for r in rows.values() if r["missed"] >= OFTEN or not r["fixed"]]  # 只错过一次、后来背对了的，不算常错
    return sorted(kept, key=lambda r: (r["fixed"], -r["missed"], r["title"], r["line"]))


def recall(log):
    """隔了几天，不看原文还能对几句。只算测试模式：辅助记忆先看过原文，不能说明还记得。"""
    out = {name: dict(name=name, right=0, total=0, times=0) for *_, name in GAPS}
    for i, e in enumerate(log):
        before = [x["date"] for x in log[:i] if (x["key"], x["task"]) == (e["key"], e["task"])]
        gap = (day(e["date"]) - day(before[-1])).days if before else 0
        name = next((n for a, b, n in GAPS if a <= gap <= b), None)
        if e["mode"] == "test" and name:
            r = out[name]
            r.update(right=r["right"] + e["total"] - len(e["missed"]), total=r["total"] + e["total"], times=r["times"] + 1)
    return [r for r in out.values() if r["times"]]


def plan(poems, today):
    """未来 30 天每天复习什么。第一次的日子是定下的，之后的按“每次都做对”往后推，做错了会变。"""
    todo = [dict(title=x["title"], task=x["task"], key=k.rsplit("｜", 1)[0], due=max(day(x["due"]), today), late=(today - day(x["due"])).days, level=x["level"], weak=len(x["lines"]), sure=True) for k, x in poems.items()]
    out = []
    for n in range(AHEAD):
        now = today + timedelta(days=n)
        ready = sorted((x for x in todo if x["due"] <= now), key=lambda x: (not x["sure"], -x["weak"], x["due"], x["title"]))
        rows = []
        for x in ready[:A_DAY]:
            rows.append(dict({k: x[k] for k in ("title", "task", "key", "weak", "sure")}, late=max(x["late"], 0) if x["sure"] else 0))
            x["level"] = min(x["level"] + 1, len(DAYS) - 1)
            x.update(due=now + timedelta(days=DAYS[x["level"]]), sure=False, weak=0)
        if rows:
            out.append(dict(date=now.isoformat(), items=rows))
    return out


def build(data, where, today=None):
    """where(一条记录) 返回这一篇在列表里的位置，列表里已经没有的返回 None，不再安排。"""
    today, log = today or date.today(), data.get("log") or []
    poems = {k: x for k, x in data["poems"].items() if where(dict(task=x["task"], key=k.rsplit("｜", 1)[0])) is not None}
    add = lambda r: dict({k: v for k, v in r.items() if k != "key"}, passage=where(r))
    rows = [add(r) for r in weak(log)]
    return dict(today=today.isoformat(), times=len(log), days=len({e["date"] for e in log}), poems=len({(e["key"], e["task"]) for e in log}),
                since=log[0]["date"] if log else None, often=OFTEN, weak=rows, recall=recall(log), a_day=A_DAY, steps=DAYS,
                plan=[dict(d, items=[add(x) for x in d["items"]]) for d in plan(poems, today)],
                recent=[dict(date=e["date"], title=e["title"], task=e["task"], mode=e["mode"], right=e["total"] - len(e["missed"]), total=e["total"]) for e in log[:-11:-1]])


def sample(lib, today=None):
    """示例报告：用同一套记录方法，记几次编出来的练习。"""
    from .modes import clauses
    today, m = today or date.today(), Memory()
    m.data["on"] = True
    story = [("静夜思", 16, {1: ""}), ("山行", 16, {0: "斜", 1: ""}), ("静夜思", 15, {}), ("山行", 15, {0: "斜"}), ("静夜思", 12, {}), ("山行", 11, {0: "斜", 3: "于"}), ("题西林壁", 9, {1: "各"}),
             ("山行", 10, {}), ("题西林壁", 8, {}), ("静夜思", 5, {}), ("次北固山下", 4, {2: "", 4: "残", 5: ""}), ("题西林壁", 4, {1: "各"}), ("山行", 3, {0: "径"}), ("次北固山下", 2, {4: "残"}), ("题西林壁", 1, {})]

    class Done:  # 只有记录时要用到的那几样
        task, mode = "recite", "test"

        def __init__(self, p, missed):
            self.p, self.items, self.missed = p, clauses(p["original"]), missed

        def lesson(self):
            return dict(right=not self.missed, lines={k: dict(missed=k in self.missed, chars=self.missed.get(k, ""), word="", worked="") for k in range(len(self.items))})

    for title, ago, missed in sorted(story, key=lambda x: -x[1]):
        m.add(Done(next(p for p in lib if p["title"] == title), missed), today - timedelta(days=ago))
    return m.data
