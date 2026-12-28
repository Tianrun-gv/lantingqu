"""检查“看没看到正脸”准不准：python evals/face_check.py
用 scikit-image 自带的公开图片：LFW 小图 200 张（100 张人脸、100 张不是），宇航员照片一张，和二十几张没有人的图。
只能说明识别程序大致可用。没有孩子的脸、没有侧脸和低头的图，也没有真实摄像头画面。"""
import glob, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cv2, numpy as np, skimage
from harness import focus

D = os.path.join(os.path.dirname(skimage.__file__), "data")
jpg = lambda im: cv2.imencode(".jpg", im)[1].tobytes()


def scene(im, size, w=640, h=480, bg=120):
    """把图贴在画面中下方，size 是图高占画面高的比例。"""
    c, n = np.full((h, w, 3), bg, np.uint8), int(h * size)
    c[h - n:, w // 2 - n // 2:w // 2 - n // 2 + n] = cv2.resize(im, (n, n), interpolation=cv2.INTER_CUBIC)
    return c


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    man = cv2.imread(os.path.join(D, "astronaut.png"))
    for s in (1, .8, .6, .45, .3):
        print(f"照片占画面高 {s:.0%}（脸约占 {s * .2:.0%}）：", focus.look(jpg(scene(man, s))))
    for a in (10, 20, 30):
        print(f"歪头 {a} 度：", focus.look(jpg(cv2.warpAffine(scene(man, 1), cv2.getRotationMatrix2D((320, 240), a, 1), (640, 480), borderValue=(120,) * 3))))
    for k in (.5, .2):
        print(f"亮度 {k:.0%}：", focus.look(jpg((scene(man, 1) * k).astype(np.uint8))))
    t, x = time.time(), np.load(os.path.join(D, "lfw_subset.npy"))
    x = (255 * (x - x.min()) / (x.max() - x.min())).astype(np.uint8)
    hit = [focus.look(jpg(scene(cv2.cvtColor(im, cv2.COLOR_GRAY2BGR), .5))) for im in x]
    print(f"LFW 小图：100 张人脸认出 {sum(hit[:100])} 张；100 张不是人脸的，认错 {sum(hit[100:])} 张；每张 {(time.time() - t) / 200 * 1000:.0f} 毫秒")
    others = [f for e in ("png", "jpg") for f in glob.glob(f"{D}/*.{e}") if "astronaut" not in f and min(cv2.imread(f).shape[:2]) >= 60]
    wrong = [os.path.basename(f) for f in others if focus.look(jpg(cv2.resize(cv2.imread(f), (640, 480))))]
    print(f"没有人脸的图 {len(others)} 张，认错 {len(wrong)} 张", wrong)
