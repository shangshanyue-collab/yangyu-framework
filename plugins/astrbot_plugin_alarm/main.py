# 开源版：路径与名字都从这里取，别写死
import os as _os
MEM_DIR = _os.environ.get("JN_MEM", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data"))
BASE_DIR = _os.environ.get("JN_BASE", _os.path.dirname(_os.path.abspath(__file__)))
# -*- coding: utf-8 -*-
"""她真的能"叫你"：闹钟/提醒

越越说「八点叫我」「八点半提醒我喝水」「明早七点叫我起来」——
她就记下来，到点自己发 QQ 消息过来（不用他先说话）。

存：<JN_MEM>/提醒.jsonl
到点由后台线程发，发完标记 done，并把这句话写进共同历史（她也记得叫过你）。
"""
import asyncio
import io
import json
import os
import re
import time
import urllib.request
from datetime import datetime, timedelta

from astrbot.api import logger, star
from astrbot.api.event import AstrMessageEvent, filter

MEM = MEM_DIR
STORE = os.path.join(MEM, "提醒.jsonl")
SHARED = os.path.join(MEM, "共享_私聊.txt")
ONEBOT = "http://127.0.0.1:3000"
TOKEN = os.environ.get("QQ_TOKEN", "REDACTED_QQ_TOKEN")
MASTER = YOUR_QQ

# 中文数字 → 阿拉伯
CN = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
      "六": 6, "七": 7, "八": 8, "九": 9, "十": 10, "十一": 11, "十二": 12}

INTENT = re.compile(r"(叫我|喊我|提醒我|叫我起来|别忘了?叫|叫我一声)")
TIME_HH = re.compile(r"(凌晨|早上|上午|中午|下午|傍晚|晚上|明早|明天早上)?\s*"
                     r"([零一二两三四五六七八九十\d]{1,3})\s*[点時时:：]\s*([0-5]?\d)?\s*分?")


def _cn2int(s):
    s = (s or "").strip()
    if s.isdigit():
        return int(s)
    if s in CN:
        return CN[s]
    # 十一 / 十二 / 二十三 这种
    if "十" in s:
        a, _, b = s.partition("十")
        return (CN.get(a, 1) if a else 1) * 10 + (CN.get(b, 0) if b else 0)
    return None


def parse_time(text, now=None):
    """从一句话里抠出目标时刻。返回 datetime 或 None。"""
    now = now or datetime.now()
    t = text or ""
    m = TIME_HH.search(t)
    if not m:
        return None
    prefix, hh, mm = m.group(1) or "", m.group(2), m.group(3)
    h = _cn2int(hh)
    if h is None or h > 24:
        return None
    mi = int(mm) if mm else 0
    # 点半 / 点一刻 / 点三刻：只看"点"后面紧挨着的两三个字
    tail = t[m.end():m.end() + 3]
    if not mm:
        if tail.startswith("半"):
            mi = 30
        elif tail.startswith("三刻"):
            mi = 45
        elif tail.startswith("一刻"):
            mi = 15
    if prefix in ("下午", "傍晚", "晚上") and h < 12:
        h += 12
    if prefix == "凌晨" and h == 12:
        h = 0
    if prefix == "中午" and h < 11:
        h += 12
    target = now.replace(hour=h % 24, minute=mi, second=0, microsecond=0)
    if "明早" in t or "明天" in t:
        target += timedelta(days=1)
    if target <= now:                       # 今天已经过了 → 明天
        target += timedelta(days=1)
    return target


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
    except Exception:
        pass


def send_qq(text):
    try:
        body = json.dumps({"user_id": MASTER,
                           "message": [{"type": "text", "data": {"text": text}}]},
                          ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(ONEBOT + "/send_private_msg", data=body,
                                     headers={"Authorization": "Bearer " + TOKEN,
                                              "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8")).get("status") == "ok"
    except Exception as e:
        logger.warning("[alarm] 发不出去 %r" % (e,))
        return False


def _note(line):
    try:
        with io.open(SHARED, "a", encoding="utf-8") as f:
            f.write("[%s] 我: %s\n" % (datetime.now().strftime("%m-%d %H:%M"), line))
    except Exception:
        pass


class Alarm(star.Star):
    def __init__(self, context, config=None):
        super().__init__(context, config)
        self._task = None

    # ---------- 记下他的要求 ----------
    @filter.on_llm_request(priority=1)
    async def catch(self, event: AstrMessageEvent, req):
        try:
            txt = (getattr(event, "message_str", "") or "").strip()
            if not txt or not INTENT.search(txt):
                return
            target = parse_time(txt)
            if not target:
                return
            words = txt
            item = {"at": target.strftime("%Y-%m-%d %H:%M"), "said": words[:60],
                    "created": datetime.now().strftime("%Y-%m-%d %H:%M"), "done": False}
            items = _load()
            items.append(item)
            _save(items[-30:])
            logger.info("[alarm] 记下提醒：%s → %s" % (item["at"], words[:30]))
            # 告诉她"这事已经落到系统里了"，免得她嘴上答应、实际没做
            req.system_prompt = (req.system_prompt or "") + (
                "\n\n【系统提醒】他刚让你在 %s 叫他/提醒他（原话：%s）。"
                "**这条已经记进闹钟了，系统会准时发，你不用承诺别的时间，也别再问几点了。**"
                % (target.strftime("%H:%M"), words[:40]))
        except Exception as e:
            logger.warning("[alarm] catch %r" % (e,))

    # ---------- 到点发 ----------
    async def _loop(self):
        await asyncio.sleep(15)
        while True:
            try:
                items = _load()
                now = datetime.now()
                changed = False
                for it in items:
                    if it.get("done"):
                        continue
                    try:
                        at = datetime.strptime(it.get("at") or "", "%Y-%m-%d %H:%M")
                    except Exception:
                        continue
                    if at <= now:
                        # 该叫他了：话说得糙一点，像她
                        text = it.get("say") or "到点了。你说的让你记着的事——%s。" % (
                            (it.get("said") or "")[:20])
                        if send_qq(text):
                            _note(text)
                            it["done"] = True
                            changed = True
                            logger.info("[alarm] 叫了：%s" % text[:30])
                        else:
                            it["retry"] = int(it.get("retry") or 0) + 1
                            if it["retry"] > 20:
                                it["done"] = True
                                changed = True
                if changed:
                    _save(items)
            except Exception as e:
                logger.warning("[alarm] loop %r" % (e,))
            await asyncio.sleep(20)

    async def initialize(self):
        if self._task and not self._task.done():
            self._task.cancel()
        self._task = asyncio.create_task(self._loop())
