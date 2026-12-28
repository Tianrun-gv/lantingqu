"""练习时的状态（可选，默认关闭）：摄像头里有没有看到正脸。

- 画面每秒一张，只在内存里看一眼就丢，不存盘、不外传，也不认人是谁。
- 只说看到了什么，不打“专注分”：侧脸、低头、离开都是“没看到正脸”，分不出是哪一种；低头看书可能很专心，盯着屏幕也可能在走神。
- 不影响成绩，也不告诉引导 agent。测试模式做完之前不提醒、不显示。"""
import functools, threading, time

AWAY = 5       # 连续几秒没看到正脸，才记一次
NUDGE = 30     # 辅助记忆里，这么久没看到正脸、又没有打字说话，提醒一次；每句最多一次
GAP = 4        # 两张画面隔得比这久，中间不计时
SHORT = 10     # 看的时间不到这么久，不给结果
_lock = threading.Lock()


@functools.lru_cache(1)
def _model():
    import cv2
    return cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")


def look(jpeg):
    """这张画面里有没有正脸。用 OpenCV 自带的人脸识别；画面打不开时报 ValueError。"""
    import cv2, numpy as np
    if not jpeg.startswith(b"\xff\xd8"):
        raise ValueError
    img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_GRAYSCALE)
    if img is None or max(img.shape) > 1280 or min(img.shape) < 60:
        raise ValueError
    small = min(img.shape) // 10  # 更小的多半是认错，或者是远处的别人
    with _lock:
        return len(_model().detectMultiScale(cv2.equalizeHist(img), 1.1, 5, minSize=(small, small))) > 0


class Focus:
    """一次练习里的状态。连续两张一样才算变，免得一闪而过也记一次。"""

    def __init__(self, quiet, look=look, clock=time.monotonic):
        self.quiet, self.look, self.clock = quiet, look, clock  # quiet：测试模式，中途什么都不说
        self.now = self.before = self.last = self.where = None
        self.seen = self.unseen = self.gone = self.idle = 0.0
        self.away, self.nudged = [], set()

    def frame(self, jpeg, item, active=False):
        """收一张画面。item 是现在练到第几句；active 表示学生正在打字或说话。返回要不要提醒。"""
        saw, t = self.look(jpeg), self.clock()
        passed = t - self.last if self.last is not None else 0
        self.last = t
        if passed > GAP:  # 中间断过，不知道发生了什么，重新开始看
            self._back()
            self.now = self.before = None
            passed = self.idle = 0
        if self.now is None or saw == self.before:
            if saw and not self.now:
                self._back()
            self.now = saw
        self.before = saw
        if self.now:
            self.seen, self.idle = self.seen + passed, 0
            return False
        self.unseen, self.gone = self.unseen + passed, self.gone + passed
        self.where = self.where or item
        self.idle = 0 if active else self.idle + passed
        if self.quiet or self.idle < NUDGE or item in self.nudged:
            return False
        self.nudged.add(item)
        return True

    def _back(self):
        if self.gone >= AWAY:
            self.away.append(dict(item=self.where, seconds=round(self.gone)))
        self.gone, self.where = 0.0, None

    def report(self):
        self._back()
        total = self.seen + self.unseen
        return dict(total=round(total), seen=round(self.seen), away=self.away) if total >= SHORT else dict(total=round(total))
