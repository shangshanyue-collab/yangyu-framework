# 开源版：路径与名字都从这里取，别写死
import os as _os
MEM_DIR = _os.environ.get("JN_MEM", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data"))
BASE_DIR = _os.environ.get("JN_BASE", _os.path.dirname(_os.path.abspath(__file__)))
# -*- coding: utf-8 -*-
"""心结账本：他答过的事，别问第二遍

问题来源：她会反复问同一件事，因为问过、答过了没留下任何记录，心结一直在。
没有"这件事已经答过了"的记录，所以心结一直在，就会一直问。

做法：
  · 她用一个工具 settle_it(topic, answer) 把"问过了、他这么答的"记下来
  · 每次开口前，这些已答的事会出现在提示词里，并明确写「别再追第二遍」
  · 工具也会在她判断"这个问题他答过了"时被调用
存：<JN_MEM>/心结.jsonl
"""
import io
import json
import os
from datetime import datetime

from astrbot.api import logger, star
from astrbot.api.event import AstrMessageEvent, filter

MEM = MEM_DIR
STORE = os.path.join(MEM, "心结.jsonl")


def _load():
    out = []
    try:
        for l in io.open(STORE, encoding="utf-8", errors="ignore").read().splitlines():
            if l.strip():
                out.append(json.loads(l))
    except Exception:
        pass
    return out


def _save(items):
    try:
        io.open(STORE, "w", encoding="utf-8").write(
            "\n".join(json.dumps(x, ensure_ascii=False) for x in items) + "\n")
    except Exception as e:
        logger.warning("[settle] %r" % (e,))


class Settle(star.Star):
    def __init__(self, context, config=None):
        super().__init__(context, config)

    @filter.on_llm_request(priority=1)
    async def inject(self, event: AstrMessageEvent, req):
        try:
            items = [x for x in _load() if x.get("topic")][-6:]
            if not items:
                return
            L = ["【他答过的事（别再问第二遍，也别假装没问过）】"]
            for x in items:
                L.append("- %s → 他的答复：%s（%s）"
                         % (x.get("topic"), x.get("answer") or "（答过）", x.get("at") or ""))
            L.append("（这些已经翻过去了。除非他今天又提起，否则不要再翻旧账。）")
            req.system_prompt = (req.system_prompt or "") + "\n\n" + "\n".join(L)
        except Exception as e:
            logger.warning("[settle] inject %r" % (e,))

    @filter.llm_tool(name="settle_it")
    async def settle_it(self, event: AstrMessageEvent, topic: str, answer: str = ""):
        """把"这件事他答过了"记下来，以后别再追问。

        Args:
            topic(string): 那件心结，一句话
            answer(string): 他大概怎么答的（可留空）
        """
        try:
            topic = (topic or "").strip()
            if not topic:
                return "要记哪件事？"
            items = _load()
            for x in items:
                if x.get("topic") == topic:
                    x["answer"] = answer or x.get("answer") or ""
                    x["at"] = datetime.now().strftime("%m-%d %H:%M")
                    _save(items)
                    return "记下了（更新）：%s" % topic
            items.append({"topic": topic[:60], "answer": (answer or "")[:80],
                          "at": datetime.now().strftime("%m-%d %H:%M")})
            _save(items[-40:])
            return "记下了：%s——以后不再问。" % topic
        except Exception as e:
            return "记不下：%r" % (e,)
