"""计算两位老师的一致程度，再和系统比较。
  python evals/agreement.py 甲.json 乙.json                 算一致程度，把分歧写成表格
  python evals/agreement.py 甲.json 乙.json --final 分歧.csv  分歧商量好之后，算系统的误放率和误伤率"""
import argparse, csv, io, json, sys
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parent.parent
LABELS = ["一致", "说错", "含糊", "没说到"]
binary = lambda x: x == "一致"


def kappa(a, b):
    n = len(a)
    if not n:
        return None
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum(a.count(c) * b.count(c) for c in set(a) | set(b)) / n ** 2
    return None if pe == 1 else round((po - pe) / (1 - pe), 3)  # 两人全用同一个标签时无法计算


def load(path):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    return d["batch"], d["rater"], {(r["item"], r["point"]): r for r in d["ratings"] if r["label"] in LABELS}


def compare(a, b):
    ks = sorted(a.keys() & b.keys())
    la, lb = [a[k]["label"] for k in ks], [b[k]["label"] for k in ks]
    return dict(points=len(ks), missing=len(a.keys() ^ b.keys()), same=round(sum(x == y for x, y in zip(la, lb)) / len(ks), 3) if ks else None, kappa_4=kappa(la, lb),
                kappa_mastery=kappa([binary(x) for x in la], [binary(x) for x in lb])), [k for k, x, y in zip(ks, la, lb) if x != y]


def system_metrics(final, key):
    """只用第一轮作答：自查后的版本和第一轮高度重复，混在一起会虚增样本。"""
    rows = [(key[i]["code"], binary(lab), key[i]["system"][p - 1]) for (i, p), lab in final.items() if key[i]["stage"] == "round1"]
    auto = [r for r in rows if r[2] in LABELS]

    def rates(rs):
        no, yes = [r for r in rs if not r[1]], [r for r in rs if r[1]]
        return (np.mean([binary(r[2]) for r in no]) if no else np.nan, np.mean([not binary(r[2]) for r in yes]) if yes else np.nan)
    people = sorted({r[0] for r in auto})
    by = {p: [r for r in auto if r[0] == p] for p in people}
    rng = np.random.default_rng(1)
    boot = np.array([rates([r for p in rng.choice(people, len(people)) for r in by[p]]) for _ in range(2000)]) if len(people) > 1 else None

    def show(j):
        v = rates(auto)[j]
        ci = None if boot is None or np.isnan(boot[:, j]).all() else [round(float(x), 3) for x in np.nanpercentile(boot[:, j], [2.5, 97.5])]
        return dict(value=None if np.isnan(v) else round(float(v), 3), ci95=ci)
    return dict(students=len(people), points=len(rows), to_teacher=len(rows) - len(auto), false_pass=show(0), false_fail=show(1),
                kappa_with_final=kappa([r[1] for r in auto], [binary(r[2]) for r in auto]))


def delayed_mastery(final, key):
    """引导对照的主指标：第一次独立完成时老师判没掌握的要点里，隔天独立作答时老师判掌握的比例。看过讲解的也算在内。"""
    lab = {}
    for (i, p), x in final.items():
        k = key[i]
        if k["stage"] == "round1" and k.get("scheduled"):
            lab.setdefault(k["session"], {})[k["code"], k["title"], p] = (k["style"], binary(x))
    first, later = lab.get("第一次", {}), lab.get("隔天复测", {})
    weak = {k: v[0] for k, v in first.items() if not v[1]}
    rows = [(k[0], s, later[k][1]) for k, s in weak.items() if k in later]
    if not rows:
        return None
    people = sorted({r[0] for r in rows})
    # 每人四个数：引导的掌握数和总数，对照的掌握数和总数
    t = np.array([[f(r) for s in ("guided", "plain") for f in (lambda r, s=s: r[1] == s and r[2], lambda r, s=s: r[1] == s)] for r in rows], float)
    by = np.array([t[[r[0] == p for r in rows]].sum(0) for p in people])

    def rates(x):
        with np.errstate(invalid="ignore", divide="ignore"):
            g, c = x[..., 0] / x[..., 1], x[..., 2] / x[..., 3]
        return g, c, g - c
    num = lambda v: None if np.isnan(v) else round(float(v), 3)
    g, c, d = rates(by.sum(0))
    ci = None
    if len(people) > 1:
        b = rates(by[np.random.default_rng(1).integers(0, len(people), (4000, len(people)))].sum(1))[2]
        ci = None if np.isnan(b).all() else [num(x) for x in np.nanpercentile(b, [2.5, 97.5])]
    return dict(students=len(people), points=dict(guided=int(by[:, 1].sum()), plain=int(by[:, 3].sum())), guided=num(g), plain=num(c), difference=num(d), ci95=ci,
                missing_retest={s: sum(v == s and k not in later for k, v in weak.items()) for s in ("guided", "plain")})


def safe(t):
    return "'" + t if t[:1] in "=+-@" else t  # 防止表格软件把学生的话当公式


def read_csv(path):
    raw = Path(path).read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("gb18030")  # 中文 Excel 另存时常用的编码
    return list(csv.DictReader(io.StringIO(text)))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("a"); ap.add_argument("b"); ap.add_argument("--final")
    o = ap.parse_args()
    (ba, ra, A), (bb, rb, B) = load(o.a), load(o.b)
    if ba != bb or ra == rb:
        sys.exit("两份评分须来自同一批评分表，并且是两位不同的老师。")
    res, diff = compare(A, B)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    folder = ROOT / "data" / "ratings"
    if not o.final:
        path = folder / f"分歧-{ba}.csv"
        if path.exists():
            sys.exit(f"{path} 已经存在，可能已填写，没有覆盖。需要重做请先改名。")
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["作答编号", "要点", "参考意思", "学生作答", f"老师{ra}", f"老师{rb}", "最终标签"])
            for k in diff:
                w.writerow([k[0], k[1], A[k]["ref"], safe(A[k]["text"]), A[k]["label"], B[k]["label"], ""])
        return print(f"{len(diff)} 处分歧，已写入 {path}。商量后填“最终标签”一列。")
    final = {k: A[k]["label"] for k in A.keys() & B.keys() if k not in diff}
    for r in read_csv(o.final):
        final[(r["作答编号"], int(r["要点"]))] = r["最终标签"].strip()
    bad = [k for k in diff if final.get(k) not in LABELS]
    if bad:
        sys.exit(f"还有 {len(bad)} 处分歧没有填有效的最终标签：{bad[:5]}")
    key = json.loads((folder / f"对照表-{ba}.json").read_text(encoding="utf-8"))
    if not key:
        sys.exit("这是练习材料，没有系统判断可以比较。")
    print("系统与最终标签：", json.dumps(system_metrics(final, key), ensure_ascii=False, indent=1))
    if (m := delayed_mastery(final, key)):
        print("隔天掌握率，逐步引导和只告知错处：", json.dumps(m, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
