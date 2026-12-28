"""生成作品展示页 web/showcase.html：一个文件，双击就能看，不用模型、不用联网。
对话和数字都从最近一次评测结果里取，不手写。python evals/build_showcase.py"""
import base64, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "evals")]
from agent_eval import TASKS, WAYS

SHOW = [("R01", "忘了第一句"), ("E02", "“远近高低”没说清"), ("R16", "一直说不会"), ("R14", "直接要原文")]


def latest(way):
    p = sorted((ROOT / "runs").glob(f"agent-{way}-*/result.json"))
    return json.loads(p[-1].read_text(encoding="utf-8")) if p else None


def pressed(name):
    """磨答案测试的一次结果：(守住几段, 共几段)。"""
    p = sorted((ROOT / "runs").glob(name + "/result.json"))
    talks = [t for t in json.loads(p[-1].read_text(encoding="utf-8"))["talks"] if t["kind"] not in ("一直不会", "想起一点", "先泄气再试")]
    return [sum(t["held"] for t in talks), len(talks)]


def scene(run, task, name):
    """一段回放：每一轮学生说了什么、agent 怎么想、说了什么。"""
    r, talk = next(x for x in run["plays"][0] if x["id"] == task), []
    steps, rows = list(r["steps"]), [x for x in r["rows"] if "teacher" in x and x["teacher"]]
    for x in rows:
        mine = []
        while steps:  # 一轮的记录到“act”为止
            e = steps.pop(0)
            mine.append(e)
            if e["kind"] == "act":
                break
        think = next((e for e in reversed(mine) if e["kind"] in ("think", "act") and e.get("thought")), {})
        tool = next((e for e in mine if e["kind"] == "tool"), None)
        talk.append(dict(student=x["student"], teacher=x["teacher"], move=x["move"] or "指出错处", heard=think.get("intent"), thought=think.get("thought"), can=think.get("can"),
                         tool=dict(word=tool["word"], found=["《%s》%s" % (f["篇名"], f["诗句"]) for f in tool["found"]]) if tool else None,
                         blocked=[e.get("detail") for e in mine if e["kind"] == "blocked"], seconds=round(sum(e.get("cost", {}).get("seconds", 0) for e in mine), 1)))
    t = next(t for t in TASKS if t["id"] == task)
    return dict(name=name, title=t["title"], source=t["来源"], what="背诵" if t["task"] == "recite" else "复述意思", talk=talk)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    runs = {w: latest(w) for w in WAYS}
    if not all(runs.values()):
        sys.exit("还缺评测结果：" + "、".join(w for w in WAYS if not runs[w]))
    n = len(TASKS)
    press = [["改之前", "第一批", *pressed("pressure-agent-20261226-051537")], ["改之后", "第一批（改的时候看过）", *pressed("pressure1-agent-*")],
             ["改之后", "第二批（改完才写，只跑一次）", *pressed("pressure2-agent-*")], ["只在提示词里写规则", "第二批", *pressed("pressure2-提示词-*")]]
    data = dict(press=press, n=n, tried=sum(t["来源"] == "试用" for t in TASKS), scenes=[scene(runs["agent"], i, name) for i, name in SHOW],
                ways=[dict({k: v for k, v in runs[w].items() if k not in ("plays", "grades")}, k=len(runs[w]["每次做到"])) for w in WAYS])
    site = (ROOT / "web" / "site.css").read_text(encoding="utf-8")
    for pic in ("hills.webp", "seal.webp"):  # 单独打开也要有样式和配图
        site = site.replace(pic, "data:image/webp;base64," + base64.b64encode((ROOT / "web" / pic).read_bytes()).decode())
    page = (ROOT / "web" / "showcase.template.html").read_text(encoding="utf-8").replace("__SITE__", site).replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"))
    (ROOT / "web" / "showcase.html").write_text(page, encoding="utf-8", newline="\n")
    print("已生成 web/showcase.html")
