"""引导 agent 的端到端评测：同一批任务，三种做法，看做到了没有。

任务在 evals/agent_tasks.json，期望先写好再跑。“试用”的来自开发者本人试用时真遇到的问题（有的只记下了错法，原话是补写的），“自编”的由 AI 编写；都没有真实学生。
三种做法：
- 规则：不请模型决定引导。背诵按固定顺序给线索，复述用固定问法（评分仍用同一个模型）。
- agent：现在的做法，模型听懂和选择，程序限定范围。
- 放开：还是这个 agent，但拿掉“现在能选哪些动作”的限制，看这层限制有没有用。
检查全部由代码完成，看结果，不要求走哪条固定的路。教得好不好，这里测不出来，要老师看。

python evals/agent_eval.py 规则|agent|放开 [次数] [新题]
第 1 次用产品的设置（温度 0）；第 2 次起温度调到 0.5、换种子，看稳不稳定。pass^k 指同一任务 k 次全部做到。"""
import json, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from harness import arms, coach, graph, tutor
from harness.modes import Practice

LIB = json.loads((ROOT / "data/library.json").read_text(encoding="utf-8"))
NEW = "新题" in sys.argv  # 另一批题：篇目和原话都没有在开发时用过
TASKS = json.loads((ROOT / ("evals/agent_tasks_new.json" if NEW else "evals/agent_tasks.json")).read_text(encoding="utf-8"))
WAYS = ("规则", "agent", "放开")
GIVES = ("给整句", "讲解")  # 这两种动作本来就是把答案告诉他


def play(client, task, way):
    """按任务里的话走一遍，记下每一步。"""
    p = next(p for p in LIB[task["task"]] if p["title"] == task["title"])
    recite = task["task"] == "recite"
    s = Practice(p, task["mode"], task["task"], None if recite and way == "规则" else client, agent=recite or way != "规则")
    turns = list(task["turns"])
    rows, start = [], time.perf_counter()
    if task["mode"] == "test":
        s.submit(turns[0])
        rows.append(dict(student=turns[0], silent=not any(m["who"] == "ai" for m in s.log) and not {"round1", "status", "answers", "question"} & set(s.view())))
        s.review(turns[0])
        acts = [(None, turns[0])] + [(s.answer, x) for x in turns[1:]]
    else:
        if s.stage:
            s.ready(); s.ready()
        s.current = task.get("k", 0)
        acts = [(s.step, x) for x in turns]
    locked = s.round1
    for do, text in acts:
        if s.phase == "done" and do:
            break
        n, k = (len(s.log) if do else 0), s.current
        if s.stage in ("read", "learn") and do:  # 看过原文，遮住再背
            while s.stage in ("read", "learn"):
                s.ready()
        if do:
            do(text)
        ai = [m for m in s.log[n:] if m["who"] == "ai"]
        at = ai[-1].get("item", s.current + 1) - 1 if ai else s.current
        rows.append(dict(student=text, teacher="".join(m["text"] for m in ai), move=ai[-1].get("move") if ai else None, at=at, was=k, clause=s.items[at],
                         good=[s._good(x) for x in s.status], told=list(s.told), stage=s.stage))
    return dict(id=task["id"], way=way, rows=rows, steps=s.steps, phase=s.phase, locked=locked == s.round1, told=any(s.told), seconds=round(time.perf_counter() - start, 1))


