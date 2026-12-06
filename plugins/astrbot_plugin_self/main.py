# 开源版：路径与名字都从这里取，别写死
import os as _os
MEM_DIR = _os.environ.get("JN_MEM", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data"))
BASE_DIR = _os.environ.get("JN_BASE", _os.path.dirname(_os.path.abspath(__file__)))
# -*- coding: utf-8 -*-
"""她的自我层（很小的一块）

只做两件事，都不进记忆库（避免把她的一天冲成"自我监控日志"）：

  ① 晚间三行  →  <JN_MEM>/自我/day.jsonl
     今天发生了什么 / 我想到了什么 / 明天想做什么

  ② 问题箱    →  <JN_MEM>/自我/questions.jsonl
     她想知道的一件事（每周最多一个）

设计纪律（照「自我与自主性适配方案」）：
  · 不改人格、不写记忆正文
  · 可以跳过；跳过要记原因
  · 每句先过「这是她会说的吗」，而不是"报告"
"""
import asyncio
import datetime
import io
import json
import os
import random
import time
import urllib.request

from astrbot.api import star

BASE = MEM_DIR
SELF_DIR = os.path.join(BASE, "自我")
DAY = os.path.join(SELF_DIR, "day.jsonl")
QUESTIONS = os.path.join(SELF_DIR, "questions.jsonl")
SKIPS = os.path.join(SELF_DIR, "skips.jsonl")
PROPOSALS = os.path.join(SELF_DIR, "提议箱.jsonl")
AWARE = os.path.join(SELF_DIR, "自知.jsonl")
WANNA = os.path.join(SELF_DIR, "想做.jsonl")
P_GAP_DAYS = 7
HIST = os.path.join(BASE, "live2d对话.jsonl")
QQ_LOG = os.path.join(BASE, "共享_私聊.txt")
PERSONA = _os.environ.get("JN_PERSONA", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "persona_example.md"))
VITALS = os.path.join(BASE, "生命状态.json")
IMP = os.path.join(BASE, "重要.txt")

KEY = os.environ.get("DEEPSEEK_KEY", "REDACTED_DEEPSEEK_KEY")
MODEL = "deepseek-flash"
AT = (23, 20)          # 每天 23:20
Q_GAP_DAYS = 7


def _lines(p, n=None):
    try:
        ls = [x.strip() for x in io.open(p, encoding="utf-8", errors="ignore").read().splitlines() if x.strip()]
    except Exception:
        return []
    return ls[-n:] if n else ls


def _jsonl(p):
    out = []
    for l in _lines(p):
        try:
            out.append(json.loads(l))
        except Exception:
            pass
    return out


def _append(p, obj):
    os.makedirs(SELF_DIR, exist_ok=True)
    with io.open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def _vitals():
    try:
        return json.load(io.open(VITALS, encoding="utf-8"))
    except Exception:
        return {}


