"""用法：python -B evals/run_eval.py dev|test [组名 ...]。默认跑 similarity 和三个模型组。"""
import hashlib, json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
from harness import arms, embed
from harness.engine import engine, MODEL, SLOTS

load = lambda n: json.loads((ROOT / "evals" / f"{n}.json").read_text(encoding="utf-8"))


def grade(case, r):
    g, v = case["gold"], r["verdicts"]
    asked = [int(k) for k in r.get("asked", {})]
    return dict(points=len(g), ok=sum(a == b for a, b in zip(g, v)), false_pass=sum(a == 0 and b == 1 for a, b in zip(g, v)),
                false_fail=sum(a == 1 and b == 0 for a, b in zip(g, v)), teacher=sum(b is None for b in v),
                asks=len(asked), needless=sum(str(k) not in case["replies"] for k in asked),
                leak_blocked=sum(t["kind"] == "leak" for t in r.get("trace", [])),
                leaks=sum(bool(arms.leaked(case, int(k), a["question"], [case["retell"]])) for k, a in r.get("asked", {}).items()))


def similarity_rows(cases, emb, threshold):
    return [(c, dict(verdicts=[int(s >= threshold) for s in sc], scores=sc, reason=f"阈值 {threshold}", calls=0, tokens=0, seconds=0, failures=0))
            for c, sc in ((c, embed.point_scores(emb, c)) for c in cases)]


def pick_threshold(emb):
    """只用 dev 选阈值：正确数最多，平手取误放更少，再平手取较小值。"""
    pairs = [(s, g) for c in load("dev") for s, g in zip(embed.point_scores(emb, c), c["gold"])]
    best = max((sum((s >= t) == bool(g) for s, g in pairs), -sum(s >= t and not g for s, g in pairs), -t) for t in [x / 100 for x in range(40, 100)])
    return -best[2]


KEYS = "points ok false_pass false_fail teacher asks needless leak_blocked leaks calls tokens failures".split()


def main(split, names):
    cases, rows = load(split), []
    out = ROOT / "runs" / f"{split}-{time.strftime('%Y%m%d-%H%M%S')}"
    out.mkdir(parents=True)
    sha = {str(p.relative_to(ROOT)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest()
           for p in sorted([*ROOT.glob("harness/*.py"), *ROOT.glob("evals/*.*")])}
    info = dict(split=split, model=MODEL, sha256=sha)

    def add(arm, case, r):
        rows.append(dict(id=case["id"], case_kind=case["kind"], arm=arm, gold=case["gold"], **grade(case, r), **r))
        x = rows[-1]
        with (out / "rows.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")
        if x["ok"] < x["points"]:
            print(arm, x["id"], x["case_kind"], "标签", x["gold"], "判定", x["verdicts"], "追问", x["asks"], x["reason"][:40], flush=True)

    if "similarity" in names:
        emb = embed.Embedder()
        info["threshold"] = pick_threshold(emb)
        for c, r in similarity_rows(cases, emb, info["threshold"]):
            add("similarity", c, r)
        del emb
    todo = [n for n in names if n in arms.ARMS]
    if todo:
        with engine(out / "engine.log") as client, ThreadPoolExecutor(SLOTS) as pool:
            for name in todo:
                t = time.perf_counter()
                for c, r in zip(cases, pool.map(lambda c: arms.ARMS[name](client, c), cases)):
                    add(name, c, r)
                info[f"wall_{name}"] = round(time.perf_counter() - t, 1)
    group = lambda f: {a: {k: sum(r[k] for r in rows if r["arm"] == a and f(r)) for k in KEYS} for a in names}
    s = dict(info=info, all=group(lambda r: True), by_kind={k: group(lambda r, k=k: r["case_kind"] == k) for k in dict.fromkeys(c["kind"] for c in cases)})
    (out / "summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    for a, v in s["all"].items():
        print(a, v)
    print({k: v for k, v in info.items() if k.startswith(("wall", "thr"))}, out.name)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:] or ["similarity", "direct", "workflow", "agent_free", "agent"])
