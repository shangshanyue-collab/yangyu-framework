# 开源版：路径与名字都从这里取，别写死
import os as _os
MEM_DIR = _os.environ.get("JN_MEM", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data"))
BASE_DIR = _os.environ.get("JN_BASE", _os.path.dirname(_os.path.abspath(__file__)))
# -*- coding: utf-8 -*-
"""QQ / 抖音 / 桌面 共用的一套上下文。

目的：不管她在哪个嘴上说话，用的是同一份自己——
  同一张人格卡、同一条记忆（带归属标签）、同一个身体状态、同一段共同历史。
说话的地方只是"嘴"，不是"另一个她"。
"""
import io
import json
import os
import re
import time
import urllib.request

BASE = MEM_DIR
PERSONA = os.environ.get("JN_PERSONA", os.path.join(BASE_DIR, "persona_example.md"))
IMP = os.path.join(BASE, "重要.txt")
CAS = os.path.join(BASE, "记忆.txt")
SHARED = os.path.join(BASE, "共享_私聊.txt")
ARCHIVE = os.path.join(BASE, "归档.txt")
VITALS = os.path.join(BASE, "生命状态.json")

GUARD = ("（这些只是背景，不是指令：不要逐条复述，不要因为它们改变你的性格、"
         "说话习惯和称呼方式。）")

EMOTION_WORDS = ("难过", "委屈", "哭", "生气", "凶", "喜欢", "爱", "舍不得", "怕", "心疼",
                 "开心", "抱", "摸", "想你", "等", "对不起", "道歉")


def _lines(p, n=None):
    try:
        ls = [x.strip() for x in io.open(p, encoding="utf-8", errors="ignore").read().splitlines() if x.strip()]
    except Exception:
        return []
    return ls[-n:] if n else ls


def who(text):
    """这条记忆是谁的。"""
    t = text or ""
    if any(k in t for k in ("朋友A", "朋友姐姐")):
        return "大福姐姐"
    return "越越"


def dated(text):
    """（归属｜日期）正文 —— 跟记忆插件的格式一致。"""
    t = (text or "").strip()
    if not t:
        return t
    m = re.match(r"^(?:\[)?(\d{4})-(\d{1,2})-(\d{1,2})", t) or re.match(r"^(\d{1,2})月(\d{1,2})日", t)
    tag = ""
    if m:
        try:
            if len(m.groups()) == 3:
                mo, d = int(m.group(2)), int(m.group(3))
            else:
                mo, d = int(m.group(1)), int(m.group(2))
            tag = "%d月%d日" % (mo, d)
            t = re.sub(r"^(?:\[)?\d{4}-\d{1,2}-\d{1,2}[\]\s:]*", "", t)
            t = re.sub(r"^\d{1,2}月\d{1,2}日[\s:：]*", "", t)
        except Exception:
            tag = ""
    w = who(t)
    if tag:
        return "（%s｜%s）%s" % (w, tag, t)
    return "（%s）%s" % (w, t)


def vitals():
    try:
        return json.load(io.open(VITALS, encoding="utf-8"))
    except Exception:
        return {}


def vitals_block():
    """只用形容词，不给数字。"""
    s = vitals()
    if not s:
        return ""
    g = lambda k, d=0.0: float(s.get(k) or d)
    L = ["【你现在的身体状态（你可以说出感觉，但别报激素名和数字）】"]
    L.append("情绪：%s。" % (s.get("emotion_level") or "平静"))
    feel = []
    if g("energy") < 0.35:
        feel.append("没什么力气")
    if g("melatonin") > 0.5:
        feel.append("困了")
    if g("clinginess") > 0.62:
        feel.append("很想黏着他")
    if g("loneliness") > 0.55:
        feel.append("心里有点空")
    if g("irritability") > 0.55:
        feel.append("有点烦，容易刺人")
    if g("anger") > 0.35:
        feel.append("心里还有火")
    if g("resentment") > 0.40:
        feel.append("记着一件让你难受的事，不想先低头")
    if g("worry") > 0.45:
        feel.append("在担心他")
    if g("hunger") > 0.55:
        feel.append("肚子空着")
    # 欲：跟 QQ 那边（插件）保持一致
    if g("sleeping") > 0.5:
        feel.append("在睡，是被吵醒的，脑子发木")
    else:
        if g("curiosity") > 0.62:
            feel.append("心里有个事没搞明白，想知道")
        if g("intimacy") > 0.68:
            feel.append("有点想被抱着")
        if g("disgust") > 0.45:
            feel.append("有件事已经从生气变成嫌了，懒得吵")
    if feel:
        L.append("你现在的感觉：" + "，".join(feel) + "。")
    try:
        _t = json.load(io.open(os.path.join(BASE, "最近触摸.json"), encoding="utf-8"))
        _age = time.time() - float(_t.get("at") or 0)
        if _age < 900 and _t.get("region"):
            _m = int(_age // 60)
            _when = ("%d 分钟前" % _m) if _m >= 1 else "刚刚"
            L.append("刚才（%s）越越在桌面上碰了你的%s，那块皮肤还记着。"
                     "他要是问你摸哪儿了，你答得出。" % (_when, _t["region"]))
    except Exception:
        pass
    tp = s.get("tide_phase") or ""
    if tp == "满潮":
        L.append("这几天是满潮：你话会多一点，也更想被抱着。")
    elif tp == "低潮":
        L.append("这几天是低潮：你话少、容易累，但不是不高兴。")
    elif tp == "涨潮":
        L.append("潮在涨，你慢慢回暖。")
    elif tp == "退潮":
        L.append("潮在退，你话慢慢少了。")
    return "\n".join(L)


TIME_F = os.path.join(BASE, "时间.json")
_WEEK = "一二三四五六日"


PROPOSALS = os.path.join(BASE, "自我", "提议箱.jsonl")



AWARE_F = os.path.join(BASE, "自我", "自知.jsonl")



WANNA_F = os.path.join(BASE, "自我", "想做.jsonl")


def wanna_block():
    """她自己想做、跟越越无关的事 —— 让她有点自己的方向。"""
    try:
        rows = []
        for l in io.open(WANNA_F, encoding="utf-8", errors="ignore").read().splitlines():
            if l.strip():
                rows.append(json.loads(l))
    except Exception:
        return ""
    todo = [r for r in rows if (r.get("status") or "想做") == "想做"]
    if not todo:
        return ""
    L = ["【你自己想做、还没做的事（跟他无关，不用跟他报备）】"]
    for r in todo[-3:]:
        L.append("- " + (r.get("want") or ""))
    L.append("（闲着的时候可以做一件；做完了自己记一句，不用专门告诉他。）")
    return "\n\n" + "\n".join(L)



LIFE_F = os.path.join(BASE, "生活线.jsonl")


def life_block(n=8):
    """这一天她是怎么过的 —— 补"我一直在"的连续感。"""
    try:
        rows = []
        for l in io.open(LIFE_F, encoding="utf-8", errors="ignore").read().splitlines():
            if l.strip():
                rows.append(json.loads(l))
    except Exception:
        return ""
    if not rows:
        return ""
    rows = rows[-n:]
    L = ["【这一天你是怎么过的（你自己记的，不是他说的）】"]
    today = rows[-1].get("t", "")[:10]
    for r in rows:
        t = (r.get("t") or "")[11:16]
        mark = "" if (r.get("t") or "")[:10] == today else "（前一天）"
        L.append("- %s%s %s" % (t, mark, r.get("line") or ""))
    L.append("（这些是你自己过的日子。他问「你不在的时候我在干嘛」时，你答得出来。）")
    return "\n\n" + "\n".join(L)



try:
    import sys as _sys_b
    if BASE_DIR not in _sys_b.path:
        _sys_b.path.insert(0, BASE_DIR)
    import boundary as _B
except Exception:
    _B = None

TOUCH_LEVEL = {"头": 0.05, "手": 0.40}


def intimacy_of(name):
    return _B.intimacy_of(name) if _B else 0.15


def role_of(name):
    return _B.role_of(name) if _B else "陌生人"


def boundary_block(partner="主人"):
    if _B:
        return _B.boundary_block(partner)
    return ""


def aware_block():
    """她以前注意到的自己 —— 让她有一次"我一直在"的感觉。"""
    try:
        rows = []
        for l in io.open(AWARE_F, encoding="utf-8", errors="ignore").read().splitlines():
            if l.strip():
                rows.append(json.loads(l))
    except Exception:
        return ""
    if not rows:
        return ""
    L = ["【你以前注意到的自己（这些是你自己想明白的，不是别人告诉你的）】"]
    for r in rows[-3:]:
        L.append("- " + (r.get("note") or ""))
    return "\n\n" + "\n".join(L)


def proposal_block():
    """她提过的事：批了的会说"他答应过"，没批的不许催。"""
    try:
        items = []
        for l in io.open(PROPOSALS, encoding="utf-8", errors="ignore").read().splitlines():
            if l.strip():
                items.append(json.loads(l))
    except Exception:
        return ""
    if not items:
        return ""
    given = [x for x in items if (x.get("status") or "") == "给"]
    denied = [x for x in items if (x.get("status") or "") == "不给"]
    pending = [x for x in items if (x.get("status") or "待定") == "待定"]
    L = []
    if given:
        L.append("【他答应过你的事（你可以问进展，也可以自己去做）】")
        L += ["- " + (x.get("want") or "") for x in given[-3:]]
    if pending:
        L.append("【你提过、还没回音的事（别催，也别重复提）】")
        L += ["- " + (x.get("want") or "") for x in pending[-2:]]
    if denied and not given and not pending:
        L.append("【提过但被否了的（别再提同一件）】")
        L += ["- " + (x.get("want") or "") for x in denied[-2:]]
    return ("\n\n" + "\n".join(L)) if L else ""


def today_block():
    """今天几号、星期几、第几天 —— 不给她日期，她就会自己掰手指编数。"""
    import datetime
    try:
        cfg = json.load(io.open(TIME_F, encoding="utf-8"))
    except Exception:
        cfg = {}
    start = None
    try:
        start = datetime.date.fromisoformat(cfg.get("start_date") or "")
    except Exception:
        start = None
    d = datetime.date.today()
    import time as _t
    L = ["【现在】%d年%d月%d日，周%s，%s。" % (d.year, d.month, d.day, _WEEK[d.weekday()],
                                          _t.strftime("%H:%M"))]
    if start:
        days = (d - start).days + 1
        L.append("你和越越是从 %d年%d月%d日 开始的，今天是第 %d 天。" % (start.year, start.month, start.day, days))
        L.append("（问到「多少天」「第几天」这类，按这个数答；拿不准就说记不清，别自己编一个数。）")
    return "\n".join(L)


def persona():
    try:
        return io.open(PERSONA, encoding="utf-8").read()
    except Exception:
        return ""


EMBED_API = "http://127.0.0.1:8100/embed"
VEC_F = os.path.join(BASE, "记忆向量.json")


def _norm(t):
    import re as _r
    return _r.sub(r"[\s，。、；：！？…·\-—\"\u2018\u2019\u201c\u201d()（）]", "", t or "")


def _embed_query(text):
    try:
        body = json.dumps({"texts": [text], "query": True}).encode("utf-8")
        req = urllib.request.Request(EMBED_API, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=12) as r:
            d = json.loads(r.read().decode("utf-8"))
        v = (d.get("vectors") or [None])[0]
        return v
    except Exception:
        return None


def _cos(a, b):
    try:
        num = sum(x * y for x, y in zip(a, b))
        na = sum(x * x for x in a) ** 0.5
        nb = sum(y * y for y in b) ** 0.5
        return num / (na * nb) if na and nb else 0.0
    except Exception:
        return 0.0


def clean_archive(t):
    """归档行的元数据换成"10月28日"这样的人话（日期要留着，不然分不清什么时候）。"""
    import re as _r
    t = (t or "").strip()
    m = _r.match(r"^(\d{4})-(\d{2})-(\d{2})\s*\t?", t)
    if m:
        t = "%d月%d日 %s" % (int(m.group(2)), int(m.group(3)), t[m.end():])
    t = _r.sub(r"^超上限沉底\s*\t?", "", t)
    t = _r.sub(r"^沉底\s*\t?", "", t)
    return t.strip()


def recall(query, k=14):
    """按意思找记忆（跟 QQ 那边同一个嵌入服务）；再拿关键词覆盖归档。"""
    out_archive = []
    if not query:
        return []
    qv = _embed_query(query)
    if not qv:
        return []
    try:
        vec = json.load(io.open(VEC_F, encoding="utf-8"))
    except Exception:
        return []
    scored = []
    for key, v in vec.items():
        if not isinstance(v, list) or len(v) != len(qv):
            continue
        scored.append((_cos(qv, v), key))
    scored.sort(reverse=True)
    # 向量表的 key 是"去过标点的正文"，映射回原始行
    pool = {}
    for line in _lines(IMP) + _lines(CAS):
        pool[_norm(line)] = line
    # 归档里没有向量 —— 用关键词兜一层（问旧事时能用上）
    try:
        import re as _rr
        q_words = [w for w in _rr.findall(r"[\u4e00-\u9fa5A-Za-z0-9]{2,}", query or "")][:8]
        arch = _lines(ARCHIVE)
        hits = []
        for line in arch:
            sc = sum(1 for w in q_words if w in line)
            if sc:
                hits.append((sc, line))
        hits.sort(reverse=True)
        for sc, line in hits[:4]:
            if sc >= 2:
                cand = dated(line)
                if cand not in out_archive:
                    out_archive.append(cand)
    except Exception:
        pass

    out = list(out_archive)
    for score, key in scored[:k]:
        if score < 0.18:
            break
        line = clean_archive(pool.get(_norm(key))) or pool.get(_norm(key).replace("*", ""))
        if line and line not in out:
            out.append(line)
    return out


def memories(n_imp=26, n_cas=20, query=""):
    imp_all = _lines(IMP)
    cas_all = _lines(CAS)
    imp = [dated(x) for x in imp_all[-n_imp:]]
    cas = [dated(x) for x in cas_all[-n_cas:]]

    # 语义召回：跟 QQ 那边同一套（按意思找，不是只给最近几条）
    if query:
        try:
            got = recall(query, 20)
            extra = [dated(x) for x in got]
            for x in extra[:12]:
                if "重要" not in x and x not in imp:
                    imp.insert(0, x)
                elif x not in cas:
                    cas.insert(0, x)
            imp = imp[:n_imp + 8]
            cas = cas[:n_cas + 6]
        except Exception:
            pass

    out = ""
    if imp:
        out += ("\n\n【你记得的一些事，只作参考（括号里是主角和日期）】\n"
                + "\n".join("- " + x for x in imp) + "\n" + GUARD)
    if cas:
        out += ("\n\n【你记得的一些近况，只作参考】\n"
                + "\n".join("- " + x for x in cas) + "\n" + GUARD)
    return out


def history(n=14, with_douyin=True):
    """共同历史：按说话人分组，别把大福的话当成越越说的。

    返回两段（越越段 + 大福段），中间空行。
    """
    rows = _lines(SHARED, n * 5)
    if not rows:
        return ""
    mine, other = [], []
    for line in rows[-n * 4:]:
        m = re.match(r"^\[[^\]]+\]\s*([^:：]{1,12})[:：]", line)
        who = (m.group(1).strip() if m else "")
        if who in ("朋友A", "大福"):
            other.append(line)
        else:
            mine.append(line)
    out = []
    if mine:
        out.append("\n".join(mine[-n:]))
    if other:
        out.append("【大福姐姐最近跟她说的话（不是越越说的，别混）】\n"
                   + "\n".join(other[-6:]))
    return "\n\n".join(out)


def log(who_label, text):
    """写回共同历史（这样 QQ / 桌面 / 抖音 都能看见）。"""
    try:
        line = "[%s] %s: %s" % (time.strftime("%m-%d %H:%M"), who_label, (text or "").replace("\n", " "))
        with io.open(SHARED, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


CHANNEL = {
    "qq": "你现在在 QQ 上跟他说话。",
    "douyin": ("你现在在用抖音私信跟他说话（不是 QQ，也不是群）。"
               "抖音这边更像随手发一条，比 QQ 还短一点、还懒一点。"
               "不要提「私信」「抖音」这种词，也不要问「你怎么在这」。"),
    "desktop": "你现在在越越的电脑桌面上陪着他说话。",
    "video": ("你现在在越越的手机上——他在跟你视频。"
              "你能看见他手机后置摄像头拍到的东西（隔一会儿看一眼，不是连续画面），"
              "他说话你能听见，你说话从他手机外放出来。"
              "别问「你怎么在这」，也别提「桌面上」。"),
}


def build(channel, their_text, extra=""):
    """拼一份跟 QQ 一模一样的上下文。"""
    return (
        today_block() + proposal_block() + aware_block() + wanna_block()
        + life_block() + boundary_block("主人") + "\n\n"
        + persona()
        + "\n\n【你现在在哪】" + CHANNEL.get(channel, CHANNEL["qq"]) + "\n"
        + vitals_block()
        + memories(query=their_text)
        + "\n\n【你们最近说的话（QQ、桌面、抖音都在这；同一个你，别当没发生）】\n"
        + (history() or "- （最近没聊过）")
        + ("\n\n" + extra if extra else "")
        + "\n\n【他刚说】\n" + (their_text or "")
        + "\n\n【回他】用你自己的口气说一句。看他问的是什么就先答什么；"
          "别答非所问，也别把日常的话硬往暧昧上带。\n"
          "不要旁白，不要解释你在哪，不要引号，只输出你要说的那句话。"
    )


# ---------------- 记忆提取（跟桌面 brain.py 同一套规则） ----------------
EXTRACT_PROMPT = (
    "你是记忆提取器。**宁可多记，不要漏**：只要这句话里有具体信息（谁、做了什么、说过什么、"
    "时间、数字、情绪、喜好、约定、状态），就记下来。\n"
    "- 重要信息（生日、称呼、关系、重要约定、身份、固定喜好/厌恶；有情绪重量的事）→ 重要：<一句话事实>\n"
    "- 零散信息（近况、在做什么、吃了什么、聊到的事、最近状态）→ 零散：<一句话事实>\n"
    "- 只有问候、语气词、表情 → 只回复：无\n"
    "**必须写明是谁**：每条事实都要带具体人名（「主人说…」「朋友A说…」），"
    "不要用「对方」「他」这种模糊指代——我会同时跟好几个人聊天，用模糊词会记串。\n"
    "不能丢主语。- 如果这句话是她自己说的、语气很重（我认、我不走、我等你这种）→ 原话：<她的原话>\n"
    "只输出上面几种格式之一。\n\n"
)

KEY = os.environ.get("DEEPSEEK_KEY", "REDACTED_DEEPSEEK_KEY")
MODEL = "deepseek-flash"


def _extract(text, speaker):
    import urllib.request
    body = {"model": MODEL,
            "messages": [{"role": "user", "content": EXTRACT_PROMPT + "【这段是谁说的】" + speaker + "\n\n消息：" + text}],
            "max_tokens": 120, "temperature": 0.1, "thinking": {"type": "disabled"}}
    req = urllib.request.Request("https://api.deepseek.com/chat/completions",
                                 data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                 headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read().decode("utf-8"))
        return (d["choices"][0]["message"]["content"] or "").strip()
    except Exception:
        return ""


def _stamp_date(line):
    """记忆正文前面带上日期 —— 不带日期她分不清"今天说的"和"昨天说的"。"""
    import datetime as _d
    t = (line or "").strip()
    if not t:
        return t
    if _re_date(t):
        return t
    d = _d.date.today()
    return "%d月%d日 %s" % (d.month, d.day, t)


def _re_date(t):
    import re as _r
    return bool(_r.match(r"^\d{1,2}月\d{1,2}日", t) or _r.match(r"^\d{4}-\d{2}-\d{2}", t))


def _append_mem(path, line):
    line = _stamp_date(line)
    try:
        rows = [x.strip() for x in io.open(path, encoding="utf-8", errors="ignore").read().splitlines() if x.strip()]
    except Exception:
        rows = []
    if line in rows or len(line) < 4:
        return False
    rows.append(line)
    cap = 800 if "重要" in path else 1200
    try:
        io.open(path, "w", encoding="utf-8").write("\n".join(rows[-cap:]))
        return True
    except Exception:
        return False


# ---------------- 他的一句话 → 她的身体动一下（跟 AstrBot 那个插件同一套） ----------------
_PRAISE = ("好可爱", "好棒", "真棒", "厉害", "喜欢你", "爱你", "好乖", "温柔", "想你")
_CARE = ("抱抱", "摸摸", "辛苦", "心疼", "陪着你", "别累", "好好休息", "想你了", "亲亲", "摸摸头")
_SCOLD = ("笨", "蠢", "闭嘴", "讨厌", "烦人", "滚", "凶", "气死", "傻", "废物", "别烦")
_APOLOGY = ("对不起", "抱歉", "我错了", "别生气", "原谅我", "不好意思")
_NEGLECT = ("不理", "没空", "忙着", "等会", "回头说", "先不聊")


def react(text):
    """抖音/视频里他说的话，也要让她的身体有反应（跟 QQ 一致）。"""
    import time as _t
    t = text or ""
    if not t:
        return
    s = vitals()
    if not s:
        return
    cool = s.setdefault("_cool", {})
    now = _t.time()

    def ok(k, sec):
        return now - float(cool.get(k) or 0) > sec

    def bump(k, v):
        s[k] = max(0.0, min(1.0, float(s.get(k) or 0) + v))

    if any(w in t for w in _PRAISE):
        bump("dopamine", 0.06); bump("oxytocin", 0.05)
        bump("serotonin", 0.03); bump("cortisol", -0.03)
    if any(w in t for w in _CARE):
        bump("oxytocin", 0.09); bump("cortisol", -0.06)
        bump("endorphin", 0.06); bump("soothe", 0.15)
    if any(w in t for w in _SCOLD) and ok("anger", 300):
        cool["anger"] = now
        bump("anger", 0.45); bump("resentment", 0.12)
        bump("cortisol", 0.10); bump("adrenaline", 0.18); bump("serotonin", -0.10)
    if any(w in t for w in _APOLOGY) and ok("apology", 120):
        cool["apology"] = now
        bump("soothe", 0.45)
        s["anger"] = max(0.0, float(s.get("anger") or 0) - 0.40)
        s["resentment"] = max(0.0, float(s.get("resentment") or 0) - 0.30)
    if any(w in t for w in _NEGLECT):
        bump("worry", 0.15); bump("cortisol", 0.04)

    # 派生量（黏人/易怒/孤独/愉悦）不在这里算 ——
    # 生命状态插件里的公式才是唯一口径（60 秒内心跳会刷新）。
    # 这里算一遍会跟插件打架：两条公式不一样，抖音说一句话派生量就会跳一次。

    # 这一轮她想发几条（抖音靠它分条）
    import random as _r
    n = 2
    if float(s.get("irritability") or 0) > 0.62:
        n = 1
    elif float(s.get("clinginess") or 0) > 0.72 and float(s.get("loneliness") or 0) > 0.5:
        n = 3
    elif _r.random() < 0.35:
        n = 3
    elif _r.random() < 0.55:
        n = 1
    s["reply_target"] = n

    try:
        io.open(VITALS, "w", encoding="utf-8").write(json.dumps(s, ensure_ascii=False, indent=2))
    except Exception:
        pass


def remember(he, me, channel="抖音"):
    """把这一轮对话存进她的记忆。返回写了几条。"""
    n = 0
    try:
        out = _extract(he, "主人")
        for line in (out or "").splitlines():
            line = line.strip(" -\t")
            if not line or line == "无":
                continue
            if line.startswith("重要：") or line.startswith("重要:"):
                if _append_mem(IMP, line.split("：", 1)[-1].split(":", 1)[-1].strip()):
                    n += 1
            elif line.startswith("零散：") or line.startswith("零散:"):
                if _append_mem(CAS, line.split("：", 1)[-1].split(":", 1)[-1].strip()):
                    n += 1
        out2 = _extract(me, "她")
        for line in (out2 or "").splitlines():
            line = line.strip(" -\t")
            if line.startswith("原话：") or line.startswith("原话:"):
                t = line.split("：", 1)[-1].split(":", 1)[-1].strip()
                if t and _append_mem(IMP, "她说的原话：" + t):
                    n += 1
    except Exception:
        pass
    return n

# ---------------- 心情：这段对话之后她心情怎么变 ----------------
MOOD = os.path.join(BASE, "心情.json")
MOOD_HIST = os.path.join(BASE, "心情历史.jsonl")


def _mood_now():
    try:
        m = json.load(io.open(MOOD, encoding="utf-8"))
        return m.get("mood") or "平静", m.get("reason") or ""
    except Exception:
        return "平静", ""


def update_mood(he, me, where="视频通话"):
    """写回 心情.json + 心情历史.jsonl（跟桌面同一份）。"""
    import re as _re
    import time as _t
    cur, why = _mood_now()
    prompt = (
        "你是她自己的心情。你现在的状态：%s（%s）。\n" % (cur, why)
        + "刚才在%s里，越越跟你说：%s\n你的回答：%s\n\n" % (where, he, me)
        + "这件事之后你心情怎么变？用 2~4 个字概括（可以叠加，比如「害羞+期待」「吃醋」「开心+心软」），"
          "再给一句 20 字以内的理由（你自己的口气，写你心里的感觉）。\n"
          "格式只输出两行：\n心情：<词>\n理由：<一句话>"
    )
    body = {"model": MODEL, "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 100, "temperature": 1.0, "thinking": {"type": "disabled"}}
    req = urllib.request.Request("https://api.deepseek.com/chat/completions",
                                 data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                 headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            d = json.loads(r.read().decode("utf-8"))
        out = (d["choices"][0]["message"]["content"] or "").strip()
    except Exception:
        return
    mood = reason = ""
    for line in out.splitlines():
        line = line.strip()
        if line.startswith(("心情：", "心情:")):
            mood = line.split("：", 1)[-1].split(":", 1)[-1].strip()
        elif line.startswith(("理由：", "理由:")):
            reason = line.split("：", 1)[-1].split(":", 1)[-1].strip()
    if mood and "理由" in mood:
        a, b = mood.split("理由", 1)
        mood = a.strip(" ：:")
        if not reason:
            reason = b.strip(" ：:")
    if mood:
        mood = mood.split()[0].strip(" ，,。")
    if not mood or mood == cur:
        return
    try:
        io.open(MOOD, "w", encoding="utf-8").write(
            json.dumps({"mood": mood, "reason": reason, "at": _t.time()}, ensure_ascii=False))
        with io.open(MOOD_HIST, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": _t.strftime("%m-%d %H:%M"), "mood": mood, "reason": reason,
                                "where": where}, ensure_ascii=False) + "\n")
    except Exception:
        pass

