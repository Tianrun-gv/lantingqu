"""给每个学生编号随机安排篇目、方式和先后，写入 data/schedule.json。学生和页面都看不到分组。
  python evals/make_schedule.py 10 --pilot        试运行，用已有的旧篇目
  python evals/make_schedule.py 100 --prefix S    正式对照，用老师审核过的篇目
  --pairs 2    每人做几组，默认 1 组（两篇，两种方式各一篇）"""
import argparse, json, random, sys
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "schedule.json"
PILOT = [("刻舟求剑", "郑人买履"), ("爱莲说（节选）", "陈太丘与友期行（节选）")]


def make(codes, pairs, per=1, seed=20261224):
    """每组篇目内，“哪篇用引导”和“先做哪种方式”的四种组合每 4 人轮换一遍，块内顺序随机。"""
    if not 1 <= per <= len(pairs):
        raise ValueError(f"每人最多 {len(pairs)} 组")
    rng, bag, out = random.Random(seed), {p: [] for p in range(len(pairs))}, {}
    for n, code in enumerate(codes):
        plan = []
        for j in range(per):
            k = (n * per + j) % len(pairs)
            if not bag[k]:
                bag[k] = [(a, b) for a in (0, 1) for b in (0, 1)]
                rng.shuffle(bag[k])
            guided, swap = bag[k].pop()
            two = [dict(title=t, style="guided" if i == guided else "plain") for i, t in enumerate(pairs[k])]
            two.sort(key=lambda x: x["style"] == "guided", reverse=bool(swap))
            plan += two
        out[code] = plan
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("n", type=int); ap.add_argument("--pilot", action="store_true"); ap.add_argument("--prefix"); ap.add_argument("--pairs", type=int, default=1)
    o = ap.parse_args()
    if OUT.exists():
        sys.exit(f"{OUT} 已经存在，没有覆盖。分组定下后不应重排；确定要换，请先把它改名。")
    pairs = PILOT
    if not o.pilot:
        path = ROOT / "data/eval_passages.json"
        if not path.exists():
            sys.exit("还没有老师审核过的篇目，见 docs/收数据步骤.md。试运行请加 --pilot。")
        groups = {}
        for p in json.loads(path.read_text(encoding="utf-8")):
            groups.setdefault(p["pair"], []).append(p["title"])
        pairs = [tuple(g) for g in groups.values() if len(g) == 2]
    prefix = (o.prefix or ("T" if o.pilot else "S")).upper()
    if not 1 <= o.n <= 999 or not prefix.isascii() or not prefix.isalpha() or len(prefix) > 2 or not 1 <= o.pairs <= len(pairs):
        sys.exit(f"人数须为 1 到 999，前缀最多两个字母，每人 1 到 {len(pairs)} 组。")
    plan = make([f"{prefix}{i:02d}" for i in range(1, o.n + 1)], pairs, o.pairs)
    OUT.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    c = Counter((x["title"], x["style"]) for v in plan.values() for x in v)
    print(f"{o.n} 名学生，每人 {o.pairs * 2} 篇：{OUT}")
    [print(f"  {t}　逐步引导 {c[t, 'guided']} 人，只告知错处 {c[t, 'plain']} 人") for p in pairs for t in p]
