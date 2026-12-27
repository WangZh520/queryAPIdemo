"""Prompt 模板加载 / 渲染：从 settings.paths.prompts_dir 读取并替换 ``{{var}}``。

替代各处散落的 ``.read_text(encoding="utf-8")`` + ``.replace("{{…}}", …)`` 链。
"""
from pathlib import Path

from config import settings


def load(name: str) -> str:
    """按文件名加载模板（文件名可含子目录，如 "integrate.md"）。"""
    return (Path(settings.paths.prompts_dir) / name).read_text(encoding="utf-8")


def render(name: str, **values) -> str:
    """加载模板并替换 ``{{key}}`` 占位符。值先转成字符串；None 会替换为 "null"。"""
    text = load(name)
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", "null" if value is None else str(value))
    return text
