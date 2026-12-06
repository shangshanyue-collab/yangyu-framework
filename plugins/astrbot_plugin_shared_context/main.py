# 开源版：路径与名字都从这里取，别写死
import os as _os
MEM_DIR = _os.environ.get("JN_MEM", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data"))
BASE_DIR = _os.environ.get("JN_BASE", _os.path.dirname(_os.path.abspath(__file__)))
# -*- coding: utf-8 -*-
"""跨频道上下文互通：让群聊和私聊共享「最近发生了什么」。

- 群聊、私聊各自记录最近动态（带时间 + 昵称，滚动保留，自动去重）；
- 每次生成回复前，把「另一个频道」最近若干条注入上下文；
- 这样她在私聊里知道群里刚聊了什么，在群里也知道私聊刚说了什么。

注意：只用能确定触发的 hook（on_llm_request / on_decorating_result）。
"""
import datetime
import os
import re

from astrbot.api import star
from astrbot.api.event import AstrMessageEvent, filter

try:
    from astrbot.core.message.components import Plain
except Exception:
    try:
        from astrbot.api.message_components import Plain
    except Exception:
        Plain = None

GROUP_LOG = os.path.join(MEM_DIR, r"\共享_群.txt")
MASTER_QQ_STR = "YOUR_QQ"
PRIVATE_LOG = os.path.join(MEM_DIR, r"\共享_私聊.txt")
DEBUG_LOG = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "shared_context_debug.log")

KEEP_LINES = 200
INJECT_LINES = 24
MAX_CHARS_PER_LINE = 50


def _now_hm() -> str:
    return datetime.datetime.now().strftime("%m-%d %H:%M")


