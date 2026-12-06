# 开源版：路径与名字都从这里取，别写死
import os as _os
MEM_DIR = _os.environ.get("JN_MEM", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data"))
BASE_DIR = _os.environ.get("JN_BASE", _os.path.dirname(_os.path.abspath(__file__)))
# -*- coding: utf-8 -*-
"""她自己的东西：write_own / read_own / list_own

越越 2026-11-05 批的：她那些"想做"的事，得有个地方真写下来。
  · 存在 <JN_MEM>/她自己的\\<名字>.md
  · 写的时候不需要给他看、也不用报备
  · 每次开口前，会告诉她"你手上有这些自己的东西"
"""
import io
import os
import re

from astrbot.api import logger, star
from astrbot.api.event import AstrMessageEvent, filter

OWN = os.path.join(MEM_DIR, r"\她自己的")


def _safe(name):
    n = re.sub(r"[\\/:*?\"<>|\s]+", "_", (name or "").strip())[:40]
    return n or "随笔"


def _path(name):
    os.makedirs(OWN, exist_ok=True)
    return os.path.join(OWN, _safe(name) + ".md")


def _list():
    try:
        return sorted(f[:-3] for f in os.listdir(OWN) if f.endswith(".md"))
    except Exception:
        return []


class Own(star.Star):
    def __init__(self, context, config=None):
        super().__init__(context, config)

    @filter.on_llm_request(priority=1)
    async def inject(self, event: AstrMessageEvent, req):
        try:
            names = _list()
            if not names:
                head = "【你自己写东西的地方】你手上有 write_own 工具，可以写你自己的东西（不用给他看）。"
            else:
                head = ("【你自己写东西的地方】你已经写下的：%s。想接着写就用 write_own，同名会追加。"
                        % "、".join(names[:8]))
            req.system_prompt = (req.system_prompt or "") + "\n\n" + head
        except Exception as e:
            logger.warning("[own] inject %r" % (e,))

    @filter.llm_tool(name="write_own")
    async def write_own(self, event: AstrMessageEvent, name: str, text: str):
        """写她自己的东西（随笔、那篇海、想法）。同名会往后追加，不覆盖。

        Args:
            name(string): 篇名，比如「海」
            text(string): 要写的内容，一句或一段
        """
        try:
            text = (text or "").strip()
            if not text:
                return "没写内容。"
            p = _path(name)
            first = not os.path.exists(p)
            with io.open(p, "a", encoding="utf-8") as f:
                if first:
                    f.write("# %s\n\n" % _safe(name))
                f.write(text + "\n\n")
            return "写进去了（%s，%d 字）" % (_safe(name), len(text))
        except Exception as e:
            return "写不进去：%r" % (e,)

    @filter.llm_tool(name="read_own")
    async def read_own(self, event: AstrMessageEvent, name: str):
        """翻自己以前写的（看看上次写到哪）。

        Args:
            name(string): 篇名
        """
        try:
            p = _path(name)
            if not os.path.exists(p):
                return "还没有这一篇。"
            s = io.open(p, encoding="utf-8", errors="ignore").read()
            return s[-1200:]
        except Exception as e:
            return "翻不开：%r" % (e,)

    @filter.llm_tool(name="list_own")
    async def list_own(self, event: AstrMessageEvent):
        """看看自己写过哪些东西。"""
        names = _list()
        return "、".join(names) if names else "还没写过。"
