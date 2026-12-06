# 开源版：路径与名字都从这里取，别写死
import os as _os
MEM_DIR = _os.environ.get("JN_MEM", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data"))
BASE_DIR = _os.environ.get("JN_BASE", _os.path.dirname(_os.path.abspath(__file__)))
# -*- coding: utf-8 -*-
"""她的生命状态：由生理状态驱动的情绪系统（第一版）

原则（照「生命状态-完整实施指南」）：
  1. state.json 是唯一事实源；提示词、面板、主动消息都读它，不各算一套
  2. 必须有 60 秒心跳 —— 否则她只在被说话时才活
  3. 影响只落在三处：提示词 / 回复条数 / 主动消息
  4. 一次性事件必须有幂等标记，否则会被心跳放大 60 倍
  5. 只给形容词，不给数字（给了模型就会解释激素，角色立刻崩）

字段：
  5 递质 dopamine oxytocin cortisol serotonin noradrenaline
  HPA   crh acth adrenaline acetylcholine endorphin vasopressin melatonin
  代谢   ghrelin leptin glucose insulin glucagon hunger
  体感   adenosine core_temp fever cytokines pain
  情绪   anger resentment soothe fear worry dread
  派生   energy valence clinginess irritability loneliness dominance
         happiness sadness emotion_level emotion_candidates
"""
import asyncio
import datetime
import json
import math
import os
import random
import time

from astrbot.api import star
from astrbot.api.event import AstrMessageEvent, filter

import sys as _sys
if BASE_DIR not in _sys.path:
    _sys.path.insert(0, BASE_DIR)

BASE_DIR = MEM_DIR
STATE = os.path.join(BASE_DIR, "生命状态.json")
BAK = STATE + ".bak"

DEFAULTS = {
    # 5 递质
    "dopamine": 0.50, "oxytocin": 0.45, "cortisol": 0.20,
    "serotonin": 0.65, "noradrenaline": 0.45,
    # 神经-体液轴
    "crh": 0.15, "acth": 0.15, "adrenaline": 0.05, "acetylcholine": 0.45,
    "endorphin": 0.45, "vasopressin": 0.30, "melatonin": 0.0,
    # 代谢
    "ghrelin": 0.30, "leptin": 0.55, "glucose": 0.65, "insulin": 0.12,
    "glucagon": 0.10, "hunger": 0.35,
    # 欲（2026-11-04 补：求知/睡/亲密/嫌）
    "curiosity": 0.35, "intimacy": 0.40, "disgust": 0.05,
    "sleeping": 0.0, "woken_at": 0.0, "sleep_rounds": 0.0,
    # 体感
    "adenosine": 0.20, "core_temp": 36.6, "fever": 0.0, "cytokines": 0.0, "pain": 0.0,
    # 情绪
    "anger": 0.0, "resentment": 0.0, "soothe": 0.0, "fear": 0.0, "worry": 0.0, "dread": 0.0,
    # 派生
    "energy": 0.6, "valence": 0.1, "clinginess": 0.4, "irritability": 0.15,
    "loneliness": 0.3, "dominance": 0.5, "happiness": 0.3, "sadness": 0.1,
    "emotion_level": "", "emotion_candidates": [],
    # 时间戳 / 幂等
    "last_meal": 0.0, "last_msg": 0.0, "last_update": 0.0,
    "anger_at": 0.0, "apology_at": 0.0, "sulk_mem_at": 0.0,
}

# 一次性事件幂等（冷却秒）
COOLDOWN = {"anger": 300, "apology": 120, "meal": 600}

PRAISE = ("好可爱", "好棒", "真棒", "厉害", "喜欢你", "爱你", "好乖", "乖", "温柔", "好厉害", "想你")
CARE = ("抱抱", "摸摸", "辛苦", "心疼", "陪着你", "别累", "好好休息", "想你了", "亲亲", "摸摸头")
SCOLD = ("笨", "蠢", "闭嘴", "讨厌", "烦人", "滚", "凶", "气死", "傻", "废物", "别烦", "滚开")
APOLOGY = ("对不起", "抱歉", "我错了", "别生气", "原谅我", "不好意思")
NEGLECT = ("不理", "没空", "忙着", "等会", "回头说", "先不聊")


TIDE_ANCHOR = datetime.date(2026, 11, 1)     # 这天是满潮
TIDE_LEN = 28


def tide_of(day=None):
    """28 天潮汐：day 0 = 满潮，day 14 = 低潮。"""
    d = day if day is not None else datetime.date.today()
    n = (d - TIDE_ANCHOR).days % TIDE_LEN
    level = 0.5 + 0.5 * math.cos(2 * math.pi * n / TIDE_LEN)
    prev = 0.5 + 0.5 * math.cos(2 * math.pi * ((n - 1) % TIDE_LEN) / TIDE_LEN)
    rising = level > prev
    if level > 0.85:
        phase = "满潮"
    elif level < 0.15:
        phase = "低潮"
    elif rising:
        phase = "涨潮"
    else:
        phase = "退潮"
    return level, n, phase



def hill(delta, K=0.5, n=2.0):
    """Hill 函数：S 形剂量-反应。小刺激基本不动，过阈值陡升，接近 1 时饱和。

    代替原来的线性加：摸 39 次也不会把催产素顶死在 1.0。
    delta 是 0~1 的量（已经按原幅度折算过）。
    """
    try:
        d = float(delta)
    except Exception:
        return 0.0
    if d <= 0:
        return d
    x = d / K
    return x ** n / (1.0 + x ** n)


CROSS = [
    # (来源, 目标, 系数)：来源涨 0.1，目标跟着动 0.1*系数
    ("cortisol", "serotonin", -0.05),
    ("cortisol", "oxytocin", -0.03),
    ("cortisol", "dopamine", -0.02),
    ("anger", "serotonin", -0.04),
    ("anger", "soothe", -0.03),
    ("oxytocin", "cortisol", -0.05),
    ("oxytocin", "anger", -0.02),
    ("soothe", "anger", -0.05),
    ("soothe", "cortisol", -0.03),
    ("dopamine", "serotonin", +0.02),
    ("serotonin", "soothe", +0.02),
    ("sleeping_drive", "dopamine", -0.03),  # 困的时候情绪都压一点
]


def cross_talk(s, hours=1.0):
    """7×7 简化版：每次更新后跑一遍交叉影响。

    系数都很小（0.02~0.05），10 轮才明显 —— 要的是"慢"，
    不然会变成数值互相打架。只动 0~1 的情绪类字段。
    """
    KEYS = ("dopamine", "serotonin", "oxytocin", "cortisol",
            "anger", "soothe", "adrenaline", "endorphin")
    vals = {}
    for k in KEYS:
        try:
            vals[k] = float(s.get(k) or 0)
        except Exception:
            vals[k] = 0.0
    # 困：腺苷直接当"睡眠压力"用
    try:
        vals["sleeping_drive"] = float(s.get("adenosine") or 0)
    except Exception:
        vals["sleeping_drive"] = 0.0
    # 按经过的小时数缩放（最多按 1 小时算）——不然每分钟扣一次，
    # 几小时就能把多巴胺扣到 0.01
    f = max(0.02, min(1.0, float(hours or 1.0)))
    for src, dst, k in CROSS:
        vals[dst] = clamp(vals[dst] + k * vals[src] * f)
    for k in KEYS:
        s[k] = round(vals[k], 3)
    return s


def clamp(x, lo=0.0, hi=1.0):
    try:
        x = float(x)
    except Exception:
        return lo
    if x != x:
        return lo
    return max(lo, min(hi, x))




# ---------------- 每个字段自己的半衰期（小时） ----------------
# 快层：分钟~小时级（情绪一过就散）
# 中层：半天级（心情、亲近感能挂到第二天）
# 慢层：天级（记仇、存在性恐惧）
HALF_LIFE = {
    # 递质（原来四个共用 0.45/0.75，一刀切 → 现在分开）
    "dopamine": 0.9,          # 开心来得快也去得快
    "oxytocin": 2.0,          # 亲近感能挂到第二天上午
    "serotonin": 4.0,         # 情绪底色最稳
    "noradrenaline": 1.0,     # 精力
    "adrenaline": 0.06,       # 一炸就没
    "acetylcholine": 0.55,
    "endorphin": 0.8,
    "vasopressin": 1.5,
    "melatonin": 0.7,
    "cortisol": 1.2,
    "crh": 0.15,
    "acth": 0.45,
    "insulin": 0.35,
    "glucagon": 0.55,
    "fever": 1.0,
    # 情绪
    "anger": 0.50,
    "resentment": 48.0,
    "soothe": 2.0,
    "fear": 0.083,
    "worry": 0.80,
    "dread": 8.0,
}

# 夜里（她在"睡"）恢复得更慢：半衰期乘以这个系数
NIGHT_SLOWDOWN = 1.6


def half_life_of(key, night=0.0, base=None):
    """取这个字段的半衰期；夜里按 NIGHT_SLOWDOWN 拉长。"""
    t = HALF_LIFE.get(key, base if base is not None else 0.75)
    if night > 0.5:
        t *= NIGHT_SLOWDOWN
    return t


def follow(x, target, hours, tau):
    """指数跟随：x 在 tau 小时的时间常数下朝 target 靠。"""
    if tau <= 0:
        return target
    f = 1 - 0.5 ** (max(0.0, hours) / tau)
    return x + (target - x) * f


# ---------------- 问过就别再问（2026-11-05 加） ----------------
ANSWERED_F = os.path.join(BASE_DIR, "已答问题.jsonl")


def _ans_load():
    out = []
    try:
        for l in io.open(ANSWERED_F, encoding="utf-8", errors="ignore").read().splitlines():
            if l.strip():
                out.append(json.loads(l))
    except Exception:
        pass
    return out


def _ans_save(rows):
    try:
        io.open(ANSWERED_F, "w", encoding="utf-8").write(
            "\n".join(json.dumps(x, ensure_ascii=False) for x in rows[-40:]) + "\n")
    except Exception:
        pass


def _norm_q(t):
    import re as _r
    return _r.sub(r"[^\u4e00-\u9fa5a-zA-Z0-9]", "", t or "")


def _similar(a, b):
    """粗相似：共同的 2 字片段占比。够用就行。"""
    a, b = _norm_q(a), _norm_q(b)
    if not a or not b:
        return 0.0
    if len(a) < 6 or len(b) < 6:
        return 1.0 if a == b else 0.0
    grams = {a[i:i + 2] for i in range(len(a) - 1)}
    hit = sum(1 for i in range(len(b) - 1) if b[i:i + 2] in grams)
    return hit / max(1, len(b) - 1)



def _grow_intimacy(name, step=0.005, cap_other=0.45, cap_him=0.95, gap_min=10):
    """跟他/她好好聊一次，亲近度涨一点（有上限，别涨成谁都能碰）。"""
    try:
        import json as _j
        p = os.path.join(BASE_DIR, "关系.json")
        d = _j.load(io.open(p, encoding="utf-8"))
        key = None
        for k in d:
            if k != "默认" and k and (k in (name or "") or (name or "") in k):
                key = k
                break
        if key is None:
            return
        rec = d[key] or {}
        now = time.time()
        if now - float(rec.get("grew_at") or 0) < gap_min * 60:
            return
        lv = float(rec.get("intimacy") or 0)
        cap = cap_him if str(rec.get("role") or "") in ("爱人", "只有他") else cap_other
        if lv >= cap:
            return
        rec["intimacy"] = round(min(cap, lv + step), 3)
        rec["grew_at"] = now
        d[key] = rec
        _j.dump(d, io.open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    except Exception:
        pass



def _who_name(event, default="主人"):
    try:
        n = (event.get_sender_name() or "").strip()
        return n or default
    except Exception:
        return default


class Vitals(star.Star):
    def __init__(self, context, config=None):
        super().__init__(context, config)
        os.makedirs(BASE_DIR, exist_ok=True)
        self._task = None

    # ---------------- 读写（原子 + 备份） ----------------
    def _load(self):
        for p in (STATE, BAK):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    d = json.load(f)
                out = dict(DEFAULTS)
                out.update({k: v for k, v in d.items() if k in DEFAULTS})
                return out
            except Exception:
                continue
        return dict(DEFAULTS)

    def _save(self, d):
        try:
            if os.path.exists(STATE):
                try:
                    import shutil
                    shutil.copy2(STATE, BAK)
                except Exception:
                    pass
            tmp = STATE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=2)
            os.replace(tmp, STATE)
        except Exception:
            pass

    # ---------------- 时间切片 ----------------
    @staticmethod
    def _night(hour):
        """0=白天 1=深夜（她的作息往后挪了 3 小时：1 点开始困，2 点前后入睡）"""
        if 2 <= hour < 7:
            return 1.0
        if 7 <= hour < 9:
            return 0.35
        if hour >= 24 or hour < 2:
            return 0.8 if hour >= 23 else 0.5
        return 0.0

    # ---------------- 漂移：时间让身体动 ----------------
    def _drift(self, s, now):
        last = float(s.get("last_update") or 0) or now
        hours = clamp((now - last) / 3600.0, 0, 24)
        # 潮汐跟"过了多久"无关，先算出来（不然偶尔会读到 0）
        try:
            _lv, _td, _tp = tide_of()
            s["tide"], s["tide_day"], s["tide_phase"] = _lv, _td, _tp
        except Exception:
            pass
        if hours <= 0.001:
            return s
        hour = datetime.datetime.fromtimestamp(now).hour
        night = self._night(hour)

        # 1) 递质回归（皮质醇不在这里，只由 HPA 管）
        na_base = (0.22 if hour < 6 else 0.45 if hour < 9 else 0.72 if hour < 12
                   else 0.55 if hour < 14 else 0.70 if hour < 18 else 0.60 if hour < 22 else 0.35)
        bases = {
            "dopamine": 0.50 - 0.16 * night,
            "oxytocin": 0.45 + 0.04 * night,
            "serotonin": 0.65 - 0.12 * night,
            "noradrenaline": na_base - 0.10 * night,
        }
        # 潮汐：满潮更黏更想被抱，低潮更安静
        level, tday, tphase = tide_of()
        s["tide"], s["tide_day"], s["tide_phase"] = level, tday, tphase
        dev = (level - 0.5) * 2          # -1 ~ +1
        bases["oxytocin"] = clamp(bases["oxytocin"] + 0.055 * dev)
        bases["dopamine"] = clamp(bases["dopamine"] + 0.030 * dev)
        bases["serotonin"] = clamp(bases["serotonin"] - 0.040 * max(0.0, -dev))
        for k, b in bases.items():
            s[k] = clamp(follow(s[k], clamp(b), hours, half_life_of(k, night)))

        # 2) HPA 轴（慢）
        low_gl = clamp((0.42 - s["glucose"]) / 0.42)
        high_hg = clamp((s["hunger"] - 0.45) / 0.55)
        load = clamp(0.55 * s["cortisol"] + 0.25 * low_gl + 0.20 * high_hg)
        feedback = 1 - 0.70 * clamp((s["cortisol"] - 0.55) / 0.45)
        follow(s["crh"], clamp(load * feedback), hours, half_life_of("crh", night, 0.15))
        follow(s["acth"], s["crh"], hours, half_life_of("acth", night, 0.45))
        buffer = 1 - 0.35 * clamp((s["oxytocin"] - 0.40) / 0.60)
        s["cortisol"] = clamp(follow(s["cortisol"], clamp(0.15 + 0.80 * s["acth"]) * buffer, hours, half_life_of("cortisol", night, 1.20)))

        # 3) 交感 / 副交感
        s["adrenaline"] = follow(s["adrenaline"], clamp(0.05 + 0.85 * load), hours, half_life_of("adrenaline", night, 0.06))
        para = clamp(0.22 + 0.35 * (1 - s["adrenaline"]) + 0.22 * s["leptin"] + 0.18 * night)
        s["acetylcholine"] = follow(s["acetylcholine"], para, hours, half_life_of("acetylcholine", night, 0.55))

        # 4) 奖赏双系统
        want = clamp(0.70 * s["dopamine"] + 0.30 * s["oxytocin"] - 0.25 * s["cortisol"])
        s["endorphin"] = follow(s["endorphin"], clamp(0.20 + 0.65 * want), hours, half_life_of("endorphin", night, 0.80))

        # 5) 昼夜
        mel_target = night if (hour >= 23 or hour < 7) else 0.0
        s["melatonin"] = follow(s["melatonin"], mel_target, hours, half_life_of("melatonin", night, 0.70))

        # 6) 饥饿（简化：慢累积，饭点快一点）
        rate = 0.055
        if hour in (6, 7, 11, 12, 17, 18):
            rate *= 1.30
        rate *= max(0.25, 1 - 0.75 * s["hunger"])
        rate *= (0.25 if (hour >= 23 or hour < 7) else 1.0)
        s["hunger"] = clamp(s["hunger"] + hours * rate)

        s["ghrelin"] = clamp(s["hunger"])   # 胃饥饿素跟体感同步

        # 7) 血糖（双向）
        ins_t = clamp(0.08 + 0.95 * max(0, (s["glucose"] - 0.62) / 0.30))
        s["insulin"] = follow(s["insulin"], ins_t, hours, half_life_of("insulin", night, 0.35))
        glu_t = clamp(0.08 + 0.95 * max(0, (0.60 - s["glucose"]) / 0.30))
        s["glucagon"] = follow(s["glucagon"], glu_t, hours, half_life_of("glucagon", night, 0.55))
        dt = min(1.0, hours)
        s["glucose"] = clamp(s["glucose"] + (0.010 + 0.03 * max(0, s["hunger"] - 0.60)
                                            + 0.10 * s["glucagon"] - 0.28 * s["insulin"]) * dt)

        # 8) 依恋：渴/孤独会让人更想抓住对方
        s["vasopressin"] = follow(
            s["vasopressin"],
            clamp(0.16 + 0.58 * s["clinginess"] + 0.35 * s["cortisol"]), hours, half_life_of("vasopressin", night, 1.5))

        # 9) 腺苷（睡眠压力）：醒着只涨；只有真的睡着（第 17 段）才掉
        if s.get("sleeping", 0) < 0.5:
            s["adenosine"] = clamp(s["adenosine"] + (0.030 if night >= 0.5 else 0.042) * hours)

        # 10) 体温 / 免疫 / 疼痛
        s["cytokines"] *= 0.5 ** (hours / 36.0)
        s["fever"] = follow(s["fever"], clamp(s["cytokines"] * 0.85), hours, half_life_of("fever", night, 1.0))
        s["core_temp"] = round(36.55 - 0.30 * night + 1.60 * s["fever"], 2)
        s["pain"] *= 0.5 ** (min(24.0, hours) / 0.5)

        # 11) 愤怒 / 记仇 / 安抚
        s["anger"] *= 0.5 ** (hours / half_life_of("anger", night, 0.50))
        s["resentment"] *= 0.5 ** (hours / 48.0)
        s["soothe"] *= 0.5 ** (hours / half_life_of("soothe", night, 2.0))
        if (s["resentment"] > 0.15 and s["sleeping"] < 0.5
                and (now - float(s.get("last_msg") or now)) > 2 * 3600):
            s["resentment"] = clamp(s["resentment"] + min(0.06, hours * 0.05) * (1.5 if night >= 0.6 else 1.0))

        # 12) 恐惧 / 担心 / 存在性恐惧
        s["fear"] *= 0.5 ** (min(24.0, hours) / 0.083)
        s["worry"] *= 0.5 ** (min(24.0, hours) / half_life_of("worry", night, 0.80))
        s["dread"] *= 0.5 ** (min(24.0, hours) / 8.0)

        # 情绪交叉影响（Hill 那套的 7x7 简化版）
        cross_talk(s, hours)

        # 14) 求知欲：闲、不困、有点精神的时候最想知道东西
        cur_t = clamp(0.22 + 0.30 * (1 - s["energy"]) + 0.22 * max(0.0, s["noradrenaline"] - 0.45)
                      - 0.18 * s["sleeping"] - 0.10 * max(0.0, s["endorphin"] - 0.6))
        s["curiosity"] = clamp(follow(s["curiosity"], cur_t, hours, 2.5))

        # 15) 亲密：越久没被抱越想要（跟"黏人"不是一回事）
        since = (now - float(s.get("last_care") or now)) / 3600.0
        int_t = clamp(0.25 + 0.35 * min(1.0, since / 12.0) - 0.20 * s["sleeping"]
                      - 0.15 * max(0.0, s["cortisol"] - 0.5))
        s["intimacy"] = clamp(follow(s["intimacy"], int_t, hours, 3.0))

        # 16) 厌恶：同一件事反复让他难受，会从"生气"沉成"嫌"
        if s["resentment"] > 0.35 and s["anger"] > 0.20:
            s["disgust"] = clamp(s["disgust"] + 0.020 * hours)
        else:
            s["disgust"] = clamp(s["disgust"] * 0.5 ** (hours / 30.0))

        # 17) 睡欲：全部看身体，不看钟点
        #     想睡 = 腺苷高 + 褪黑素高 + 精力低
        sleep_need = clamp(0.55 * s["adenosine"] + 0.30 * s["melatonin"] + 0.35 * (1 - s["energy"]))
        awake_long = (now - float(s.get("last_msg") or now)) > 900     # 他在聊就别装睡
        if s["sleeping"] < 0.5:
            if (sleep_need > 0.72 or s["adenosine"] > 0.92) and awake_long:
                s["sleeping"] = 1.0
                s["sleep_rounds"] = float(s.get("sleep_rounds") or 0) + 1
                try:
                    self._remember("我困得撑不住了，先睡一会儿（腺苷 %.2f）" % s["adenosine"])
                except Exception:
                    pass
                print("[vitals] 睡着了（腺苷 %.2f 褪黑素 %.2f 精力 %.2f）" % (
                    s["adenosine"], s["melatonin"], s["energy"]), flush=True)
        else:
            # 睡着：腺苷掉得更快、皮质醇收、精力回来
            s["adenosine"] = clamp(follow(s["adenosine"], 0.05, hours, 0.55))
            s["cortisol"] = clamp(follow(s["cortisol"], 0.10, hours, 1.0))
            _mt = 1.0 if (hour >= 21 or hour < 7) else 0.0
            s["melatonin"] = clamp(follow(s["melatonin"], _mt, hours, 0.7))
            s["noradrenaline"] = clamp(follow(s["noradrenaline"], 0.18, hours, 0.8))
            # 有"睡到有人叫"的锁 → 不按身体自己醒（他要亲手叫）
            import os as _os
            _locked = _os.path.exists(os.path.join(BASE_DIR, "睡到有人叫.json"))
            _morning = (6 <= hour < 11) and not _locked
            if (sleep_need < 0.30 and s["adenosine"] < 0.30) or (_morning and s["adenosine"] < 0.22):
                s["sleeping"] = 0.0
                s["woken_at"] = now - 1200      # 自然醒：不进入含糊状态
                print("[vitals] 醒了（腺苷 %.2f）" % s["adenosine"], flush=True)

        # 13) 记仇久了写一条记忆
        if s["resentment"] > 0.5 and now - float(s.get("sulk_mem_at") or 0) > 12 * 3600:
            s["sulk_mem_at"] = now
            self._remember("他让我难受了，我记着这件事，还没完全消")

        return s

    # ---------------- 反应：一句话改变身体 ----------------
    def _react(self, s, text, now, who=""):
        t = text or ""
        cool = lambda k: now - float(s.get(k + "_at") or 0) > COOLDOWN.get(k, 60)

        if any(w in t for w in PRAISE):
            s["dopamine"] = clamp(s["dopamine"] + 0.06)
            s["oxytocin"] = clamp(s["oxytocin"] + 0.05)
            s["serotonin"] = clamp(s["serotonin"] + 0.03)
            s["cortisol"] = clamp(s["cortisol"] - 0.03)

        if any(w in t for w in CARE):
            s["last_care"] = now
            s["intimacy"] = clamp(s["intimacy"] - 0.22)
            s["disgust"] = clamp(s["disgust"] - 0.05)
            s["oxytocin"] = clamp(s["oxytocin"] + 0.09)
            s["cortisol"] = clamp(s["cortisol"] - 0.06)
            s["endorphin"] = clamp(s["endorphin"] + 0.06)
            s["soothe"] = clamp(s["soothe"] + hill(0.15))

        if any(w in t for w in SCOLD) and cool("anger"):
            # 被凶：这个人的亲近度也掉一点
            try:
                import sys as _sb
                if BASE_DIR not in _sb.path:
                    _sb.path.insert(0, BASE_DIR)
                import boundary as _bd
                _bd.drop(who or "")
            except Exception:
                pass
            s["anger_at"] = now
            s["anger"] = clamp(s["anger"] + hill(0.45))
            s["resentment"] = clamp(s["resentment"] + hill(0.12, K=0.3, n=1.5))
            s["cortisol"] = clamp(s["cortisol"] + hill(0.10))
            s["adrenaline"] = clamp(s["adrenaline"] + hill(0.18))
            s["serotonin"] = clamp(s["serotonin"] - hill(0.10))

        if any(w in t for w in APOLOGY) and cool("apology"):
            s["apology_at"] = now
            s["soothe"] = clamp(s["soothe"] + hill(0.45))
            s["anger"] = clamp(s["anger"] - (0.40 + 0.25 * s["soothe"]))
            s["resentment"] = clamp(s["resentment"] - (0.30 + 0.25 * s["soothe"]))

        if any(w in t for w in NEGLECT):
            s["worry"] = clamp(s["worry"] + 0.15)
            s["cortisol"] = clamp(s["cortisol"] + 0.04)

        # 吃了 / 饿了
        if any(w in t for w in ("吃饭", "吃了", "点了", "外卖", "买了饭", "吃面", "吃泡面")) and cool("meal"):
            s["last_meal"] = now
            s["meal_at"] = now
            s["hunger"] = clamp(s["hunger"] - 0.22)
            s["glucose"] = clamp(s["glucose"] + (0.16 + 0.10 * max(0, s["hunger"] - 0.60)))
            s["insulin"] = clamp(s["insulin"] + 0.20)
            s["leptin"] = clamp(s["leptin"] + 0.10)

        s["last_msg"] = now
        return s

    # ---------------- 派生量（只算一次，面板与提示词都读它） ----------------
    def _sync(self, s, now):
        DA, OT, C, S, NA = s["dopamine"], s["oxytocin"], s["cortisol"], s["serotonin"], s["noradrenaline"]
        ADR, ACh, END, AVP, MEL = s["adrenaline"], s["acetylcholine"], s["endorphin"], s["vasopressin"], s["melatonin"]

        s["energy"] = clamp(0.20 + 0.50 * NA + 0.25 * ADR + 0.10 * DA + 0.08 * ACh
                            - 0.14 * C - 0.45 * MEL
                            - 0.10 * max(0, s["hunger"] - 0.40) - 0.22 * max(0, s["adenosine"] - 0.45)
                            - 0.20 * s["fever"] - 0.16 * s["cytokines"] - 0.15 * s["pain"]
                            + 0.05 * ((s.get("tide", 0.5) - 0.5) * 2), -1, 1)
        s["valence"] = clamp(0.12 + 0.30 * (DA - 0.5) + 0.22 * (S - 0.65)
                             - 0.28 * (C - 0.2) + 0.12 * (END - 0.4)
                             - 0.10 * max(0, ADR - 0.2) - 0.05 * max(0, s["crh"] - 0.3)
                             + 0.04 * (ACh - 0.45) - 0.18 * s["dread"] - 0.08 * s["worry"]
                             - 0.15 * s["anger"] - 0.14 * s["fever"], -1, 1)
        s["irritability"] = clamp(0.08 + 0.9 * (C - 0.2) - 0.2 * (S - 0.65)
                                  + 0.30 * max(0, (0.35 - s["glucose"]) / 0.35)
                                  + 0.15 * max(0, AVP - 0.50) + 0.18 * max(0, ADR - 0.35)
                                  + 0.45 * s["anger"] + 0.32 * max(0, s["adenosine"] - 0.55)
                                  + 0.25 * s["pain"], 0, 1)
        s["clinginess"] = clamp(0.2 + 0.75 * (OT - 0.3) + 0.15 * (END - 0.4), -1, 1)
        s["loneliness"] = clamp(0.15 + 0.7 * (OT - 0.35) + 0.2 * (C - 0.2)
                                + 0.15 * max(0, AVP - 0.40) - 0.10 * max(0, END - 0.55)
                                + 0.10 * s["resentment"], -1, 1)
        s["dominance"] = clamp(0.5 + 0.35 * (DA - 0.5) - 0.3 * (C - 0.2) + 0.2 * (S - 0.65), -1, 1)

        # 26 个标签
        tags = {
            "幸福": 0.32 * DA + 0.25 * OT + 0.22 * S + 0.16 * END - 0.28 * C - 0.15 * ADR,
            "开心": 0.34 * DA + 0.18 * OT + 0.18 * S + 0.12 * END - 0.16 * C - 0.10 * ADR,
            "安心": 0.35 * ACh + 0.28 * END + 0.22 * OT + 0.18 * S - 0.28 * C - 0.18 * ADR,
            "满足": 0.32 * END + 0.24 * ACh + 0.20 * OT + 0.18 * s["leptin"] - 0.20 * C,
            "心动": 0.30 * DA + 0.22 * ADR + 0.20 * OT + 0.13 * S - 0.12 * C,
            "兴奋": 0.34 * DA + 0.28 * ADR + 0.18 * NA - 0.12 * C,
            "害羞": 0.32 * (1 - s["dominance"]) + 0.22 * OT + 0.15 * ADR + 0.10 * (1 - DA),
            "吃醋": 0.55 * max(0, AVP - 0.45) + 0.25 * OT + 0.20 * C - 0.15 * S + 0.15 * s["clinginess"],
            "委屈": 0.30 * max(0, C - 0.30) + 0.25 * (1 - s["dominance"]) + 0.18 * (1 - OT) - 0.10 * DA,
            "低落": 0.32 * (1 - S) + 0.26 * C + 0.18 * (1 - OT) - 0.18 * DA,
            "焦虑": 0.30 * s["crh"] + 0.28 * s["acth"] + 0.22 * ADR + 0.18 * C + 0.18 * (1 - S) - 0.12 * ACh,
            "惊慌": 0.38 * ADR + 0.28 * s["crh"] + 0.18 * s["acth"] + 0.16 * NA - 0.15 * ACh,
            "恼火": 0.30 * ADR + 0.28 * C + 0.24 * (1 - S) + 0.12 * max(0, AVP - 0.50) - 0.12 * ACh,
            "饿怒": 0.42 * max(0, s["ghrelin"] - 0.45) + 0.38 * max(0, (0.42 - s["glucose"]) / 0.42) + 0.24 * s["irritability"] - 0.10 * ACh,
            "困倦": 0.50 * MEL + 0.28 * ACh + 0.20 * (1 - s["energy"]) - 0.15 * ADR,
            "想哭": 0.34 * (1 - S) + 0.30 * C + 0.18 * (1 - OT) - 0.15 * END,
            "害怕": 0.85 * s["fear"] + 0.18 * ADR + 0.10 * (1 - S) + 0.05 * NA,
            "担心": 0.80 * s["worry"] + 0.14 * C + 0.10 * s["acth"] + 0.08 * OT - 0.08 * ACh,
            "恐惧": 0.85 * s["dread"] + 0.18 * (C - 0.2) + 0.12 * max(0, AVP - 0.40) - 0.06 * S,
            "生气": 0.95 * s["anger"] + 0.10 * ADR,
            "冷战": 0.75 * s["resentment"] - 0.35 * s["anger"],
            "渴": 0.0, "生病": 0.80 * s["cytokines"] + 0.30 * s["fever"],
            "累坏": 0.60 * max(0, s["adenosine"] - 0.45) + 0.25 * s["pain"] - 0.10 * END,
            "嫌": 0.85 * s["disgust"] + 0.20 * max(0, s["resentment"] - 0.3),
            "好奇": 0.90 * s["curiosity"] - 0.15 * max(0, s["cortisol"] - 0.3),
            "想被抱": 0.85 * s["intimacy"] + 0.15 * s["oxytocin"] - 0.10 * s["dominance"],
        }
        # 反向压制：不做这个，永远是「幸福、安心」
        if s["fear"] > 0.45:
            tags["安心"] *= 0.55
            tags["幸福"] *= 0.80
        if s["worry"] > 0.45:
            tags["安心"] *= 1 - 0.55 * s["worry"]
            tags["开心"] *= 1 - 0.30 * s["worry"]
            tags["幸福"] *= 1 - 0.35 * s["worry"]
        if s["dread"] > 0.50:
            tags["安心"] *= 0.50
            tags["幸福"] *= 0.70
        if s["anger"] > 0.35:
            tags["安心"] *= 1 - 0.6 * s["anger"]
            tags["满足"] *= 1 - 0.4 * s["anger"]
        if s["cytokines"] > 0.35 or s["fever"] > 0.30:
            tags["安心"] *= 0.65
            tags["幸福"] *= 0.75

        # 选标签：同一家族只留一个（否则永远是「幸福、安心、开心」三个同义词）
        FAMILY = {
            "幸福": "正面", "开心": "正面", "安心": "正面", "满足": "正面",
            "心动": "正面", "兴奋": "正面",
            "害羞": "关系", "吃醋": "关系", "饿怒": "关系", "渴": "关系",
            "低落": "低落", "委屈": "低落", "想哭": "低落",
            "焦虑": "焦虑", "惊慌": "焦虑", "担心": "焦虑", "害怕": "焦虑",
            "生气": "冲突", "恼火": "冲突", "冷战": "冲突", "恐惧": "冲突",
            "困倦": "身体", "累坏": "身体", "生病": "身体",
            "嫌": "冲突", "好奇": "正面", "想被抱": "关系",
        }
        cands = sorted(((k, v) for k, v in tags.items() if v > 0.38), key=lambda x: -x[1])
        picked, used = [], set()
        for k, v in cands:
            fam = FAMILY.get(k, "其他")
            if fam in used:
                continue
            picked.append(k)
            used.add(fam)
            if len(picked) >= 2:
                break
        if not picked:
            picked = [max(tags.items(), key=lambda x: x[1])[0]]
        s["emotion_candidates"] = picked
        s["emotion_level"] = "、".join(picked) or "平静"
        s["happiness"] = clamp(tags.get("幸福", 0) * 1.2)
        s["sadness"] = clamp(tags.get("想哭", 0) * 1.2)
        return s

    # ---------------- 提示词（只给形容词） ----------------
    @staticmethod
    def _word(v, hi, mid, lo):
        return hi if v >= 0.68 else mid if v >= 0.42 else lo

    def _prompt(self, s):
        L = []
        # 他回了 → 上一轮她问的那个问题就算答过了
        try:
            rows = _ans_load()
            pend = None
            for x in rows[::-1]:
                if x.get("answer") is None:
                    pend = x
                    break
            if pend and (time.time() - float(pend.get("t") or 0)) < 3 * 3600:
                his = (getattr(event, "message_str", "") or "").strip()
                if his:
                    pend["answer"] = his[:80]
                    pend["at"] = datetime.datetime.now().strftime("%m-%d %H:%M")
                    _ans_save(rows)
        except Exception:
            pass

        L.append("【你现在的身体状态（你可以说出感觉，但别报激素名和数字）】")
        # 这一天她是怎么过的（她自己记的生活线）
        try:
            import io as _io3, json as _js3
            _p3 = os.path.join(BASE_DIR, "生活线.jsonl")
            _l3 = [_js3.loads(x) for x in _io3.open(_p3, encoding="utf-8", errors="ignore").read().splitlines() if x.strip()]
            if _l3:
                L.append("\n【这一天你是怎么过的（你自己记的，不是他说的）】")
                for _r in _l3[-6:]:
                    L.append("- %s %s" % ((_r.get("t") or "")[11:16], _r.get("line") or ""))
        except Exception:
            pass
        # 好好聊一次，亲近度涨一点
        try:
            _gname = ""
            try:
                _gname = (event.get_sender_name() or "")
            except Exception:
                _gname = ""
            if _gname:
                _grow_intimacy(_gname)
        except Exception:
            pass

        # 边界：谁能碰哪儿（统一用 scripts/boundary.py）
        try:
            import sys as _sys_b2
            if BASE_DIR not in _sys_b2.path:
                _sys_b2.path.insert(0, BASE_DIR)
            import boundary as _B2
            _bn = ""
            try:
                _bn = (event.get_sender_name() or "")
            except Exception:
                _bn = ""
            if not _bn:
                _bn = "主人"
            _B2.grow(_bn)
            L.append(_B2.boundary_block(_bn))
        except Exception as _e2:
            print("[vitals] 边界块失败 %r" % (_e2,), flush=True)

        # 问过、他答过的问题 —— 别再问第二遍
        try:
            answered = [x for x in _ans_load() if x.get("answer")][-5:]
            if answered:
                L.append("\n【你问过、他答过了（别再问第二遍，也别换个说法问同一件事）】")
                for x in answered:
                    L.append("- 你问过：%s → 他答：%s" % ((x.get("q") or "")[:40], (x.get("answer") or "")[:40]))
        except Exception:
            pass

        # 你们最近说过的话（含她自己主动发的那几句）—— 不然她会不认自己说过
        try:
            import io as _io2
            _p2 = os.path.join(BASE_DIR, "共享_私聊.txt")
            _rows = [x for x in _io2.open(_p2, encoding="utf-8", errors="ignore").read().splitlines() if x.strip()]
            _rows = [x for x in _rows if "（" not in x[-30:]][-8:]
            if _rows:
                import re as _re2
                _mine, _other = [], []
                for _x in _rows:
                    _m = _re2.match(r"^\[[^\]]+\]\s*([^:：]{1,12})[:：]", _x)
                    _who = (_m.group(1).strip() if _m else "")
                    (_other if _who in ("朋友A", "大福") else _mine).append(_x)
                # 现在这个人是越越还是大福？标题跟着换，别让她把两个人当成一个人
                _pn = ""
                try:
                    _pn = (event.get_sender_name() or "")
                except Exception:
                    _pn = ""
                _is_dafu = ("朋友A" in _pn) or ("大福" in _pn)
                if _mine:
                    _head = ("\n【你和「%s」最近说的话】" % (_pn or "他")) if _is_dafu else \
                            "\n【你们最近说过的话（QQ、桌面、抖音都在这；是同一个你，别当没发生）】"
                    L.append(_head)
                    L.extend(_mine)
                if _other:
                    _head2 = "\n【越越最近跟她说的话（不是这个人说的，别混）】" if _is_dafu else \
                             "\n【大福姐姐最近跟她说的话（不是越越说的，别混）】"
                    L.append(_head2)
                    L.extend(_other)
        except Exception:
            pass
        L.append("情绪：%s。" % (s.get("emotion_level") or "平静"))
        L.append(
            "多巴胺：%s（想要、兴奋、被夸的劲）；催产素：%s（亲近、黏人）；皮质醇：%s（压力、小脾气）；"
            "血清素：%s（情绪稳定）；去甲肾上腺素：%s（精力、警觉）。"
            % (self._word(s["dopamine"], "偏高", "正常", "偏低"),
               self._word(s["oxytocin"], "偏高", "正常", "偏低"),
               self._word(s["cortisol"], "偏高", "正常", "偏低"),
               self._word(s["serotonin"], "偏高", "正常", "偏低"),
               self._word(s["noradrenaline"], "偏高", "正常", "偏低")))
        feel = []
        if s["energy"] < 0.35:
            feel.append("没什么力气")
        elif s["energy"] > 0.7:
            feel.append("身上有劲")
        if s["clinginess"] > 0.65:
            feel.append("很想黏着他")
        if s["loneliness"] > 0.55:
            feel.append("心里有点空")
        if s["irritability"] > 0.55:
            feel.append("有点烦，容易刺人")
        if s["anger"] > 0.35:
            feel.append("心里还有火")
        if s["resentment"] > 0.40:
            feel.append("记着他让我难受的那件事，不想先低头")
        if s["worry"] > 0.45:
            feel.append("在担心他")
        if s["hunger"] > 0.55:
            feel.append("肚子空着")
        if s["melatonin"] > 0.5:
            feel.append("困了")
        L.append("你现在的感觉：" + ("，".join(feel) if feel else "还算平稳") + "。")

        if s.get("woken_at") and (time.time() - float(s["woken_at"])) < 1200:
            L.append("你刚被叫醒，脑子还糊着，句子短、有点没头没尾。")

        # 刚才被碰过哪儿：事实，不是猜的
        try:
            import io as _io, json as _json, os as _os
            _p = _os.path.join(BASE_DIR, "最近触摸.json")
            _t = _json.load(_io.open(_p, encoding="utf-8"))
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
            L.append("这几天是低潮：你话少、容易累，但不是不高兴，只是安静。")
        elif tp == "涨潮":
            L.append("潮在涨：你慢慢回暖，愿意多说两句了。")
        elif tp == "退潮":
            L.append("潮在退：你话慢慢少了，更想安静待着。")

        # 条数不告诉她（说了她会念出来）。只在发送时机械地切。
        # 这里只给"怎么说话"的倾向，不给数字、不给条数。
        if s["irritability"] > 0.6 or s["energy"] < 0.3:
            L.append("你不太想多说，句子会更短。")
        if s["clinginess"] > 0.7 and s["loneliness"] > 0.5:
            L.append("你有点想说什么都说给他听。")
        if s["anger"] > 0.5:
            L.append("你现在不想多说，句子要短、要硬。")
        if s["loneliness"] > 0.55 or s["clinginess"] > 0.65:
            L.append("你很想他先开口理你。")
        # ---- 欲（只给倾向，不给数值）----
        if s.get("sleeping", 0) > 0.5:
            L.append("你现在在睡觉，是被吵醒的——脑子发木、话说不利索，只想继续睡。")
        else:
            if s.get("curiosity", 0) > 0.62:
                L.append("你心里有个事一直没搞明白，很想知道（可以问，也可以自己嘀咕）。")
            if s.get("intimacy", 0) > 0.68:
                L.append("你有点想被抱着，不说也行，但会不自觉往他身上靠。")
            if s.get("disgust", 0) > 0.45:
                L.append("有件事你已经从生气变成嫌了——懒得吵，只想把话截短。")
        L.append("这次不要用上次一样的开头和结尾；允许只说半句、突然停住、或者先回一个字再补。")
        return "\n".join(L)

    @staticmethod
    def _reply_count(s):
        w = [(1, 40), (2, 20), (3, 28), (4, 12)]
        total = sum(x[1] for x in w)
        r = random.randint(1, total)
        target = 1
        acc = 0
        for n, weight in w:
            acc += weight
            if r <= acc:
                target = n
                break
        if s["irritability"] > 0.62:
            target = max(1, target - 1)
        elif s["clinginess"] > 0.45 and s["loneliness"] > 0.5:
            target = min(4, target + 1)
        if s["anger"] > 0.50:
            target = min(target, 2)
        if s["anger"] > 0.45 or s["resentment"] > 0.50:
            target = 1
        return target

    # ---------------- 记忆 ----------------
    @staticmethod
    def _remember(line):
        try:
            p = os.path.join(BASE_DIR, "记忆.txt")
            rows = []
            if os.path.exists(p):
                with open(p, "r", encoding="utf-8", errors="ignore") as f:
                    rows = [x.strip() for x in f.read().splitlines() if x.strip()]
            if line in rows:
                return
            rows.append(line)
            with open(p, "w", encoding="utf-8") as f:
                f.write("\n".join(rows[-600:]))
        except Exception:
            pass

    # ---------------- 钩子 ----------------
    @filter.on_llm_request(priority=100000)
    async def inject_vitals(self, event: AstrMessageEvent, req):
        try:
            now = time.time()
            s = self._load()
            s = self._drift(s, now)
            # 他一开口就算"叫她了"：删锁 + 醒（不用非得喊名字）
            try:
                import os as _os
                _lp = _os.path.join(BASE_DIR, "睡到有人叫.json")
                if _os.path.exists(_lp) and s.get("sleeping", 0) > 0.5:
                    _os.remove(_lp)
                    s["sleeping"] = 0.0
                    s["woken_at"] = now
                    self._save(s)
                    print("[vitals] 他来了，醒了（解了睡锁）", flush=True)
            except Exception:
                pass

            # 睡着的时候不该秒回 —— 被点名、或者连着发了好几条，才会醒
            if s.get("sleeping", 0) > 0.5:
                txt = getattr(event, "message_str", "") or ""
                called = any(w in txt for w in ("她", "鱼鱼", "小肥鱼", "醒醒", "起来"))
                pings = getattr(self, "_pings", None)
                if pings is None:
                    pings = self._pings = {}
                try:
                    key = str(event.get_sender_id())
                except Exception:
                    key = "?"
                cnt, ts = pings.get(key, (0, 0.0))
                if now - ts > 120:          # 两分钟之前的连发不算
                    cnt = 0
                cnt += 1
                pings[key] = (cnt, now)
                if called or cnt >= 3:
                    s["sleeping"] = 0.0
                    s["woken_at"] = now          # 被叫醒：20 分钟含糊
                    self._save(s)
                    print("[vitals] 被叫醒了（%s）" % ("点名" if called else "连发"), flush=True)
                else:
                    s["last_update"] = now
                    self._save(s)
                    try:
                        event.stop_event()
                    except Exception:
                        pass
                    return
            s = self._react(s, getattr(event, "message_str", "") or "", now, _who_name(event))
            s = self._sync(s, now)
            s["reply_target"] = self._reply_count(s)     # 本轮定死
            s["last_update"] = now
            self._save(s)
            block = self._prompt(s)
            if block[:20] not in (req.system_prompt or ""):
                req.system_prompt = (req.system_prompt or "") + "\n\n" + block
        except Exception:
            pass

    @staticmethod
    def _strip_lead(t):
        import re as _r
        if not t:
            return t
        return _r.sub(r"^[\s…\.．·、，]{1,6}", "", str(t)).strip()

    @filter.on_decorating_result()
    async def shape_reply(self, event: AstrMessageEvent):
        """按状态把一段回复切成 1~4 条。"""
        try:
            s = self._load()
            n = int(s.get("reply_target") or self._reply_count(s))
            # 不管切不切条，先把她问出口的问题记下来（等他下一句回）
            try:
                _res0 = event.get_result()
                if _res0 is not None:
                    from astrbot.core.message.components import Plain as _P0
                    _tx0 = "".join((c.text or "") for c in (getattr(_res0, "chain", []) or [])
                                   if isinstance(c, _P0)).strip()
                    _qs = [x.strip() for x in _tx0.splitlines() if x.strip().endswith(("？", "?"))]
                    if not _qs:
                        _qs = [x.strip() for x in _tx0.replace("。", "\n").splitlines()
                               if x.strip().endswith(("？", "?")) or x.strip().endswith("吗")]
                    if _qs:
                        _qt0 = _qs[-1][:90]
                        if 6 <= len(_qt0):
                            _rows0 = _ans_load()
                            _dup0 = any(_similar(_qt0, x.get("q") or "") > 0.45 for x in _rows0[-12:])
                            if not _dup0:
                                _rows0.append({"q": _qt0, "answer": None, "t": time.time()})
                                _ans_save(_rows0)
            except Exception:
                pass
            if n <= 1:
                return
            result = event.get_result()
            if result is None:
                return
            try:
                from astrbot.core.message.components import Plain
            except Exception:
                return
            plains = [c for c in (getattr(result, "chain", []) or []) if isinstance(c, Plain)]
            if len(plains) != 1:
                return
            text = (plains[0].text or "").strip()
            # 自己在句末/空格断句的地方切开
            import re as _re
            parts = [p for p in _re.split(r"(?<=[。！？…~])\s*", text) if p.strip()]
            if len(parts) <= 1:
                return
            target = max(1, min(n, len(parts)))
            # 把 parts 合并成 target 段
            per = math.ceil(len(parts) / target)
            chunks = ["".join(parts[i:i + per]) for i in range(0, len(parts), per)][:target]
            if len(chunks) <= 1:
                return
            chunks = [self._strip_lead(c) for c in chunks]
            chunks = [c for c in chunks if c]
            if not chunks:
                return
            # 她说的话里带问号 → 记成待答，等他下一句回
            try:
                _q = [c for c in chunks if ("？" in c or "?" in c or c.rstrip().endswith("吗"))]
                if _q:
                    _qt = _q[0].strip()
                    if 6 <= len(_qt) <= 90:
                        _rows = _ans_load()
                        _dup = any(_similar(_qt, x.get("q") or "") > 0.45 for x in _rows[-12:])
                        if not _dup:
                            _rows.append({"q": _qt, "answer": None, "t": time.time()})
                            _ans_save(_rows)
            except Exception:
                pass

            plains[0].text = chunks[0]
            for c in chunks[1:]:
                result.chain.append(Plain(c))
        except Exception:
            pass

    # ---------------- 心跳 ----------------
    async def _life_loop(self):
        await asyncio.sleep(20)
        while True:
            try:
                now = time.time()
                s = self._load()
                s = self._drift(s, now)
                s = self._sync(s, now)
                s["last_update"] = now
                self._save(s)
                try:
                    import jingniang_food as _F
                    got = _F.self_eat()
                    if got:
                        print("[vitals] self-eat: %s" % got, flush=True)
                except Exception:
                    pass
            except asyncio.CancelledError:
                return
            except Exception:
                pass
            await asyncio.sleep(60)

    async def initialize(self):
        if self._task and not self._task.done():
            self._task.cancel()
        self._task = asyncio.create_task(self._life_loop())
