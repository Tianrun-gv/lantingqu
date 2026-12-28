"""练习记录。只有填了编号并确认同意才保存；编号只能是字母加数字，防止误填姓名。"""
import hashlib, json, os, re, secrets, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
GRADES = ["小学低年级", "小学高年级", "初中", "高中", "大学及以上"]
SESSIONS = ["第一次", "隔天复测"]
CODE = re.compile(r"[A-Za-z]{0,2}\d{1,4}")


def version():
    h = hashlib.sha256()
    for p in [*sorted((ROOT / "harness").glob("*.py")), ROOT / "data" / "library.json", ROOT / "data" / "eval_passages.json"]:
        if p.exists():
            h.update(p.read_bytes())
    return h.hexdigest()[:16]


class Record:
    def __init__(self, info, practice, folder, scheduled=False):
        code, grade, session = str(info["code"]).strip().upper(), info["grade"], info["session"]
        if not CODE.fullmatch(code) or grade not in GRADES or session not in SESSIONS or info.get("consent") is not True:
            raise ValueError
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        self.practice, self.folder, self.voice = practice, Path(folder), []  # voice 存语音识别的原文，不存录音
        self.meta = dict(id=time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3), code=code, grade=grade, session=session,
                         started=now, version=version(), model=getattr(practice.client, "model", None),
                         style=practice.style, scheduled=scheduled)

    def save(self):
        """每一步后覆盖保存。先写临时文件再替换，中途断电不会留下半个文件。"""
        p = self.practice
        runs = p.run.trace if p.run else []
        d = dict(self.meta, updated=time.strftime("%Y-%m-%d %H:%M:%S"), title=p.p["title"], mode=p.mode, task=p.task, phase=p.phase, items=p.items,
                 original=p.p["original"], first=p.first, reviewed=p.reviewed, round1=p.round1, selfcheck=p.selfcheck, final=p.status, told=p.told, hints=p.hints, log=p.log, voice=self.voice, trace=runs, steps=p.steps)
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / (self.meta["id"] + ".json")
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
        return path
