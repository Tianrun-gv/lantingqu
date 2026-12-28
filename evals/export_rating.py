"""导出老师用的评分网页（单个文件，不含系统判断、学生编号和年级）。
  python evals/export_rating.py             从 data/records 导出测试模式的复述
  python evals/export_rating.py --practice  导出练习材料（自编的 dev 复述，用来熟悉标准）"""
import hashlib, json, random, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent


def collect(records):
    """第一轮作答一定导出；自查后改动过的另算一份。返回给老师的条目和内部对照表。"""
    items, key = [], {}
    for r in records:
        if r["task"] != "retell" or r["mode"] != "test" or not r["round1"]:
            continue
        for stage, text in (("round1", r["first"]), ("selfcheck", r["reviewed"])):
            if not text or (stage == "selfcheck" and text == r["first"]):
                continue
            i = hashlib.sha256(f"{r['id']}/{stage}".encode()).hexdigest()[:8]
            items.append(dict(id=i, title=r["title"], original=r["original"], text=text, points=r["items"]))
            key[i] = dict(record=r["id"], code=r["code"], session=r["session"], stage=stage, system=r[stage], title=r["title"], style=r.get("style", "guided"), scheduled=r.get("scheduled", False))
    return items, key


def write(items, key, batch, folder):
    folder.mkdir(parents=True, exist_ok=True)
    random.Random(batch).shuffle(items)
    data = json.dumps(dict(batch=batch, items=items), ensure_ascii=False).replace("<", "\\u003c")
    out = folder / f"评分表-{batch}.html"
    out.write_text((ROOT / "web" / "rate.html").read_text(encoding="utf-8").replace("/*DATA*/null", data), encoding="utf-8")
    (folder / f"对照表-{batch}.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    practice = "--practice" in sys.argv
    if practice:
        items = [dict(id="练习" + c["id"], title=c["title"], original=c["original"], text=c["retell"], points=[p["ref"] for p in c["points"]])
                 for c in json.loads((ROOT / "evals/dev.json").read_text(encoding="utf-8"))]
        key = {}
    else:
        items, key = collect([json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "data/records").glob("*.json"))])
    if not items:
        sys.exit("还没有可以评分的复述记录。")
    out = write(items, key, ("练习-" if practice else "") + time.strftime("%Y%m%d-%H%M%S"), ROOT / "data" / "ratings")
    print(f"{len(items)} 份作答，{sum(len(x['points']) for x in items)} 个要点\n发给老师：{out}")
    if key:
        print("“对照表”里有系统判断，不要发给老师。")
