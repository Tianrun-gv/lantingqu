"""多人：每个学生一个座位，互不影响；都要用模型时，按先来后到排队。"""
import re, secrets, threading, time
from .modes import NotAllowed

LETTERS = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # 去掉了 0 O 1 I L，免得抄错
CODE = re.compile(f"[{LETTERS}]{{8}}")
new_code = lambda: "".join(secrets.choice(LETTERS) for _ in range(8))
tidy_code = lambda s: re.sub(r"[\s\-－—]", "", str(s)).upper()


class Line:
    """排队用模型。一个学生的调用是一次接一次的，所以先来先用就公平，谁也占不满。"""
    def __init__(self, slots, most=40):
        self.slots, self.most, self.running, self.waiting, self.cond = slots, most, 0, [], threading.Condition()

    def full(self):
        return len(self.waiting) >= self.most

    def ahead(self, who):
        """前面还有几个人在等；没在排队是 None。"""
        with self.cond:
            return next((i for i, t in enumerate(self.waiting) if t[0] == who), None)

    def use(self, who, work):
        ticket = [who]
        with self.cond:
            self.waiting.append(ticket)
            self.cond.wait_for(lambda: self.running < self.slots and self.waiting[0] is ticket)
            self.waiting.pop(0)
            self.running += 1
            self.cond.notify_all()
        try:
            return work()
        finally:
            with self.cond:
                self.running -= 1
                self.cond.notify_all()


class Turn:
    """替某个学生去排队的模型客户端，用法和原来的一样。"""
    def __init__(self, line, client, who):
        self._line, self._client, self._who = line, client, who

    def __getattr__(self, name):
        return getattr(self._client, name)

    def with_seed(self, seed):
        return Turn(self._line, self._client.with_seed(seed), self._who)

    def chat(self, *a, **k):
        return self._line.use(self._who, lambda: self._client.chat(*a, **k))


class Hub:
    def __init__(self, make, slots=4, room=500):
        """make(hub, code)：给这个练习码准备一个座位，座位要有 lock、used 和 known()。"""
        self.make, self.room, self.seats, self.lock = make, room, {}, threading.Lock()
        self.client, self.model, self.line = None, "关闭", Line(slots)
        self.booking = threading.Lock()  # 参加评测的编号，一次只给一台设备开始

    def client_for(self, code):
        c = self.client
        return Turn(self.line, c, code) if c else None

    def seat(self, code, sit=False):
        """sit 为假时只是看看，不占座位，坐满了也能看。"""
        with self.lock:
            s = self.seats.get(code)
            if not s:
                s = self.make(self, code)
                if not sit:
                    return s
                if len(self.seats) >= self.room:
                    self._free()
                self.seats[code] = s
            s.used = time.time()
            return s

    def _free(self):
        """坐满了，请离开最久的让出座位。没做完的练习在数据库里，回来还能接着做。"""
        for k, s in sorted(self.seats.items(), key=lambda e: e[1].used):
            if time.time() - s.used > 120 and not s.lock.locked():
                del self.seats[k]
                return
        raise NotAllowed("现在用的人太多了，请过一会儿再来")

    def find(self, code):
        """用已有的练习码进来。"""
        code = tidy_code(code)
        if not CODE.fullmatch(code) or not (code in self.seats or self.make(self, code).known()):
            raise NotAllowed("没有找到这个练习码，请看看有没有输错。没打开“记住我常错的地方”的，做完后不会留下记录。")
        return code
