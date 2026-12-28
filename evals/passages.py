"""正式测试篇目：导出给语文老师填写的审核表，再把老师填好的结果导入。参考意思和要点只由老师写，这里不预填。
  python evals/passages.py                导出审核表
  python evals/passages.py 审核结果.json   检查并导入到 data/eval_passages.json"""
import json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "eval_passages.json"
# 整篇、较短、有情节或有道理可讲。两篇一组，体裁相近；难度是否接近由老师判断。
PAIRS = [("咏雪", "穿井得一人"), ("诫子书", "陋室铭"), ("答谢中书书", "记承天寺夜游"), ("虽有嘉肴", "大道之行也")]


def candidates():
    poems = {p["title"]: p for p in json.loads((ROOT / "data/raw/chinese-poetry/poems.json").read_text(encoding="utf-8"))}
    out = []
    for n, pair in enumerate(PAIRS, 1):
        for t in pair:
            p = poems[t]
            ref = (p.get("textbook_refs") or [{}])[0]
            out.append(dict(title=t, author=p["author"], label=p["collection_label"], page=ref.get("page"), edition=ref.get("edition", ""), pair=n, sentences=p["content"]))
    return out


def check(d):
    """返回 (可用篇目, 问题列表)。有问题的篇目不导入。"""
    good, bad = [], []
    if not str(d.get("teacher", "")).strip():
        return [], ["没有老师编号"]
    known = {c["title"]: c for c in candidates()}
    for p in d["passages"]:
        t = p["title"]
        if p["use"] != "用":
            bad.append(f"{t}：" + ("老师决定不用" if p["use"] == "不用" else "还没决定用不用"))
            continue
        pts = [dict(src=x["src"].strip(), ref=x["ref"].strip()) for x in p["points"] if x["ref"].strip()]
        why = [] if p["checked"] else ["没有确认原文和课本一致"]
        if t not in known:
            why.append("不在候选篇目里")
        if not 2 <= len(pts) <= 10:
            why.append(f"有 {len(pts)} 个要点，应为 2 到 10 个")
        why += [f"“{x['src']}”不在原文里" for x in pts if not x["src"] or x["src"] not in p["original"]]
        if why:
            bad.append(f"{t}：" + "；".join(why))
        else:
            good.append(dict(title=t, author=known[t]["author"], label=known[t]["label"], pair=known[t]["pair"], original=p["original"], points=[dict(x, topic="", leak=[]) for x in pts], teacher=d["teacher"]))
    for n in {p["pair"] for p in good}:
        if sum(p["pair"] == n for p in good) == 1:
            bad.append(f"第 {n} 组只有一篇可用，可以做评分评测，但不能做引导对照")
    return good, bad


def export(path):
    data = json.dumps(dict(batch=path.stem, passages=candidates()), ensure_ascii=False).replace("<", "\\u003c")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text((ROOT / "web/passages.html").read_text(encoding="utf-8").replace("/*DATA*/null", data), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) == 1:
        path = ROOT / "data/ratings" / f"篇目审核表-{time.strftime('%Y%m%d-%H%M%S')}.html"
        export(path)
        sys.exit(print(f"{len(candidates())} 篇候选，发给老师：{path}"))
    good, bad = check(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
    print(*bad, sep="\n")
    if OUT.exists():
        sys.exit(f"{OUT} 已经存在，没有覆盖。确定要换篇目，请先把它改名。")
    if not good:
        sys.exit("没有可以导入的篇目。")
    OUT.write_text(json.dumps(good, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"导入 {len(good)} 篇，{sum(len(p['points']) for p in good)} 个要点：{OUT}")
