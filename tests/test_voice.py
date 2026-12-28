import gzip, json, os, struct, sys, unittest
from unittest import mock
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import serve
from harness import voice
from harness.modes import NotAllowed, compare_recital

POEM = "客路青山外，行舟绿水前。潮平两岸阔，风正一帆悬。海日生残夜，江春入旧年。乡书何处达，归雁洛阳边。"


def reply(kind, flags, body):
    data = gzip.compress(json.dumps(body, ensure_ascii=False).encode())
    return bytes([0x11, kind << 4 | flags, 0x11, 0]) + (struct.pack(">i", 3) if flags & 1 else b"") + struct.pack(">I", len(data)) + data


class Voice(unittest.TestCase):
    def test_same_sound_is_not_a_mistake(self):
        self.assertEqual(voice.same_sound(POEM, "海日升残夜"), "海日生残夜")
        self.assertEqual(voice.same_sound(POEM, POEM), POEM)

    def test_different_sound_is_still_wrong(self):
        for bad in ("海日落残夜", "海月生残夜", "江水入旧年", "风正一帆飞"):
            self.assertEqual(voice.same_sound(POEM, bad), bad)
        said = voice.same_sound(POEM, POEM.replace("旧年", "新年"))
        self.assertEqual([i for i, x in enumerate(compare_recital(POEM, said)) if x["status"] != "对"], [5])

    def test_typed_text_is_compared_by_character(self):
        app = serve.App()
        i = next(i for i, p in enumerate(serve.LIB["recite"]) if p["title"] == "次北固山下")
        for by_voice, want in ((False, "有错"), (True, "对")):
            app.start(dict(mode="test", task="recite", passage=i))
            app.act(dict(do="submit", text=serve.LIB["recite"][i]["original"].replace("海日生", "海日升"), voice=by_voice))
            self.assertEqual(app.practice.round1[4], want)

    def test_frames(self):
        f = voice.frame(2, 2, 0, b"\1\0")
        self.assertEqual((f[1], gzip.decompress(f[8:])), (0x22, b"\1\0"))
        self.assertEqual(voice.parse(reply(9, 3, dict(result=dict(text="鹅鹅鹅")))), ("鹅鹅鹅", True))
        self.assertEqual(voice.parse(reply(9, 0, {})), (None, False))
        self.assertRaises(RuntimeError, voice.parse, bytes([0x11, 0xF0, 0x11, 0]) + struct.pack(">II", 45000001, 0))

    def test_missing_config_falls_back_to_typing(self):
        with mock.patch.dict(os.environ, {n: "" for n in voice.FIELDS.values()}):
            app = serve.App()
            self.assertFalse(app.state()["voice"])
            self.assertRaises(NotAllowed, app.listen, "start", None, b"")


if __name__ == "__main__":
    unittest.main()
