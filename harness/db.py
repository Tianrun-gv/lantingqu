"""数据库：SQLite，一个文件，不用另外安装。存学生、没做完的练习、每篇的掌握情况和练习历史。

- 学生没有姓名和账号，只有一个随机练习码；库里存的是练习码算出来的编号，不是练习码本身。
- 没做完的练习里有学生写的话，只为了重启或换设备后能接着做：做完就删，放着不管的 7 天后删。
- 长期记录（poems、history）只有学生自己打开“记住我常错的地方”才有，不存学生的原话。"""
import hashlib, json, sqlite3, threading, time
from pathlib import Path
from . import arms
from .modes import Practice
from .records import Record

FILE = Path(__file__).resolve().parent.parent / "data" / "lantingqu.db"
SCHEMA = """
CREATE TABLE IF NOT EXISTS students(id TEXT PRIMARY KEY, created TEXT NOT NULL, remember INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS practices(student TEXT PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
  title TEXT NOT NULL, task TEXT NOT NULL, mode TEXT NOT NULL, phase TEXT NOT NULL, state TEXT NOT NULL, record TEXT, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS poems(student TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE, poem TEXT NOT NULL, task TEXT NOT NULL,
  title TEXT NOT NULL, level INTEGER NOT NULL, last TEXT NOT NULL, due TEXT NOT NULL, lines TEXT NOT NULL, PRIMARY KEY(student, poem, task));
CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, student TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE, date TEXT NOT NULL,
  poem TEXT NOT NULL, title TEXT NOT NULL, task TEXT NOT NULL, mode TEXT NOT NULL, total INTEGER NOT NULL, missed TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS history_student ON history(student, id);
"""
STALE = 7 * 86400
ident = lambda code: hashlib.sha256(("lantingqu:" + code).encode()).hexdigest()[:32]
J = lambda x: json.dumps(x, ensure_ascii=False)


# ---- 练习状态和文字互转。JSON 分不清元组、集合和数字键，所以做个记号 ----
def pack(x):
    if isinstance(x, arms.Run):
        return {"run": pack({k: getattr(x, k) for k in ("case", "trace", "asked", "said", "use")})}
    if isinstance(x, dict):
        return {"dict": [[pack(k), pack(v)] for k, v in x.items()]}
    if isinstance(x, (tuple, set)):
        return {type(x).__name__: [pack(v) for v in x]}
    if isinstance(x, list):
        return [pack(v) for v in x]
    if x is None or isinstance(x, (str, int, float, bool)):
        return x
    raise TypeError("存不了：" + type(x).__name__)


def unpack(x):
    if isinstance(x, list):
        return [unpack(v) for v in x]
    if not isinstance(x, dict):
        return x
    (kind, v), = x.items()
    if kind == "dict":
        return {unpack(k): unpack(w) for k, w in v}
    if kind == "run":
        d = unpack(v)
        run = arms.Run(None, d["case"])
        run.__dict__.update(d)
        return run
    return dict(tuple=tuple, set=set)[kind](unpack(w) for w in v)


class DB:
    def __init__(self, path=":memory:"):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.con = sqlite3.connect(str(path), check_same_thread=False)
        self.con.executescript("PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA foreign_keys=ON; PRAGMA secure_delete=ON;" + SCHEMA)

    def run(self, *steps):
        """几步一起成功或一起不算，返回最后一步查到的行。"""
        with self.lock, self.con:
            for sql, args in steps:
                rows = self.con.execute(sql, args).fetchall()
            return rows

    def tidy(self):
        """删掉放了太久的半截练习，和什么都没留下的学生。"""
        self.run(("DELETE FROM practices WHERE updated < ?", (time.time() - STALE,)),
                 ("DELETE FROM students WHERE remember = 0 AND id NOT IN (SELECT student FROM practices)", ()))

    def close(self):
        with self.lock:
            self.con.close()


class Student:
    """一个学生在库里的那一份。memory.Memory 用 load、save、clear 读写长期记录。"""
    def __init__(self, db, code):
        self.db, self.id = db, ident(code)

    def exists(self):
        return bool(self.db.run(("SELECT 1 FROM students WHERE id = ?", (self.id,))))

    def _join(self):
        return "INSERT OR IGNORE INTO students(id, created) VALUES(?, ?)", (self.id, time.strftime("%Y-%m-%d %H:%M:%S"))

    def load(self):
        row = self.db.run(("SELECT remember FROM students WHERE id = ?", (self.id,)))
        poems = self.db.run(("SELECT poem, task, title, level, last, due, lines FROM poems WHERE student = ?", (self.id,)))
        log = self.db.run(("SELECT date, poem, title, task, mode, total, missed FROM history WHERE student = ? ORDER BY id", (self.id,)))
        return dict(on=bool(row and row[0][0]),
                    poems={p + "｜" + t: dict(title=n, task=t, level=v, last=last, due=due, lines=json.loads(x)) for p, t, n, v, last, due, x in poems},
                    log=[dict(date=d, key=p, title=n, task=t, mode=m, total=c, missed=json.loads(x)) for d, p, n, t, m, c, x in log])

    def save(self, data):
        me = (self.id,)
        self.db.run(self._join(), ("UPDATE students SET remember = ? WHERE id = ?", (int(data["on"]), self.id)),
                    ("DELETE FROM poems WHERE student = ?", me), ("DELETE FROM history WHERE student = ?", me),
                    *[("INSERT INTO poems VALUES(?,?,?,?,?,?,?,?)", (self.id, k.rsplit("｜", 1)[0], x["task"], x["title"], x["level"], x["last"], x["due"], J(x["lines"]))) for k, x in data["poems"].items()],
                    *[("INSERT INTO history(student, date, poem, title, task, mode, total, missed) VALUES(?,?,?,?,?,?,?,?)", (self.id, x["date"], x["key"], x["title"], x["task"], x["mode"], x["total"], J(x["missed"]))) for x in data.get("log") or []])

    def clear(self):
        me = (self.id,)
        self.db.run(("DELETE FROM poems WHERE student = ?", me), ("DELETE FROM history WHERE student = ?", me), ("UPDATE students SET remember = 0 WHERE id = ?", me))

    def keep(self, practice, record=None):
        """每走一步存一次；做完就删。"""
        if practice.phase == "done":
            return self.db.run(("DELETE FROM practices WHERE student = ?", (self.id,)))
        state = {k: v for k, v in practice.__dict__.items() if k != "client"}
        self.db.run(self._join(), ("INSERT OR REPLACE INTO practices VALUES(?,?,?,?,?,?,?,?)", (
            self.id, practice.p["title"], practice.task, practice.mode, practice.phase, J(pack(state)), J(dict(meta=record.meta, voice=record.voice)) if record else None, time.time())))

    def resume(self, folder):
        """接回没做完的练习：(练习, 评测记录)。没有，或者程序改过以后对不上了，就是 (None, None)。"""
        rows = self.db.run(("SELECT state, record FROM practices WHERE student = ?", (self.id,)))
        if not rows:
            return None, None
        try:
            d = unpack(json.loads(rows[0][0]))
            p = Practice(d["p"], d["mode"], d["task"], None, d["style"])
            p.__dict__.update(d)
            p.view()
        except (KeyError, ValueError, TypeError, IndexError, AttributeError):
            self.db.run(("DELETE FROM practices WHERE student = ?", (self.id,)))
            return None, None
        r = None
        if rows[0][1]:
            r = Record.__new__(Record)
            r.__dict__.update(json.loads(rows[0][1]), practice=p, folder=Path(folder))
        return p, r
