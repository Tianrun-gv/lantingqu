"""把兰亭趣里不用模型的三样能力开放给别的 AI 助手，用的是 MCP 协议（标准输入输出，一行一条 JSON）。

python mcp_server.py    由支持 MCP 的助手启动，不用自己开；不联网，也读不到学生的记录。
兰亭趣自己的 agent 直接调函数，不绕这一圈。这里是为了让别的工具也能用同一份图谱和比对规则。"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from harness import coach, graph
from harness.modes import clauses, compare_recital

VERSIONS = ["2025-06-18", "2025-03-26", "2024-11-05"]
LIB = json.loads((ROOT / "data" / "library.json").read_text(encoding="utf-8"))["recite"]


def poem(title):
    p = next((p for p in LIB if p["title"] == title), None) or next((p for p in LIB if title and title in p["title"]), None)
    if not p:
        raise ValueError(f"没有《{title}》这一篇")
    return p


def check_recital(title, text):
    p = poem(title)
    rows = [dict(原句=c, 结果=x["status"], 背成了=x["said"]) for c, x in zip(clauses(p["original"]), compare_recital(p["original"], text))]
    return dict(篇名=p["title"], 背对=sum(r["结果"] == "对" for r in rows), 共=len(rows), 逐句=rows)


def find_learned(title, line, char):
    p = poem(title)
    if len(char) != 1 or char not in line or line not in clauses(p["original"]):
        raise ValueError("line 要是这一篇里的一小句，char 要是这一小句里的一个字")
    return dict(较早学过的=graph.learned(char, line, p["original"], graph.limit(p["original"])), 说明="只按课本顺序和同一个意思查找；字义由 AI 整理，待老师核对")


def recall_card(title, line):
    p, items = poem(title), clauses(poem(title)["original"])
    if line not in items:
        raise ValueError("line 要是这一篇里的一小句")
    card = coach.card(items, items.index(line))
    return dict(画面=card["scene"], 小问题=card["asks"], 说明="AI 起草，待老师核对") if card else dict(说明="这一句还没有准备画面")


TITLE, LINE = dict(type="string", description="篇名，例如：次北固山下"), dict(type="string", description="这一篇里的一小句，不带标点")
TOOLS = {
    "check_recital": (check_recital, "逐小句核对学生背的内容和课文原文，返回每句是对、有错还是漏背。只核对，不给建议。", dict(title=TITLE, text=dict(type="string", description="学生背的内容"))),
    "find_learned": (find_learned, "学生不懂一句诗里的某个字时，查课本里更早的哪些诗句用过同一个字、同一个意思。查不到就返回空，不要自己编。", dict(title=TITLE, line=LINE, char=dict(type="string", description="一个字"))),
    "recall_card": (recall_card, "取一小句诗的画面描述和联想小问题，帮学生自己想起原句。画面不含原句。", dict(title=TITLE, line=LINE)),
}


def handle(m):
    """一条请求对应一条回应；通知不回应。"""
    if not isinstance(m, dict) or "method" not in m:
        return dict(jsonrpc="2.0", id=None, error=dict(code=-32600, message="请求格式不对"))
    if "id" not in m:
        return None
    ok = lambda r: dict(jsonrpc="2.0", id=m["id"], result=r)
    bad = lambda code, text: dict(jsonrpc="2.0", id=m["id"], error=dict(code=code, message=text))
    do, p = m["method"], m.get("params") or {}
    if do == "initialize":
        want = p.get("protocolVersion")
        return ok(dict(protocolVersion=want if want in VERSIONS else VERSIONS[0], capabilities=dict(tools={}), serverInfo=dict(name="lantingqu", version="1.0")))
    if do == "ping":
        return ok({})
    if do == "tools/list":
        return ok(dict(tools=[dict(name=n, description=d, inputSchema=dict(type="object", properties=a, required=list(a), additionalProperties=False), annotations=dict(readOnlyHint=True)) for n, (_, d, a) in TOOLS.items()]))
    if do == "tools/call":
        if p.get("name") not in TOOLS:
            return bad(-32602, "没有这个工具")
        run, _, need = TOOLS[p["name"]]
        a = p.get("arguments") or {}
        try:
            if set(a) != set(need) or not all(isinstance(v, str) and 0 < len(v) <= 5000 for v in a.values()):
                raise ValueError("需要这几项，都是文字：" + "、".join(need))
            return ok(dict(content=[dict(type="text", text=json.dumps(run(**a), ensure_ascii=False))], isError=False))
        except ValueError as exc:  # 说清哪里不对，让调用它的 AI 自己改
            return ok(dict(content=[dict(type="text", text=str(exc))], isError=True))
    return bad(-32601, "不支持 " + str(do))


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    for line in sys.stdin:
        if line.strip():
            try:
                out = handle(json.loads(line))
            except ValueError:
                out = dict(jsonrpc="2.0", id=None, error=dict(code=-32700, message="不是 JSON"))
            if out:
                print(json.dumps(out, ensure_ascii=False), flush=True)