def _truncate(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", (s or "").strip())
    return s if len(s) <= n else s[:n] + "…"


class Main(star.Star):
    def __init__(self, context: star.Context):
        self.context = context

    # ---------- 调试 ----------
    @staticmethod
    def _dbg(*parts):
        try:
            with open(DEBUG_LOG, "a", encoding="utf-8") as f:
                f.write(
                    datetime.datetime.now().strftime("%H:%M:%S")
                    + " | "
                    + " | ".join(str(p) for p in parts)
                    + "\n"
                )
        except Exception:
            pass

    # ---------- 频道判断 ----------
    @staticmethod
    def _is_group(event: AstrMessageEvent) -> bool:
        # 多渠道判断（SnowLuma 那边不同版本字段不一样）
        try:
            gid = event.get_group_id()
            if gid:
                return True
        except Exception:
            pass
        try:
            mo = getattr(event, "message_obj", None)
            for attr in ("group_id", "group"):
                v = getattr(mo, attr, None) if mo is not None else None
                if v:
                    return True
        except Exception:
            pass
        origin = (getattr(event, "unified_msg_origin", "") or "")
        low = origin.lower()
        # origin 里写着 GroupMessage / FriendMessage，最准
        if "groupmessage" in low or "group" in low or "群" in origin:
            return True
        if "friendmessage" in low or "private" in low:
            return False
        return False

    def _path_for(self, event: AstrMessageEvent) -> str:
        return GROUP_LOG if self._is_group(event) else PRIVATE_LOG

    def _other_path(self, event: AstrMessageEvent) -> str:
        return PRIVATE_LOG if self._is_group(event) else GROUP_LOG

    # ---------- 读写 ----------
    def _append(self, path: str, who: str, text: str) -> None:
        line = "[%s] %s: %s" % (
            _now_hm(),
            _truncate(who, 12),
            _truncate(text, MAX_CHARS_PER_LINE),
        )
        try:
            lines = []
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    lines = f.read().splitlines()
            # 去重：跟最后一条一模一样就不重复写
            if lines and lines[-1].split(": ", 1)[-1] == line.split(": ", 1)[-1]:
                return
            # 只记文字内容（跳过纯 [图片] 之类）
            lines.append(line)
            if len(lines) > KEEP_LINES:
                lines = lines[-KEEP_LINES:]
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        except Exception as e:
            self._dbg("APPEND_ERR", repr(e)[:100])

    @staticmethod
    def _read_recent(path: str, n: int):
        """只取最近 8 小时的记录——过期的旧话不再往她脑子里灌。"""
        try:
            if not os.path.exists(path):
                return []
            now = datetime.datetime.now()
            with open(path, "r", encoding="utf-8") as f:
                lines = [l for l in f.read().splitlines() if l.strip()]
            fresh = []
            for l in lines:
                m = re.match(r"^\[(\d{2})-(\d{2}) (\d{2}):(\d{2})\] ", l)
                if m:
                    try:
                        t = now.replace(month=int(m.group(1)), day=int(m.group(2)),
                                        hour=int(m.group(3)), minute=int(m.group(4)),
                                        second=0, microsecond=0)
                        age_h = (now - t).total_seconds() / 3600.0
                        if age_h > 8 or age_h < -1:
                            continue
                    except Exception:
                        pass
                fresh.append(l)
            return fresh[-n:]
        except Exception:
            return []

    # ---------- 记录：用户消息 + 注入 ----------
    @filter.on_llm_request()
    async def on_request(self, event: AstrMessageEvent, req):
        try:
            channel = "群" if self._is_group(event) else "私聊"
            text = (event.message_str or "").strip()
            self._dbg("ON_REQUEST", "channel=" + channel, "text=" + text[:50])

            # 1) 记录这条用户消息
            if text:
                try:
                    who = event.get_sender_name() or "某人"
                except Exception:
                    who = "某人"
                self._append(self._path_for(event), who, text)

            # 2) 注入另一个频道最近的动态
            other = self._other_path(event)
            lines = self._read_recent(other, INJECT_LINES)
            if lines:
                other_label = "私聊" if other == PRIVATE_LOG else "群聊"
                req.system_prompt = (req.system_prompt or "") + (
                    "\n\n【最近%s里发生的事（你本人也在场，是你亲历的，可以自然提起，"
                    "但别刻意背出来、别说「我记得」，也别把那边说成「分身」)】\n%s"
                    % (other_label, "\n".join(lines))
                )

            # 2.5) 私聊里：注入你「刚才主动说过的话」，避免对方接话时你一脸懵
            if not self._is_group(event):
                try:
                    import time as _t
                    _p = os.path.join(MEM_DIR, "主动话题.txt")
                    if os.path.exists(_p):
                        with open(_p, "r", encoding="utf-8") as _f:
                            _parts = _f.read().split("|", 1)
                        age = _t.time() - float(_parts[0]) if len(_parts) >= 2 else 999999
                        print("[ctx] 主动话题: 存在, 距今 %.0f 秒" % age, flush=True)
                        if len(_parts) >= 2 and age < 30 * 60:
                            _msg = _parts[1].strip()
                            _basis = _parts[2].strip() if len(_parts) > 2 else ""
                            req.system_prompt = (req.system_prompt or "") + (
                                "\n\n【你刚才主动私聊对方说过的话（对方很可能是在接这个话茬）】\n"
                                + _msg
                                + ("\n【你当时心里是这么想的】" + _basis if _basis else "")
                                + "\n**这段话是你自己发的，别问「看什么」「你说什么」——先认下这句，再往下接。"
                                + "他要是嘴硬不认，你可以拿你当时的想法当依据说一句，但别把依据原样念出来。**"
                            )
                            print("[ctx] 已注入: " + _parts[1].strip()[:40], flush=True)
                        else:
                            print("[ctx] 过期，没注入（%.0f 秒）" % age, flush=True)
                except Exception:
                    pass

            # 3) 注入「你最近说过的话」，避免相同问题给相同答案
            mine = [
                l for l in self._read_recent(self._path_for(event), 14)
                if "] 我: " in l
            ]
            if mine:
                tails = ["- " + l.split("] 我: ", 1)[-1] for l in mine[-6:]]
                req.system_prompt = (req.system_prompt or "") + (
                    "\n\n【你最近说过的话（同样的问题别再给一模一样的答案；"
                    "换个说法、换个角度，或者干脆只回一半）】\n" + "\n".join(tails)
                )

            # 4) 不再注入任何"风格要求"——人格卡里已经有了。
            #    任何写在注入里的风格词（1~15字/无语气词/不用~）都会被模型当成台词念出来。
            #    这里什么都不加。
            pass
        except Exception as e:
            self._dbg("ON_REQUEST_ERR", repr(e)[:120])



    @filter.on_llm_response()
    async def _remember_reply(self, event: AstrMessageEvent, resp):
        """记下她这次生成的原文（语音回复时日志要靠它）。"""
        try:
            t = (getattr(resp, "completion_text", None) or "").strip()
            if t:
                setattr(event, "_j_llm_text", t)
        except Exception:
            pass

    # ---------- 记录：她自己的回复 ----------
    @filter.on_decorating_result()
    async def on_result(self, event: AstrMessageEvent):
        try:
            result = event.get_result()
            if result is None or Plain is None:
                return
            texts = [
                c.text
                for c in getattr(result, "chain", []) or []
                if isinstance(c, Plain) and c.text
            ]
            reply = "".join(texts).strip()
            # 语音回复：结果里只有音频组件，没有文字 → 用她刚生成的原文补上
            if not reply:
                reply = (getattr(event, "_j_llm_text", "") or "").strip()
            if not reply:
                return
            self._append(self._path_for(event), "我", reply)
        except Exception:
            pass
