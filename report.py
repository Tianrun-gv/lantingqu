"""把一次评测记录整理成网页数据：python report.py runs/test-时间戳 [默认展示的题号]"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent
run = ROOT / sys.argv[1]
summary = json.loads((run / "summary.json").read_text(encoding="utf-8"))
rows = [json.loads(l) for l in (run / "rows.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
cases = json.loads((ROOT / "evals" / f"{summary['info']['split']}.json").read_text(encoding="utf-8"))
by = {}
for r in rows:
    by.setdefault(r["id"], {})[r["arm"]] = dict(verdicts=r["verdicts"], trace=r.get("trace", []))
data = dict(arms=list(summary["all"]), summary=dict(all=summary["all"], by_kind=summary["by_kind"]), start=sys.argv[2] if len(sys.argv) > 2 else cases[0]["id"],
            cases=[dict(id=c["id"], title=c["title"], kind=c["kind"], original=c["original"], retell=c["retell"], gold=c["gold"],
                        points=[p["ref"] for p in c["points"]], results=by[c["id"]]) for c in cases])
(ROOT / "web" / "data.js").write_text("const DATA=" + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + ";", encoding="utf-8")
print("已生成 web/data.js，", len(data["cases"]), "条")
