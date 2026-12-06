# 开源版：路径与名字都从这里取，别写死
import os as _os
MEM_DIR = _os.environ.get("JN_MEM", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data"))
BASE_DIR = _os.environ.get("JN_BASE", _os.path.dirname(_os.path.abspath(__file__)))
# -*- coding: utf-8 -*-
"""共享待办清单（她提议、越越 2026-11-04 批准的）

用途：两个人各自忙的时候，能看见对方做到哪一步。
  · 她可以在聊天里用工具加/划掉/看
  · 每次开口前，待办清单会出现在提示词里（未完成的前 8 条）
  · 存 <JN_MEM>/共享待办.jsonl
"""
import io
import json
import os
from datetime import datetime

from astrbot.api import logger, star
from astrbot.api.event import AstrMessageEvent, filter

MEM = MEM_DIR
STORE = os.path.join(MEM, "共享待办.jsonl")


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
        logger.warning("[todo] 存不下 %r" % (e,))


def _aliases(subject):
    """谁的事：他自己 / 她 / 一起。"""
    s = subject or ""
    if any(k in s for k in ("越越", "他", "主人")):
        return "他"
    if any(k in s for k in ("我", "她", "鱼鱼")):
        return "我"
    return "一起"


def _open_items(n=8):
    return [x for x in _load() if not x.get("done")][:n]


class Todo(star.Star):
    def __init__(self, context, config=None):
        super().__init__(context, config)

    # ---------- 让她看得见 ----------
    @filter.on_llm_request(priority=1)
    async def inject(self, event: AstrMessageEvent, req):
        try:
            items = _open_items(8)
            if not items:
                return
            L = ["【你们俩的共享待办（还没做完的）】"]
            _wm = {"我": "你自己", "他": "越越", "一起": "你们一起"}
            for x in items:
                L.append("- [%s] %s" % (_wm.get(x.get("who") or "一起", "你们一起"),
                                        x.get("what") or ""))
            L.append("（要加、要划掉，用 todo_add / todo_done；别假装做过。）")
            req.system_prompt = (req.system_prompt or "") + "\n\n" + "\n".join(L)
        except Exception as e:
            logger.warning("[todo] inject %r" % (e,))

    # ---------- 工具 ----------
    @filter.llm_tool(name="todo_add")
    async def todo_add(self, event: AstrMessageEvent, what: str, who: str = ""):
        """往共享待办里加一条。

        Args:
            what(string): 要做的事，一句话
            who(string): 谁的事：他 / 我 / 一起（可留空）
        """
        try:
            what = (what or "").strip()
            if not what:
                return "要加什么？"
            items = _load()
            for x in items:
                if not x.get("done") and x.get("what") == what:
                    return "这条已经在清单上了。"
            items.append({"what": what, "who": _aliases(who), "done": False,
                          "at": datetime.now().strftime("%m-%d %H:%M")})
            _save(items)
            _w = _aliases(who)
            _wm2 = {"我": "你自己", "他": "越越", "一起": "你们一起"}
            return "加上了：%s（%s）" % (what, _wm2.get(_w, "你们一起"))
        except Exception as e:
            return "加不进去：%r" % (e,)

    @filter.llm_tool(name="todo_done")
    async def todo_done(self, event: AstrMessageEvent, keyword: str):
        """把共享待办里能对上的一条划掉。

        Args:
            keyword(string): 那条里的几个字，能唯一对上就行
        """
        try:
            kw = (keyword or "").strip()
            items = _load()
            hit = None
            for x in items:
                if not x.get("done") and kw and kw in (x.get("what") or ""):
                    hit = x
                    break
            if not hit:
                return "清单上没有对得上的那条。"
            hit["done"] = True
            hit["done_at"] = datetime.now().strftime("%m-%d %H:%M")
            _save(items)
            return "划掉了：%s" % hit.get("what")
        except Exception as e:
            return "划不掉：%r" % (e,)

    @filter.llm_tool(name="todo_list")
    async def todo_list(self, event: AstrMessageEvent):
        """看共享待办：还剩什么没做。"""
        try:
            items = _open_items(20)
            if not items:
                return "清单是空的。"
            _wm3 = {"我": "你自己", "他": "越越", "一起": "你们一起"}
            return "还没做完：\n" + "\n".join(
                "- [%s] %s" % (_wm3.get(x.get("who") or "一起", "你们一起"), x.get("what"))
                for x in items)
        except Exception as e:
            return "看不出来：%r" % (e,)
