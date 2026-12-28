"""长期记忆：学生自己打开才有。记住每一篇哪几句卡过、漏了哪些字、哪种帮助有用，下次提前提醒，并安排复习。

- 存在数据库里，每个学生一份，不存学生的原话、声音和姓名。可以随时关掉或清空。
- 只在“辅助记忆”里提醒。测试模式的作答不受它影响，免得测不出真实水平。
- 只记成绩和错字，不替学生下“聪明、粗心”之类的结论。"""
from datetime import date, timedelta

DAYS = [1, 3, 7, 15, 30]  # 全对一次，间隔就拉长一档；有没背对的，明天再来。间隔是经验值，没有用真实学生验证过
KEEP = 500  # 练习历史最多留这么多次
key = lambda p: p["title"] + "｜" + (p.get("author") or "") + "｜" + p["original"][:6]


class Memory:
    def __init__(self, store=None):
        """store 是 db.Student；为空时只放在内存里，不保存。"""
        self.store = store
        self.data = store.load() if store else dict(on=False, poems={})

    @property
    def on(self):
        return self.data["on"]

    def switch(self, on):
        self.data["on"] = bool(on)
        self._save()

    def clear(self):
        """清空并关闭，库里的也删掉。"""
        self.data = dict(on=False, poems={})
        if self.store:
            self.store.clear()

    def _save(self):
        if self.store:
            self.store.save(self.data)

    def add(self, practice, today=None):
        """一次练习做完了，记下来。"""
        if not self.on:
            return
        today, poem, lesson = today or date.today(), practice.p, practice.lesson()
        old = self.data["poems"].get(key(poem) + "｜" + practice.task, dict(level=-1, last="", lines={}))
        self.data["log"] = (self.data.get("log") or [])[-(KEEP - 1):] + [dict(  # 报告用。lines 里背对一次就删了，看不出“经常错”，所以另外记一份
            date=today.isoformat(), key=key(poem), title=poem["title"], task=practice.task, mode=practice.mode, total=len(practice.items),
            missed={str(k): dict(chars=x["chars"], word=x["word"], text=practice.items[k]) for k, x in lesson["lines"].items() if x["missed"]})]
        lines = dict(old["lines"])
        for k, x in lesson["lines"].items():
            was = lines.get(str(k), dict(times=0))
            if x["missed"]:
                lines[str(k)] = dict(times=was["times"] + 1, chars=x["chars"], word=x["word"], worked=x["worked"] or was.get("worked", ""))
            elif lesson["right"] or practice.mode == "test":  # 这次自己做对了，就不再提醒
                lines.pop(str(k), None)
        level = min(old["level"] + (old["last"] != today.isoformat()), len(DAYS) - 1) if lesson["right"] else 0
        level = max(level, 0)
        self.data["poems"][key(poem) + "｜" + practice.task] = dict(title=poem["title"], task=practice.task, level=level, last=today.isoformat(),
                                                             due=(today + timedelta(days=DAYS[level])).isoformat(), lines=lines)
        self._save()

    def past(self, passage, task):
        """这一篇以前的情况：{第几句: 记录}。没开就什么都没有。"""
        x = self.data["poems"].get(key(passage) + "｜" + task) if self.on else None
        return {int(k): v for k, v in x["lines"].items()} if x else {}

    def due(self, today=None):
        """该复习的篇目，最该复习的在前。"""
        now = (today or date.today()).isoformat()
        rows = sorted(self.data["poems"].items(), key=lambda e: e[1]["due"]) if self.on else []
        return [dict(title=x["title"], task=x["task"], key=k.rsplit("｜", 1)[0], last=x["last"], weak=len(x["lines"])) for k, x in rows if x["due"] <= now]


def remind(x):
    """看原文时的一句提醒。原文就在眼前，说出漏的字不算泄题。"""
    if not x:
        return ""
    return f"上次这一句没记牢的是“{x['chars']}”，这次多看一眼。" if x.get("chars") else "上次这一句卡住过，这次多读一遍。"


def tell(x):
    """说给 agent 听的一句。"""
    if not x:
        return ""
    return f"他以前在这一句卡住过 {x['times']} 次" + (f"，问题在“{x['chars'] or x['word']}”" if x.get("chars") or x.get("word") else "") + (f"，那次用“{x['worked']}”后做对了" if x.get("worked") else "")
