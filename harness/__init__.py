"""读取项目根目录的 .env（没有就跳过）。已经设好的环境变量优先，不会被它覆盖。"""
import os
from pathlib import Path


def load_env(path):
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return
    for line in lines:
        name, eq, value = line.strip().partition("=")
        if eq and not name.startswith("#") and value.strip():
            os.environ.setdefault(name.strip(), value.strip().strip("'\""))


if os.environ.get("RT_ENV") != "off":  # 自动测试不读，免得结果随各人的配置变化
    load_env(Path(__file__).resolve().parent.parent / ".env")
