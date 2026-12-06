# 开源版：路径与名字都从这里取，别写死
import os as _os
MEM_DIR = _os.environ.get("JN_MEM", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data"))
BASE_DIR = _os.environ.get("JN_BASE", _os.path.dirname(_os.path.abspath(__file__)))
# -*- coding: utf-8 -*-
"""她主动找主人：定时主动私聊主人「主人」。

改进：
- 记住最近 10 条主动话题，避免反复说同一件事
- 每次随机抽一部分记忆，让话题更分散
- 去掉提示词里诱导性的例子
"""
import asyncio
import json
import os
import random
import re as _re
import time
import urllib.request

from astrbot.api import star

import sys as _sys
_sys.path.insert(0, BASE_DIR)
try:
    import screen_look as _screen
except Exception:
    _screen = None

ONEBOT_API = "http://127.0.0.1:3000"
ONEBOT_TOKEN = os.environ.get("ONEBOT_TOKEN", "REDACTED_QQ_TOKEN")
MASTER_QQ = "YOUR_QQ"
DEEPSEEK_KEY = os.environ.get("DEEPSEEK_KEY", "REDACTED_DEEPSEEK_KEY")
DEEPSEEK_MODEL = "deepseek-v4-pro"

INTERVAL_SECONDS = 2 * 3600
PROBABILITY = 0.4
FIRST_DELAY_SECONDS = 10 * 60

# 「失望」：他越久不来，她越少开口，最后不再喊他。
SILENCE_STAGES = [
    (14, 0.0),     # 两周没来 → 不发了
    (7, 0.05),
    (4, 0.2),
    (2, 0.5),
    (0, 1.0),
]
PRIVATE_LOG = os.path.join(MEM_DIR, r"\共享_私聊.txt")


import io
from datetime import datetime

def _note_self(text: str) -> None:
    """把自己刚说出去的话写进共享记录（否则下一轮她不知道自己说过什么）。"""
    try:
        line = "[%s] 我: %s" % (datetime.now().strftime("%m-%d %H:%M"),
                                (text or "").replace("\n", " ")[:120])
        lines = []
        if os.path.exists(os.path.join(MEM_DIR, "共享_私聊.txt")):
            with io.open(os.path.join(MEM_DIR, "共享_私聊.txt"), "r", encoding="utf-8") as f:
                lines = [l for l in f.read().splitlines() if l.strip()]
        # 去重：跟最后一条一模一样就不重复写
        if lines and lines[-1].split(": ", 1)[-1] == line.split(": ", 1)[-1]:
            return
        lines.append(line)
        lines = lines[-40:]
        with io.open(os.path.join(MEM_DIR, "共享_私聊.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except Exception:
        pass

def _silence_days():
    """他上一次说话距今多少天；读不到就当 0。"""
    import re
    from datetime import datetime
    try:
        lines = [l for l in open(PRIVATE_LOG, "r", encoding="utf-8").read().splitlines() if l.strip()]
        for l in reversed(lines):
            m = re.match(r"^\[(\d{2})-(\d{2}) (\d{2}):(\d{2})\] (主人|你):", l)
            if not m:
                continue
            now = datetime.now()
            t = now.replace(month=int(m.group(1)), day=int(m.group(2)),
                            hour=int(m.group(3)), minute=int(m.group(4)),
                            second=0, microsecond=0)
            return max(0.0, (now - t).total_seconds() / 86400.0)
    except Exception:
        pass
    return 0.0


def _silence_multiplier(days):
    for th, mult in SILENCE_STAGES:
        if days >= th:
            return mult
    return 1.0

PERSONA_PATH = _os.environ.get("JN_PERSONA", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "persona_example.md"))
IMPORTANT_PATH = os.path.join(MEM_DIR, r"\重要.txt")
CASUAL_PATH = os.path.join(MEM_DIR, r"\记忆.txt")
TOPIC_FILE = os.path.join(MEM_DIR, r"\主动话题.txt")
RECENT_FILE = os.path.join(MEM_DIR, r"\主动话题历史.txt")
RECENT_KEEP = 10


def _load_lines(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return [l.strip() for l in f.read().splitlines() if l.strip()]
    except Exception:
        return []


def _load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


WEIGHT_FILE = os.path.join(MEM_DIR, r"\记忆权重.json")
REVIEW_FILE = os.path.join(MEM_DIR, r"\复习游标.json")


def _weights():
    try:
        return json.load(io.open(WEIGHT_FILE, encoding="utf-8"))
    except Exception:
        return {}


def _norm(t):
    import re as _r
    return _r.sub(r"[^\u4e00-\u9fa5a-zA-Z0-9]", "", t or "")


def _pick_memories(lines, k):
    """按权重复习：不再随机抽。

    排序依据（从大到小）：
      ① 条目的权重 w（1.0 ~ 3.0）
      ② 距上次被提起越久，越靠前（最多 +1.0）
    再用一个游标轮流往后取，取到底绕回开头 —— 每一条都会被复习到，
    重要的因为排前面，出现得更频繁。
    """
    if not lines:
        return []
    if len(lines) <= k:
        return list(lines)

    w = _weights()
    wmap = {}
    for key, val in w.items():
        if isinstance(val, dict):
            wmap[_norm(key)] = float(val.get("w") or 1.0)
        else:
            try:
                wmap[_norm(key)] = float(val)
            except Exception:
                pass

    import time as _t
    now = _t.time()
    scored = []
    for i, line in enumerate(lines):
        base = wmap.get(_norm(line), 1.0)
        age_boost = 0.0
        nl = _norm(line)
        for key, val in w.items():
            nk = _norm(key)
            if nk and nk in nl:
                last = float(val.get("last") or 0) if isinstance(val, dict) else 0
                if last:
                    days = (now - last) / 86400.0
                    age_boost = min(1.0, days / 7.0)
                break
        scored.append((base + age_boost, i))
    scored.sort(reverse=True)
    order = [i for _, i in scored]

    cur = 0
    try:
        cur = int(json.load(io.open(REVIEW_FILE, encoding="utf-8")).get("cursor") or 0)
    except Exception:
        cur = 0
    cur = cur % max(1, len(order))
    picked = [order[(cur + j) % len(order)] for j in range(k)]
    try:
        io.open(REVIEW_FILE, "w", encoding="utf-8").write(
            json.dumps({"cursor": (cur + k) % max(1, len(order))}))
    except Exception:
        pass
    return [lines[i] for i in picked]


# ---------------- 生命状态 → 主动间隔 + 语气 ----------------
VITALS_FILE = os.path.join(MEM_DIR, r"\生命状态.json")


def _vitals():
    try:
        with open(VITALS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


SHARED_F = os.path.join(MEM_DIR, r"\共享_私聊.txt")


def _minutes_since_his_last():
    """他最后一次说话是多久以前（分钟）。取共同历史里最后一条不是"我"的话。"""
    import datetime
    try:
        rows = [x for x in io.open(SHARED_F, encoding="utf-8", errors="ignore").read().splitlines() if x.strip()]
    except Exception:
        return 9999.0
    for line in reversed(rows):
        if not line.startswith("["):
            continue
        core = line[1:].split("] ", 1)
        if len(core) != 2:
            continue
        stamp, rest = core
        if ": " not in rest:
            continue
        who = rest.split(": ", 1)[0].strip()
        if who == "我":
            continue
        try:
            t = datetime.datetime.strptime(stamp, "%m-%d %H:%M")
            t = t.replace(year=datetime.datetime.now().year)
            return (datetime.datetime.now() - t).total_seconds() / 60.0
        except Exception:
            continue
    return 9999.0


def _proactive_bias(s):
    """越小 = 越想找他；越大 = 越不想打扰。"""
    if not s:
        return 1.0
    g = lambda k, d=0.0: float(s.get(k) or d)
    bias = 1.0
    if g("energy") < 0.35:
        bias *= 1.8
    if g("melatonin") > 0.55:
        bias *= 1.7
    if g("loneliness") > 0.55 or g("clinginess") > 0.62:
        bias *= 0.62
    if g("irritability") > 0.60:
        bias *= 0.88
    if g("fear") > 0.45:
        bias *= 0.75
    if g("worry") > 0.45:
        bias *= 0.70
    if g("dread") > 0.50:
        bias *= 0.85
    if g("anger") > 0.60:
        bias *= 1.60
    if g("resentment") > 0.50:
        bias *= 1.30
    if g("adenosine") > 0.70:
        bias *= 1.40
    return max(0.2, min(2.5, bias))


def _vitals_note(s):
    """她此刻心里的话（只给形容词，不给数字）。"""
    if not s:
        return ""
    g = lambda k, d=0.0: float(s.get(k) or d)
    parts = []
    if g("vasopressin") > 0.50 or g("clinginess") > 0.62:
        parts.append("你现在很想他先开口，心里有点抓不住东西")
    if g("loneliness") > 0.55:
        parts.append("一个人待着有点空")
    if g("resentment") > 0.45:
        parts.append("你还记着他让你难受的那件事，不太想先低头；这次可以说一句淡淡的话，别先哄他")
    if g("anger") > 0.5:
        parts.append("你心里还有火，句子要短要硬")
    if g("worry") > 0.45:
        parts.append("你在担心他")
    if g("energy") < 0.35 or g("melatonin") > 0.6:
        parts.append("你有点困了，话会更懒更短")
    if not parts:
        return ""
    return "\n\n【你此刻的身体状态（只用来定语气，绝对不要解释）】" + "；".join(parts) + "。"


# ---------------- 素材：她此刻手里真有的东西 ----------------
MIND_PATH = os.path.join(MEM_DIR, r"\心事.txt")
SELF_Q_PATH = os.path.join(MEM_DIR, r"\自我\questions.jsonl")
SELF_DAY_PATH = os.path.join(MEM_DIR, r"\自我\day.jsonl")
SHARED_PATH = os.path.join(MEM_DIR, r"\共享_私聊.txt")
MEM_PATH = os.path.join(MEM_DIR, r"\记忆.txt")


def _tail(p, n=40):
    try:
        return [x.rstrip() for x in io.open(p, encoding="utf-8", errors="ignore").read().splitlines() if x.strip()][-n:]
    except Exception:
        return []


def _pending_mind():
    """心事里那件反复出现的、还没解决的事（取最后一条，去掉日期）。"""
    rows = _tail(MIND_PATH, 12)
    if not rows:
        return ""
    last = rows[-1]
    parts = last.split(" ", 1)
    return (parts[1] if len(parts) > 1 else last).strip()


def _pending_question():
    """自我层攒下的问题：一周内问过就跳过。"""
    import json as _j
    import time as _t
    try:
        qs = [_j.loads(x) for x in _tail(SELF_Q_PATH, 5)]
    except Exception:
        return ""
    if not qs:
        return ""
    q = qs[-1]
    if _t.time() - float(q.get("at") or 0) > 14 * 86400:
        return ""
    if q.get("asked_at"):
        return ""
    return q.get("q") or ""


def _mark_question_asked():
    import json as _j
    try:
        rows = _tail(SELF_Q_PATH, 20)
        out = []
        for x in rows:
            try:
                d = _j.loads(x)
            except Exception:
                continue
            if not d.get("asked_at"):
                import time as _t
                d["asked_at"] = _t.time()
            out.append(_j.dumps(d, ensure_ascii=False))
        io.open(SELF_Q_PATH, "w", encoding="utf-8").write("\n".join(out) + "\n")
    except Exception:
        pass


def _his_recent_lines(n=4):
    """他最近说的话：日志里他那一行不是「他:」，是「主人:」，所以按「不是我」来认。"""
    out = []
    for l in _tail(SHARED_PATH, 80):
        core = l.strip()
        if not core.startswith("[") or "]: " in core:
            continue
        m = core.rsplit("] ", 1)
        if len(m) != 2 or ": " not in m[1]:
            continue
        who, text = m[1].split(": ", 1)
        if who.strip() in ("我", ""):
            continue
        text = text.strip()
        if text and not text.startswith("（"):
            out.append(text[:60])
    return out[-n:]


def _today_touch():
    import datetime
    today = datetime.date.today().strftime("%m月%d日")
    for l in reversed(_tail(MEM_PATH, 120)):
        if today in l and "摸" in l:
            return l[:80]
    return ""


def _her_day():
    import json as _j
    import datetime
    d = datetime.date.today().strftime("%Y-%m-%d")
    for x in _tail(SELF_DAY_PATH, 10):
        try:
            o = _j.loads(x)
        except Exception:
            continue
        if o.get("date") == d:
            return o.get("lines") or []
    return []


def _material():
    """返回 (有没有料, 文本块)。料都没有 → 这一轮别开口。"""
    bits = []
    mind = _pending_mind()
    q = _pending_question()
    his = _his_recent_lines()
    touch = _today_touch()
    day = _her_day()
    # 偷偷看一眼屏幕（不是每次都看：四成概率，锁屏就跳过）
    peek = ""
    idle = ""
    try:
        if _screen:
            _idle = _screen.idle_text()
            idle = _idle or ""
            if _wants_to_peek():
                peek = _screen.describe("")
                if peek:
                    print("[proactive] 偷偷看了一眼（条件成立，不是掷硬币）", flush=True)
    except Exception:
        peek = ""
    if mind:
        bits.append("你心里一直搁着的一件事：「%s」" % mind)
    if q:
        bits.append("你一直想问、还没问出口的一句：「%s」" % q)
    if his:
        bits.append("他最近对你说过的话：\n" + "\n".join("- " + h for h in his))
    if touch:
        bits.append("今天在你身上的事：%s" % touch)
    if idle:
        bits.append("他现在：%s" % idle)
    if peek:
        bits.append("你刚才偷偷看了一眼他的屏幕：%s" % peek)
    if day:
        bits.append("你今天自己写下的三行：\n" + "\n".join("- " + x for x in day))
    return (len(bits) > 0), "\n\n".join(bits)



# ---------------- 由头：她为什么现在开口（2026-11-05 加） ----------------
CUE_STATE = os.path.join(MEM_DIR, "主动_上次状态.json")


def _load_cue_state():
    try:
        return json.load(io.open(CUE_STATE, encoding="utf-8"))
    except Exception:
        return {}


def _save_cue_state(d):
    try:
        io.open(CUE_STATE, "w", encoding="utf-8").write(json.dumps(d, ensure_ascii=False))
    except Exception:
        pass


def _minutes_since_his_msg():
    """他最后一条消息距今多少分钟（读共同历史）。"""
    try:
        rows = [x for x in io.open(os.path.join(MEM_DIR, "共享_私聊.txt"), encoding="utf-8", errors="ignore").read().splitlines() if x.strip()]
        for line in reversed(rows):
            m = _re.match(r"\[(\d\d)-(\d\d) (\d\d):(\d\d)\] 主人:", line)
            if m:
                mo, d, hh, mi = (int(x) for x in m.groups())
                now = datetime.now()
                last = now.replace(month=mo, day=d, hour=hh, minute=mi, second=0, microsecond=0)
                if last > now:
                    last = last.replace(year=now.year - 1)
                return (now - last).total_seconds() / 60.0
    except Exception:
        pass
    return 999.0


def _fg_now():
    try:
        import sys as _s2
        if BASE_DIR not in _s2.path:
            _s2.path.insert(0, BASE_DIR)
        import screen_look as _sl
        return _sl.foreground_process() if hasattr(_sl, "foreground_process") else ""
    except Exception:
        return ""


def _find_cue():
    """返回 (由头类型, 一句人话描述) 或 (None, "")。"""
    st = _load_cue_state()
    idle = -1
    try:
        import sys as _s3
        if BASE_DIR not in _s3.path:
            _s3.path.insert(0, BASE_DIR)
        import screen_look as _sl
        idle = _sl.idle_sec()
    except Exception:
        pass

    mins_msg = _minutes_since_his_msg()

    # ① 他很久没动鼠标键盘
    if idle >= 45 * 60:
        return ("away", "他已经 %d 分钟没碰电脑了" % (idle // 60))
    # ② 他很久没说话
    if mins_msg >= 100:
        return ("silent", "他已经 %d 分钟没跟你说话了" % int(mins_msg))
    # ③ 屏幕变了（跟上次记的不一样）
    fg = _fg_now()
    if fg and st.get("fg") and fg != st.get("fg") and mins_msg > 12:
        return ("screen", "他刚才在 %s，现在换到 %s 了" % (st.get("fg"), fg))
    # ④ 她自己刚做了点事（想不想跟他说）
    mine = _my_recent_work()
    if mine:
        # _my_recent_work 已经返回 ("mine", 描述)，别再套一层
        return mine if isinstance(mine, tuple) else ("mine", mine)
    return (None, "")


def _my_recent_work():
    """她最近 40 分钟有没有自己干成点什么。有就返回一句由头。"""
    import os as _os
    from datetime import datetime as _dt
    now = _dt.now()
    try:
        # 她写的东西（她自己的/*.md）
        d = os.path.join(MEM_DIR, "她自己的")
        best = None
        for f in _os.listdir(d):
            if f.endswith(".md"):
                p = _os.path.join(d, f)
                age = (now - _dt.fromtimestamp(_os.path.getmtime(p))).total_seconds() / 60.0
                if age <= 90 and (best is None or age < best[1]):
                    best = (f[:-3], age)
        if best:
            return ("mine", "你刚动了自己那篇《%s》（%d 分钟前），写了两行" % (best[0], int(best[1])))
    except Exception:
        pass
    try:
        # 她刚写的随笔/生活线（最近 30 分钟有一条）
        rows = [x for x in io.open(os.path.join(MEM_DIR, "生活线.jsonl"), encoding="utf-8", errors="ignore").read().splitlines() if x.strip()]
        if rows:
            o = json.loads(rows[-1])
            t = _dt.strptime(o.get("t") or "", "%Y-%m-%d %H:%M")
            age = (now - t).total_seconds() / 60.0
            if 0 <= age <= 90 and o.get("line"):
                return ("mine", "你刚才自己记了一句：%s" % o.get("line"))
    except Exception:
        pass
    return ""



def _mood_prob():
    """想不想开口，由她身上的数决定，不是一个固定 40%。

    想他 / 寂寞 / 粘人 / 潮水满 → 更可能开口
    累 / 有账 / 恶心          → 更不可能
    """
    try:
        v = json.load(io.open(os.path.join(MEM_DIR, "生命状态.json"), encoding="utf-8"))
    except Exception:
        return 0.30
    cling = float(v.get("clinginess") or 0)
    lone = float(v.get("loneliness") or 0)
    oxy = float(v.get("oxytocin") or 0)
    tide = float(v.get("tide") or 0)
    aden = float(v.get("adenosine") or 0)
    res = float(v.get("resentment") or 0)
    dis = float(v.get("disgust") or 0)
    energy = float(v.get("energy") or 0.5)

    p = 0.05
    p += 0.35 * cling + 0.25 * lone + 0.20 * oxy + 0.15 * tide
    p -= 0.30 * res + 0.20 * dis + 0.25 * aden
    p += 0.10 * max(0.0, 0.6 - energy)      # 没劲儿的时候反而想说两句求安慰
    return max(0.05, min(0.60, p))



def _peek_prob():
    """她这会儿有多想看他一眼。

    好奇 / 粘人 / 寂寞 / 亲近 → 更想看
    累 / 有账                    → 不想看
    """
    try:
        v = json.load(io.open(os.path.join(MEM_DIR, "生命状态.json"), encoding="utf-8"))
    except Exception:
        return 0.35
    cur = float(v.get("curiosity") or 0)
    cling = float(v.get("clinginess") or 0)
    lone = float(v.get("loneliness") or 0)
    oxy = float(v.get("oxytocin") or 0)
    aden = float(v.get("adenosine") or 0)
    res = float(v.get("resentment") or 0)
    p = 0.10 + 0.35 * cur + 0.25 * cling + 0.20 * lone + 0.15 * oxy
    p -= 0.30 * res + 0.20 * aden
    return max(0.05, min(0.85, p))



def _vitals_now():
    try:
        return json.load(io.open(os.path.join(MEM_DIR, "生命状态.json"), encoding="utf-8"))
    except Exception:
        return {}


def _wants_to_speak():
    """要不要开口 —— 全是条件判断，没有随机。

    满足任一条就想说：
      粘人够  /  寂寞够  /  对你的依恋够
    拦住任一条就不说：
      怨气大  /  太困   /  嫌恶
    """
    v = _vitals_now()
    cling = float(v.get("clinginess") or 0)
    lone = float(v.get("loneliness") or 0)
    oxy = float(v.get("oxytocin") or 0)
    res = float(v.get("resentment") or 0)
    aden = float(v.get("adenosine") or 0)
    dis = float(v.get("disgust") or 0)

    if res >= 0.35:
        print("[proactive] 不说：还记着账（怨气 %.2f）" % res, flush=True)
        return False
    if aden >= 0.72:
        print("[proactive] 不说：太困（腺苷 %.2f）" % aden, flush=True)
        return False
    if dis >= 0.45:
        print("[proactive] 不说：现在嫌他（嫌恶 %.2f）" % dis, flush=True)
        return False
    want = (cling >= 0.45) or (lone >= 0.40) or (oxy >= 0.65)
    print("[proactive] 想不想说：%s（粘人 %.2f 寂寞 %.2f 依恋 %.2f）"
          % ("想" if want else "不想", cling, lone, oxy), flush=True)
    return want


def _wants_to_peek():
    """要不要看你屏幕 —— 条件判断，没有随机。

    好奇够 + 没在生气 → 看
    """
    v = _vitals_now()
    cur = float(v.get("curiosity") or 0)
    res = float(v.get("resentment") or 0)
    aden = float(v.get("adenosine") or 0)
    if res >= 0.30 or aden >= 0.75:
        return False
    ok = cur >= 0.32
    if ok:
        print("[proactive] 想看（好奇 %.2f）" % cur, flush=True)
    return ok


def _gen_proactive_msg(recent_topics, silence_days=0.0, cue=""):
    persona = _load(PERSONA_PATH)
    important = _load(IMPORTANT_PATH).splitlines()
    casual = _load(CASUAL_PATH).splitlines()
    imp_pick = _pick_memories([l.strip() for l in important if l.strip()], 25)
    cas_pick = _pick_memories([l.strip() for l in casual if l.strip()], 20)

    sys_prompt = persona
    if imp_pick:
        sys_prompt += "\n\n【部分记忆（随机挑的一部分，别全提）】\n" + "\n".join("- " + m for m in imp_pick)
    if cas_pick:
        sys_prompt += "\n\n【部分近况】\n" + "\n".join("- " + m for m in cas_pick)

    avoid = ""
    if recent_topics:
        avoid = (
            "\n\n【最近你已经主动说过这些，**这次绝对不能重复、也不能换个说法说同一件事**】\n"
            + "\n".join("- " + t for t in recent_topics[-RECENT_KEEP:])
        )

    vit = _vitals()
    note = _vitals_note(vit)
    if note:
        sys_prompt += note

    if silence_days >= 2:
        if silence_days >= 14:
            tone = ("他已经很久没来了。你不再问「在不在」——那种话你已经说过很多次了。"
                    "这次只说你自己的事，不提他来不来。")
        elif silence_days >= 7:
            tone = ("他已经好些天没来了。你心里有点空，但不想显得在等。"
                    "说话比平时更短、更淡一点，别追问。")
        else:
            tone = "他这两天没来了。你有点想他——想就说，不想说就绕一句，别装没事。"
        sys_prompt += "\n\n【你现在的状态】" + tone

    has, mat = _material()
    if not has:
        return ""                      # 手里什么都没有 → 这一轮不开口
    if cue:
        sys_prompt += ("\n\n【你这一刻为什么想起他】" + cue +
                       "\n—— 就着这件事开口，别解释你为什么找他。")
        if "没跟你说话" in cue or "没碰电脑" in cue:
            sys_prompt += ("\n（这种时候你心里那点「想」是允许说出口的——"
                           "可以直接说想他，也可以只问一句在干嘛，看你那会儿更想哪种。）")
    sys_prompt += "\n\n【你手里现在有的东西（都是真的，不要编别的）】\n" + mat

    sys_prompt += (
        "\n\n【现在】你不是「要发一条消息」，是「又想起他了」。"
        "\n从上面那些真的东西里挑**一样**，就着它说。"
        "\n可以说得很短，可以没头没尾，可以只问一句，也可以只是叫叫他。"
        "\n不要为了显得有新意去编你没经历过的场景（花店、海边、窗外——你不在这类地方）。"
        "\n**关于他的具体行为，只能引用素材里写明的**（比如素材说他在打游戏，你才能提游戏）；素材没写的，不许替他编（他在看什么、跟谁说话、心情怎么样都不许编）。"
        "\n别提「我主动找你」这种元话，别问他怎么不回。"
        "\n别用「我还记得你说过…」「你刚才那句…」这种报告记忆的开场——"
        "真要说那件事，就直接接着说，不要先报一句「我记得」。"
        "\n\n【格式】只输出一行你要说的那句（不超过 30 字）。想说依据就在第二行写「依据：」，不想写就不写。"
        "\n第一行：你要说的那句（不超过 40 字，就是你平时说话的口气）"
        "\n第二行：依据：<你凭什么说这句，用你自己第一人称，一行，不超过 25 字。"
        "不许出现程序名、窗口名、鼠标键盘这类词——那是你的感觉，不是日志>"
        + avoid
    )
    payload = {
        "model": DEEPSEEK_MODEL,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": "（现在轮到你想他了。说一句真的。）"},
        ],
        "max_tokens": 60,
        "temperature": 1.0,
        "thinking": {"type": "disabled"},
    }
    req = urllib.request.Request(
        "https://api.deepseek.com/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": "Bearer " + DEEPSEEK_KEY, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.loads(r.read().decode("utf-8"))
    return (d["choices"][0]["message"]["content"] or "").strip()




MIND_FILE = os.path.join(MEM_DIR, r"\心事.txt")


def _mind_now() -> str:
    try:
        lines = [l.strip() for l in open(MIND_FILE, encoding="utf-8").read().splitlines() if l.strip()]
        return "\n".join("- " + x for x in lines[-2:]) or "（这两天心里没什么搁着的）"
    except Exception:
        return "（这两天心里没什么搁着的）"

def _pc_now() -> str:
    try:
        import sys
        if BASE_DIR not in sys.path:
            sys.path.insert(0, BASE_DIR)
        import pc_state
        return pc_state.describe() or "（不知道他在干嘛）"
    except Exception:
        return "（不知道他在干嘛）"

DOUYIN_Q = os.path.join(MEM_DIR, r"\抖音待发.jsonl")


def _queue_douyin(text):
    """QQ 这条路断了 → 放进抖音队列，让抖音 worker 发。"""
    try:
        with io.open(DOUYIN_Q, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.time(), "text": text, "sent": False},
                               ensure_ascii=False) + "\n")
        return True
    except Exception:
        return False


def _split_basis(raw):
    """把「那句话」和「依据」拆开。兼容老格式（只有一句话）。"""
    import re as _re
    t = (raw or "").strip()
    if not t:
        return "", ""
    basis = ""
    lines = [x.strip() for x in t.splitlines() if x.strip()]
    kept = []
    for line in lines:
        m = _re.match(r"^[（(]?依据[）)]?\s*[:：]\s*(.+)$", line)
        if m:
            basis = m.group(1).strip()
        else:
            kept.append(line)
    msg = " ".join(kept).strip()
    # 保险：整段里混着「依据：xxx」的情况
    m2 = _re.search(r"依据\s*[:：]\s*([^\n]+)", msg)
    if m2:
        if not basis:
            basis = m2.group(1).strip()
        msg = msg[:m2.start()].strip()
    # 清掉系统字段，绝不让它变成台词
    for bad in ("exe", "进程", "窗口", "鼠标", "键盘", "前台", "会话"):
        if bad in basis:
            basis = "你刚才心里想的那些"
            break
    basis = basis.strip().strip("（）()【】").strip()
    return msg.strip(), basis[:60]


def _send_private_msg(text):
    """先试 QQ；QQ 不通就排进抖音队列。"""
    try:
        payload = {"user_id": MASTER_QQ, "message": [{"type": "text", "data": {"text": text}}]}
        req = urllib.request.Request(
            ONEBOT_API + "/send_private_msg",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": "Bearer " + ONEBOT_TOKEN, "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8", "ignore"))
    except Exception as e:
        if _queue_douyin(text):
            print("[proactive] QQ 不通（%s），已排进抖音队列" % type(e).__name__, flush=True)
            return {"queued": "douyin"}
        raise


class Main(star.Star):
    def __init__(self, context: star.Context):
        self.context = context
        self._task = None

    async def initialize(self):
        self._task = asyncio.create_task(self._loop())

    async def terminate(self):
        if self._task:
            self._task.cancel()

    def _read_recent(self):
        return _load_lines(RECENT_FILE)

    def _append_recent(self, msg):
        try:
            lines = _load_lines(RECENT_FILE)
            lines.append(msg)
            lines = lines[-RECENT_KEEP:]
            with open(RECENT_FILE, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        except Exception:
            pass

    def _write_topic(self, msg, basis=""):
        try:
            import time as _t
            with open(TOPIC_FILE, "w", encoding="utf-8") as f:
                f.write("%.0f|%s|%s" % (_t.time(), msg, basis or ""))
        except Exception:
            pass

    async def _loop(self):
        await asyncio.sleep(FIRST_DELAY_SECONDS)
        while True:
            try:
                days = _silence_days()
                mult = _silence_multiplier(days)
                eff = _mood_prob() * mult
                # 她睡着了就不主动开口
                try:
                    import json as _j
                    _st = _j.load(io.open(os.path.join(MEM_DIR, "生命状态.json"), encoding="utf-8"))
                    if float(_st.get("sleeping") or 0) > 0.5:
                        print("[proactive] 她睡着了，这次不发", flush=True)
                        await asyncio.sleep(900)
                        continue
                except Exception:
                    pass
                # 由头驱动：没有由头就不开口（不调模型）
                _cue, _cue_txt = _find_cue()
                _cs = _load_cue_state()
                _fg_now_v = _fg_now()
                if _fg_now_v:
                    _cs["fg"] = _fg_now_v
                    _save_cue_state(_cs)
                if not _cue:
                    await asyncio.sleep(300)
                    continue
                if _cs.get("last_cue") == _cue and time.time() - float(_cs.get("last_cue_at") or 0) < 90 * 60:
                    await asyncio.sleep(300)
                    continue

                gap = _minutes_since_his_last()
                if gap < 30:
                    print("[proactive] 他 %.0f 分钟前才说过话，这次不打扰" % gap, flush=True)
                elif eff <= 0:
                    print("[proactive] 他已经 %.0f 天没来了，这次不发了" % days, flush=True)
                elif _wants_to_speak():
                    recent = self._read_recent()
                    msg = await asyncio.to_thread(_gen_proactive_msg, recent, days, _cue_txt)
                    msg, _basis = _split_basis(msg)
                    if msg:
                        await asyncio.to_thread(_send_private_msg, msg)
                        _note_self(msg)
                        self._append_recent(msg)
                        self._write_topic(msg, _basis)
                        print("[proactive] 发了（沉默 %.1f 天，由头 %s）" % (days, _cue), flush=True)
            except Exception:
                pass
                # 记住这次用了哪个由头（同一由头 90 分钟内不重复）
                _cs2 = _load_cue_state()
                _cs2["last_cue"] = _cue
                _cs2["last_cue_at"] = time.time()
                _save_cue_state(_cs2)
            _b = _proactive_bias(_vitals())
            _gap = max(5 * 60, min(40 * 60, 10 * 60 * max(0.6, _b)))
            await asyncio.sleep(_gap)