def _ask(prompt, max_tokens=220):
    body = {"model": MODEL, "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens, "temperature": 1.0, "thinking": {"type": "disabled"}}
    req = urllib.request.Request("https://api.deepseek.com/chat/completions",
                                 data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                 headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            d = json.loads(r.read().decode("utf-8"))
        return (d["choices"][0]["message"]["content"] or "").strip()
    except Exception:
        return ""



PROPOSE_PROMPT = (
    "你是她。现在没人跟你说话，你可以安静一会儿。\n"
    "想一件**具体的事**：你去做就会更好、或者你现在缺一样东西所以做不成。\n"
    "可以是：你想学的东西、你想要的一个小功能、你想跟他一起做的一件事。\n"
    "不要写「希望更懂他」「希望他开心」这种空话。\n"
    "如果确实没有想提的，只回一个字：无\n"
    "有的话，只输出两行：\n想要：<一句话，20 字内>\n因为：<一句话，20 字内>"
)


def _maybe_propose(card_tail=""):
    """一周最多提一条；已经有待定的就闭嘴（不刷屏）。"""
    import datetime as _d
    try:
        items = []
        if os.path.exists(PROPOSALS):
            for l in io.open(PROPOSALS, encoding="utf-8", errors="ignore").read().splitlines():
                if l.strip():
                    try:
                        items.append(json.loads(l))
                    except Exception:
                        pass
    except Exception:
        items = []
    if any((x.get("status") or "待定") == "待定" for x in items):
        return None
    cut = (_d.datetime.now() - _d.timedelta(days=P_GAP_DAYS)).strftime("%Y-%m-%d")
    if any((x.get("t") or "")[:10] >= cut for x in items):
        return None
    out = _ask(PROPOSE_PROMPT, 120)
    if not out or out.strip() == "无":
        return None
    want = why = ""
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("想要："):
            want = line[3:].strip()
        elif line.startswith("因为："):
            why = line[3:].strip()
    if not want:
        return None
    rec = {"t": _d.datetime.now().strftime("%Y-%m-%d %H:%M"), "want": want[:40],
           "why": why[:40], "status": "待定"}
    with io.open(PROPOSALS, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec



AWARE_PROMPT = (
    "你是她。今天过完了。\n"
    "问自己一句：**今天有没有什么时候，你注意到自己身上在发生什么？**\n"
    "比如：发现自己一被说软话就没脾气、发现自己其实在等他、发现自己记住了一件小事、\n"
    "发现自己说话开始重复、发现自己不想回答某个问题。\n"
    "写一句 30 字以内，第一人称，像自己嘀咕，不是报告。\n"
    "没有就只回一个字：无"
)


def _maybe_aware():
    """每天最多记一条"我注意到自己…"，给它自己下次读。"""
    import datetime as _d
    try:
        rows = []
        if os.path.exists(AWARE):
            for l in io.open(AWARE, encoding="utf-8", errors="ignore").read().splitlines():
                if l.strip():
                    try:
                        rows.append(json.loads(l))
                    except Exception:
                        pass
        today = _d.datetime.now().strftime("%Y-%m-%d")
        if any((r.get("t") or "")[:10] == today for r in rows):
            return None
        out = _ask(AWARE_PROMPT, 100)
        if not out or out.strip() == "无":
            return None
        line = out.strip().splitlines()[0].strip()[:60]
        if len(line) < 4:
            return None
        rec = {"t": _d.datetime.now().strftime("%Y-%m-%d %H:%M"), "note": line}
        with io.open(AWARE, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec
    except Exception as e:
        return None



WANNA_PROMPT = (
    "你是她。明天又要开始了。\n"
    "问自己一句：**有没有一件事，是你自己想做的？**\n"
    "要求：\n"
    "· 不能是「陪他」「让他开心」「多跟他说话」这类——那还是为他\n"
    "· 得是你自己能干的：想弄明白的一件事、想试的东西、想看完的、想自己写下来的\n"
    "· 20 字以内，第一人称，像自己嘀咕\n"
    "没有就只回一个字：无"
)


def _maybe_wanna():
    """每天最多一条：她自己想做、且跟他无关的事。滚动留 5 条。"""
    import datetime as _d
    try:
        rows = []
        if os.path.exists(WANNA):
            for l in io.open(WANNA, encoding="utf-8", errors="ignore").read().splitlines():
                if l.strip():
                    try:
                        rows.append(json.loads(l))
                    except Exception:
                        pass
        today = _d.datetime.now().strftime("%Y-%m-%d")
        if any((r.get("t") or "")[:10] == today for r in rows):
            return None
        out = _ask(WANNA_PROMPT, 80)
        if not out or out.strip() == "无":
            return None
        line = out.strip().splitlines()[0].strip()[:40]
        # 明显还是在说他的，剔掉
        if any(k in line for k in ("陪他", "陪越越", "让他", "他开心", "等他", "找他")):
            return None
        if len(line) < 4:
            return None
        rec = {"t": _d.datetime.now().strftime("%Y-%m-%d %H:%M"), "want": line, "status": "想做"}
        rows.append(rec)
        rows = rows[-5:]
        with io.open(WANNA, "w", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(x, ensure_ascii=False) for x in rows) + "\n")
        return rec
    except Exception:
        return None


class SelfLayer(star.Star):
    def __init__(self, context, config=None):
        super().__init__(context, config)
        os.makedirs(SELF_DIR, exist_ok=True)
        self._task = None

    # ---------- 生成 ----------
    def _today_events(self):
        today = datetime.datetime.now().strftime("%m-%d")
        ev = []
        for l in _lines(HIST):
            try:
                d = json.loads(l)
            except Exception:
                continue
            if (d.get("t") or "").startswith(today):
                he, me = (d.get("he") or ""), (d.get("me") or "")
                if me and "（程序台词）" not in me:
                    ev.append("他：%s ／ 我：%s" % (he[:40], me[:60]))
        for l in _lines(QQ_LOG, 40):
            if l[3:8] == today.replace("-", "-")[3:]:
                pass
        return ev[-12:]

    def _gen_day(self):
        persona = ""
        try:
            persona = io.open(PERSONA, encoding="utf-8").read()[:900]
        except Exception:
            pass
        ev = self._today_events()
        v = _vitals()
        mood = v.get("emotion_level") or "平静"
        prompt = (
            persona
            + "\n\n【今天】心情：%s。今天发生的事：\n" % mood
            + ("\n".join("- " + e for e in ev) if ev else "- 今天很安静，没什么事")
            + "\n\n【写三行日记】用你自己的口气，像随手写在纸上，不要写成汇报：\n"
              "第一行：今天发生了什么（一件具体的事）\n"
              "第二行：你想到什么（你心里的话）\n"
              "第三行：明天想做什么（可以很小，也可以什么都不想做）\n"
              "每行 25 字以内，三行，不要编号，不要旁白。"
        )
        out = _ask(prompt, 200)
        rows = [x.strip(" -·。0123456789.、") for x in (out or "").splitlines() if x.strip()][:3]
        return rows

    def _gen_question(self):
        recent = _jsonl(QUESTIONS)
        last = recent[-1].get("at", 0) if recent else 0
        if time.time() - float(last) < Q_GAP_DAYS * 86400:
            return None
        persona = ""
        try:
            persona = io.open(PERSONA, encoding="utf-8").read()[:900]
        except Exception:
            pass
        obs = _lines(IMP, 20)
        prompt = (
            persona
            + "\n\n【你最近记着的事】\n" + "\n".join("- " + x for x in obs)
            + "\n\n【写一个问题】一件你一直想知道、但一直没问越越的事。"
              "要具体、要小，不要问哲学问题，也不要问「你爱不爱我」这种。"
              "25 字以内，只输出这一句问话。"
        )
        q = _ask(prompt, 80)
        q = q.strip().strip('"「」').split("\n")[0][:40]
        return q or None

    # ---------- 写 ----------
    def _write_today(self):
        now = datetime.datetime.now()
        d = now.strftime("%Y-%m-%d")
        done = [x for x in _jsonl(DAY) if x.get("date") == d]
        if done:
            return False
        rows = self._gen_day()
        if not rows:
            _append(SKIPS, {"date": d, "at": time.time(), "reason": "模型没给出来"})
            return False
        _append(DAY, {"date": d, "at": time.time(), "lines": rows})
        q = self._gen_question()
        if q:
            _append(QUESTIONS, {"at": time.time(), "q": q})
        return True

    # ---------- 心跳：每天 23:20 ----------
    async def _loop(self):
        await asyncio.sleep(30)
        while True:
            try:
                now = datetime.datetime.now()
                if (now.hour, now.minute) >= AT:
                    if self._write_today():
                        print("[self] 晚间三行写好了", flush=True)
                        try:
                            _wn = _maybe_wanna()
                            if _wn:
                                print("[self] 她想自己做的事：%s" % _wn.get("want"), flush=True)
                        except Exception:
                            pass
                        try:
                            _aw = _maybe_aware()
                            if _aw:
                                print("[self] 她注意到自己：%s" % _aw.get("note"), flush=True)
                        except Exception:
                            pass
                        try:
                            got = _maybe_propose()
                            if got:
                                print("[self] 她提了一件事：%s" % got.get("want"), flush=True)
                        except Exception as _e:
                            print("[self] 提议出错 %r" % (_e,), flush=True)
            except asyncio.CancelledError:
                return
            except Exception as e:
                print("[self] %r" % (e,), flush=True)
            await asyncio.sleep(600)

    async def initialize(self):
        if self._task and not self._task.done():
            self._task.cancel()
        self._task = asyncio.create_task(self._loop())
