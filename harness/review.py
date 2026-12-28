"""老师复核：把模型的逐点判断摆给老师看，由老师定。

- 可以粘贴一段学生的复述，也可以接着看刚做完的那次练习。
- 这里先看到了模型的判断，会受影响，所以复核结果不能当作检验评分准不准的标准答案；那个要用盲评（docs/收数据步骤.md）。
- 服务端不保存，老师确认后在浏览器里导出。"""
import time, uuid
from . import arms

LIMITS = dict(title=60, original=300, ref=200, said=500)


def points(case, rel, trace, said=None):
    """每个要点：原句、参考意思、模型判断、它引用的学生原话和说明。"""
    out = []
    for i, p in enumerate(case["points"]):
        v = next((v for t in reversed(trace) if t["kind"] == "judge" for v in t["verdicts"] if v["point"] == i + 1), {})
        out.append(dict(src=p.get("src", case["original"]), ref=p["ref"], suggestion=rel[i] if rel else "转老师", evidence=v.get("evidence", ""), why=v.get("compare", ""),
                        **(dict(said=said[i]) if said else {})))
    return out


def pack(client, case, text, pts, source):
    return dict(id=uuid.uuid4().hex[:12], made=time.strftime("%Y-%m-%d %H:%M:%S"), source=source, model=getattr(client, "model", None),
                title=case["title"], original=case["original"], text=text, points=pts)


def check(client, case, text):
    """粘贴的复述：当场请评分工具逐点判断。模型出错时每一点都标“转老师”。"""
    run = arms.Run(client, dict(case, retell=text))
    rel = arms.assess(run, list(range(len(case["points"]))))
    return pack(client, case, text, points(case, rel, run.trace), "粘贴的文字")


def custom(b):
    """老师自己填的一篇：整段作为一个要点。"""
    d = {n: str(b[n]).strip() for n in ("title", "original", "ref")}
    if any(not d[n] or len(d[n]) > LIMITS[n] for n in d):
        raise ValueError
    return dict(title=d["title"], original=d["original"], points=[dict(ref=d["ref"], src=d["original"])])


def last(p):
    """刚做完的复述。测试模式看独立完成的那一遍；辅助记忆看每一句最后一次说的。没做完不给看，免得露出参考意思。"""
    if not p or p.task != "retell" or p.phase != "done":
        return None
    test = p.mode == "test"
    rel, text = (p.round1, p.first) if test else (p.status, "\n".join(filter(None, p.said)))
    trace = p.first_trace if test else p.run.trace if p.run else []
    rel = [r or "没作答" for r in rel]
    pts = points(p.p, rel, trace, None if test else p.said)
    if not test:  # 辅助记忆逐句判断，引用的原话要和这一句对得上才显示
        for x in pts:
            if arms._plain(x["evidence"]) not in arms._plain(x["said"]) or not x["said"]:
                x["evidence"] = x["why"] = ""
    return pack(p.client, p.p, text, pts, "刚做完的练习：" + ("测试模式，独立完成的那一遍" if test else "辅助记忆"))
