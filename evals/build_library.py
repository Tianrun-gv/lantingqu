"""演示用篇目：背诵篇目取自 ban-ge/chinese-poetry 的教材诗文（只取公版原文、作者和年级，不取第三方译文）；
复述篇目沿用本项目自写要点的 11 篇，并标出每个要点对应的原文。"""
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
SRC = {"登鹳雀楼": ["白日依山尽", "黄河入海流", "欲穷千里目，更上一层楼"], "守株待兔": ["兔走触株，折颈而死", "因释其耒而守株，冀复得兔", "兔不可复得，而身为宋国笑"],
 "学而不思则罔": ["学而不思则罔", "思而不学则殆"], "静夜思": ["床前明月光", "疑是地上霜", "举头望明月，低头思故乡"],
 "刻舟求剑": ["其剑自舟中坠于水", "遽契其舟，曰：“是吾剑之所从坠。”", "舟止，从其所契者入水求之", "舟已行矣，而剑不行"],
 "郑人买履": ["先自度其足而置之其坐，至之市而忘操之", "已得履，乃曰：“吾忘持度。”反归取之", "及反，市罢，遂不得履"],
 "爱莲说（节选）": ["予独爱莲之出淤泥而不染", "濯清涟而不妖", "可远观而不可亵玩焉"], "悯农": ["锄禾日当午", "汗滴禾下土", "谁知盘中餐，粒粒皆辛苦"],
 "三人行": ["三人行，必有我师焉", "择其善者而从之", "其不善者而改之"], "陈太丘与友期行（节选）": ["陈太丘与友期行，期日中", "过中不至，太丘舍去", "去后乃至"],
 "题西林壁": ["横看成岭侧成峰", "远近高低各不同", "不识庐山真面目，只缘身在此山中"]}
retell = {}
for n in ("dev", "test"):
    for c in json.loads((ROOT / "evals" / f"{n}.json").read_text(encoding="utf-8")):
        src = SRC[c["title"]]
        assert len(src) == len(c["points"]) and all(s in c["original"] for s in src), c["title"]
        retell[c["title"]] = dict(title=c["title"], original=c["original"], points=[dict(p, src=s) for p, s in zip(c["points"], src)])
recite = []
for p in json.loads((ROOT / "data/raw/chinese-poetry/poems.json").read_text(encoding="utf-8")):
    text = "".join(p["content"])
    if p.get("grade") and p.get("verification_status") == "已核实" and p.get("type") in ("诗", "词") and len(text) <= 80:
        recite.append(dict(title=p["title"], author=p["author"], label=p.get("collection_label") or "", grade=p["grade"], original=text, source_id=p["id"]))
recite.sort(key=lambda p: p["grade"])
(ROOT / "data/library.json").write_text(json.dumps(dict(recite=recite, retell=list(retell.values())), ensure_ascii=False, indent=1), encoding="utf-8")
print("背诵", len(recite), "篇；复述", len(retell), "篇")
