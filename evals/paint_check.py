"""遇到没有准备画面的篇目（例如以后新加的），模型现写的画面有多少能用：python evals/paint_check.py
固定抽样 16 句。程序只能查有没有漏出诗句，意思对不对要人看。"""
import json, random, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from harness import coach
from harness.modes import clauses

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    from harness.engine import SLOTS, engine
    lib = json.loads((ROOT / "data/library.json").read_text(encoding="utf-8"))["recite"]
    pool_ = [(p, k) for p in lib for k, c in enumerate(clauses(p["original"])) if len(c) in (5, 7)]
    jobs = random.Random(7).sample(pool_, 16)
    out = ROOT / "runs" / f"paint-{datetime.now():%Y%m%d-%H%M%S}"
    out.mkdir(parents=True)

    def one(client, job):
        (p, k), t, log = job, time.perf_counter(), []
        items = clauses(p["original"])
        say = coach.paint(client, p, items, k, items[k], lambda **e: log.append(e["detail"]))
        return dict(title=p["title"], line=items[k], scene=say, dropped=log, seconds=round(time.perf_counter() - t, 1))
    with engine(out / "engine.log") as client, ThreadPoolExecutor(SLOTS) as pool:
        rows = list(pool.map(lambda j: one(client, j), jobs))
    (out / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in rows:
        print(f"{r['title']}｜{r['line']}｜{r['scene'] or '【不能用】' + r['dropped'][-1]}｜{r['seconds']}s")
    print(f"没漏答案 {sum(bool(r['scene']) for r in rows)}/{len(rows)}；{out.name}")
