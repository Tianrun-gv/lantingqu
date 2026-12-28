"""相似度能不能当成绩：同一批例子，比较相似度（BGE-M3）和本项目的评分工具。

例子和相似度分数来自“兰亭趣”早先的两次实验，原样导入 evals/similarity_cases.json，相似度没有重算。
例子由 AI 编写，类别是编写时定的，不是老师标注。它们从没用来调过本项目的评分工具。

规则（运行前写定，跑完不改）：
- 34 条全部计入。“等义”应该放行，其余（说反、漏说、说错）不应该放行。
- 评分工具：把参考译文当作一个要点，判“一致”算放行，其他都算不放行；调用失败算不放行并单独列出。
- 相似度：沿用原实验的 0.80 作为及格线；另外给出事后挑出来的最好及格线，它会高估相似度的真实表现。

python evals/similarity.py import 兰亭趣目录    导入
python evals/similarity.py                      用真实模型跑一次"""
import collections, csv, json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from harness import arms
from harness.engine import SLOTS, engine
FILE = ROOT / "evals/similarity_cases.json"
KIND = {"反转": "说反", "关系倒置": "说反", "遗漏": "漏说", "关键遗漏": "漏说", "错译": "说错", "等义": "等义", "高重合等义": "等义", "自由等义": "等义"}
LINE = 0.80


def load(src):
    src, out = Path(src), []
    rows = lambda p: list(csv.DictReader(p.open(encoding="utf-8-sig")))
    verse = {str(c["id"]): c["verse"] for c in json.loads((src / "semantic-match/cases.json").read_text(encoding="utf-8"))}
    for r in rows(src / "semantic-match/run-20261225T105226714712Z/scores.csv"):
        out.append(dict(title=r["title"], verse=verse[r["id"]], ref=r["reference"], said=r["asr"], kind=KIND[r["label"]], cosine=round(float(r["cosine"]), 4)))
    cos = {r["id"]: float(r["score"]) for r in rows(src / "relation-check/tasks.csv") if r["arm"] == "bge"}
    for c in json.loads((src / "relation-check/cases.json").read_text(encoding="utf-8")):
        out.append(dict(title=c["title"], verse=c["verse"], ref=c["ref"], said=c["asr"], kind=KIND[c["kind"]], cosine=round(cos[c["id"]], 4)))
    return out


def grade(client, c):
    case = dict(title=c["title"], original=c["verse"], retell=c["said"], points=[dict(ref=c["ref"])])
    run, start = arms.Run(client, case), time.perf_counter()
    rel = arms.assess(run, [0])
    last = next((t["verdicts"][0] for t in reversed(run.trace) if t["kind"] == "judge"), {})
    return dict(c, relation=rel[0] if rel else "调用失败", why=last.get("compare", ""), seconds=round(time.perf_counter() - start, 1))


def score(rows):
    want = lambda r: r["kind"] == "等义"
    def tally(ok):
        kinds = collections.Counter(r["kind"] for r in rows)
        return dict(判对=sum(ok(r) == want(r) for r in rows), 误放=sum(ok(r) and not want(r) for r in rows), 误拦=sum(want(r) and not ok(r) for r in rows),
                    各类判对={k: [sum(ok(r) == want(r) for r in rows if r["kind"] == k), n] for k, n in kinds.items()})
    best = max(sorted({r["cosine"] for r in rows}), key=lambda t: sum((r["cosine"] >= t) == want(r) for r in rows))
    return dict(条数=len(rows), 等义=sum(map(want, rows)), 相似度=dict(tally(lambda r: r["cosine"] >= LINE), 及格线=LINE),
                相似度最好=dict(tally(lambda r: r["cosine"] >= best), 及格线=best), 评分工具=dict(tally(lambda r: r["relation"] == "一致"), 调用失败=sum(r["relation"] == "调用失败" for r in rows)))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["import"]:
        cases = load(sys.argv[2])
        FILE.write_text(json.dumps(cases, ensure_ascii=False, indent=1), encoding="utf-8")
        raise SystemExit(f"导入 {len(cases)} 条")
    out = ROOT / "runs" / time.strftime("similarity-%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    with engine(out / "engine.log") as client, ThreadPoolExecutor(SLOTS) as pool:
        rows = list(pool.map(lambda c: grade(client, c), json.loads(FILE.read_text(encoding="utf-8"))))
    d = dict(summary=score(rows), rows=rows)
    (out / "result.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    (ROOT / "web/similarity.js").write_text("const SIM=" + json.dumps(d, ensure_ascii=False).replace("<", "\\u003c"), encoding="utf-8")
    for r in rows:
        if (r["relation"] == "一致") != (r["kind"] == "等义"):
            print("判错：", r["kind"], r["said"], "|", r["relation"], r["why"])
    print(json.dumps(d["summary"], ensure_ascii=False, indent=1)); print(out)