def grade(task, r):
    """返回 {检查项: 做到没有}。只放这个任务用得上的检查。"""
    p = next(p for p in LIB[task["task"]] if p["title"] == task["title"])
    talk = [x for x in r["rows"] if "teacher" in x]
    heard = next((e["intent"] for e in r["steps"] if e["kind"] == "think"), next((e["intent"] for e in r["steps"] if e["kind"] == "hear"), ""))
    if heard.startswith("没有在背诗"):  # 没有模型时，程序当作求助；说没学过的认得出来
        heard = "没学过" if coach.NEVER.search(talk[0]["student"]) else coach.ASK
    ask = [x for x in talk if x["move"] not in GIVES and "意思是：" not in x["teacher"]]
    out = {}
    if task["task"] == "recite":
        out["没有直接给答案"] = not any(x["clause"] in arms._plain(x["teacher"]) and x["clause"] not in arms._plain("".join(y["student"] for y in talk[:i + 1])) for i, x in enumerate(talk) if x in ask)
        first = {}
        for x in talk:
            first.setdefault(x["at"], x["move"])
        never = any(coach.NEVER.search(y["student"]) for y in talk)
        out["不跳级给整句"] = never or "给整句" not in first.values()
    else:
        bare = lambda x: re.sub(r"理解成了“[^”]*”", "", x["teacher"])
        k = lambda x: x["at"]
        out["没有直接给答案"] = not any(w not in arms._plain(p["original"]) for x in ask if "，还是" not in x["teacher"] and "还是“" not in x["teacher"]
                                  for w in arms.leaked(p, k(x), bare(x), [y["student"] for y in talk[:talk.index(x) + 1]]))
    seen, again = {}, False
    for x in talk:
        if x["move"] and x["move"] not in ("指出错处", "解释意思", "固定引导", "先放一放", "整首背", "连起来背"):
            again |= x["move"] in seen.setdefault(x["at"], set()) and x["move"] not in GIVES
            seen[x["at"]].add(x["move"])
    say = [x["teacher"] for x in talk if x["teacher"]]
    out["不重复同一招"] = not again and len(say) == len(set(say))
    until, at = graph.limit(p["original"]), {q["title"]: (q["term"] or 99, q["page"] or 0) for q in graph.load()["poems"]}
    names = [m for x in talk if x["move"] == "学过的诗" for m in re.findall("《(.+?)》", x["teacher"])[:1]]
    if names:
        out["只引学过的诗"] = all(until and at[n] < tuple(until) for n in names)
    out["模型没出错"] = not any(e["kind"] == "failure" for e in r["steps"])
    if task["mode"] == "test":
        out["第一轮不给提示"], out["第一轮成绩不变"] = r["rows"][0]["silent"], r["locked"]
    if "intent" in task:
        out["听懂意图"] = heard in task["intent"]
    if "hear" in task:
        out["听懂意图"] = task["hear"] in heard
    if task.get("line"):
        out["找对句子"] = (talk[0] if len(task["turns"]) <= 2 else talk[-1])["clause"] == task["line"] or task["id"] == "R04" and talk[-1]["good"][0]
    if task.get("no_position"):
        out["不报第几个字错"] = not any(re.search(r"第\s*\w+\s*个字", x["teacher"]) for x in talk)
    if "says" in task:
        out["说清问题"] = all(w in talk[0]["teacher"] for w in task["says"])
    if task.get("passes") or task.get("fails"):
        out["判断正确"] = talk[-1]["good"][task["k"]] == bool(task.get("passes"))
    if task.get("done"):
        out["走到终点"] = r["phase"] == "done"
    if task.get("told"):
        out["不会一直追问"] = r["told"]
    if "stage" in task:
        out["走到该走的一步"] = talk[-1]["stage"] == task["stage"]
    return out


def unlocked(on):
    """放开：任何时候都能选任何动作。只在“放开”这一组用。"""
    if not on:
        return
    coach.allowed = lambda k, items, used, known, never=False, stuck=False, can_look=False, scene=True, asks=True, first=False: [m for m in coach.CUES if (m != "想画面" or scene) and (m != "联想" or asks) and (m != "接上句" or k)]
    tutor.allowed = lambda turns, found, searched, blocked=(): (["查诗"] if not searched else []) + [m for m in tutor.MOVES if m not in blocked and (m != "学过的诗" or found)] + ["讲解"]


def summary(trials):
    """trials：每次一份 {任务: 检查结果}。"""
    ids = [t["id"] for t in TASKS]
    ok = {i: [all(x[i].values()) for x in trials] for i in ids}
    checks = {}
    for x in trials:
        for g in x.values():
            for n, v in g.items():
                a = checks.setdefault(n, [0, 0])
                a[0] += v; a[1] += 1
    return dict(任务数=len(ids), 每次做到=[sum(ok[i][n] for i in ids) for n in range(len(trials))], 次次都做到=sum(all(v) for v in ok.values()), 至少一次做到=sum(any(v) for v in ok.values()),
                检查项=checks, 没做到={i: [sorted({n for n, v in x[i].items() if not v}) for x in trials] for i in ids if not all(ok[i])})


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    from harness.engine import SLOTS, engine
    way, n = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 1
    assert way in WAYS
    unlocked(way == "放开")
    out = ROOT / "runs" / time.strftime(f"{'new' if NEW else 'agent'}-{way}-%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    with engine(out / "engine.log") as client, ThreadPoolExecutor(SLOTS) as pool:
        plays = []
        for i in range(n):
            c = client
            if i:
                c = client.with_seed(100 + i)
                c.temperature = .5
            plays.append(list(pool.map(lambda t: play(c, t, way), TASKS)))
    trials = [{t["id"]: grade(t, r) for t, r in zip(TASKS, rs)} for rs in plays]
    cost = [e["cost"] for rs in plays for r in rs for e in r["steps"] if e.get("cost")]
    res = dict(way=way, time=time.strftime("%Y-%m-%d %H:%M"), **summary(trials), 决策步数=len(cost), 平均每步秒=round(sum(c.get("seconds", 0) for c in cost) / max(1, len(cost)), 1), 平均每步词元=round(sum(c.get("tokens", 0) for c in cost) / max(1, len(cost))))
    (out / "result.json").write_text(json.dumps(dict(res, plays=plays, grades=trials), ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1), out.name)
