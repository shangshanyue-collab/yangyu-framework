# 开源版：路径与名字都从这里取，别写死
import os as _os
MEM_DIR = _os.environ.get("JN_MEM", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data"))
BASE_DIR = _os.environ.get("JN_BASE", _os.path.dirname(_os.path.abspath(__file__)))
# -*- coding: utf-8 -*-
"""生活线：她自己的日子

每 2 小时（白天 9:00~23:00）记一句"我这会儿在干嘛/在想什么"，只写不发。
醒来时把最近 8 条给她看 —— 让她有"我一直在"的连续感。

跑法：python 生活线.py          # 正常记
      python 生活线.py --dry    # 只打印，不写

存：<JN_MEM>/生活线.jsonl
"""
import io
import json
import os
import sys
import urllib.request
from datetime import datetime

try:
    import guard as _g
    _g.exit_if_gaming()
except SystemExit:
    raise
except Exception:
    pass

MEM = MEM_DIR
LINE_F = os.path.join(MEM, "生活线.jsonl")
MOOD_F = os.path.join(MEM, "心情.json")
KEY = os.environ.get("DEEPSEEK_KEY", "REDACTED_DEEPSEEK_KEY")
MODEL = "deepseek-flash"


def _rows(p):
    try:
        return [x.strip() for x in io.open(p, encoding="utf-8", errors="ignore").read().splitlines() if x.strip()]
    except Exception:
        return []


def _load_lines():
    out = []
    for l in _rows(LINE_F):
        try:
            out.append(json.loads(l))
        except Exception:
            pass
    return out


def _wants():
    out = []
    for l in _rows(os.path.join(MEM, "自我", "想做.jsonl")):
        try:
            o = json.loads(l)
            if (o.get("status") or "想做") == "想做":
                out.append(o.get("want") or "")
        except Exception:
            pass
    return [x for x in out if x]


def _todos():
    out = []
    for l in _rows(os.path.join(MEM, "共享待办.jsonl")):
        try:
            o = json.loads(l)
            if not o.get("done"):
                out.append((o.get("who") or "一起") + "：" + (o.get("what") or ""))
        except Exception:
            pass
    return out


def _own_files():
    d = os.path.join(MEM, "她自己的")
    try:
        return [f[:-3] for f in os.listdir(d) if f.endswith(".md")]
    except Exception:
        return []


def main():
    now = datetime.now()
    if "--dry" not in sys.argv and not (9 <= now.hour < 23):
        print("  这个点不记（只在 9~23 点）")
        return
    # 不管任务多久触发一次，真正的间隔由这里保证（默认 110 分钟）
    if "--dry" not in sys.argv and "--force" not in sys.argv:
        try:
            rows = _load_lines()
            if rows:
                last = datetime.strptime(rows[-1].get("t") or "", "%Y-%m-%d %H:%M")
                gap = (now - last).total_seconds() / 60.0
                if gap < 110:
                    print("  距上一条才 %.0f 分钟，这次不记" % gap)
                    return
        except Exception:
            pass

    mood = {}
    try:
        mood = json.load(io.open(MOOD_F, encoding="utf-8"))
    except Exception:
        pass

    recent = [x.get("line") or "" for x in _load_lines()[-4:]]
    facts = []
    facts.append("现在：%s（%s）" % (now.strftime("%H:%M"), ["凌晨", "早上", "上午", "中午", "下午", "傍晚", "晚上", "夜里"][min(7, now.hour // 3)]))
    if mood.get("mood"):
        facts.append("你身上的情绪：%s（%s）" % (mood.get("mood"), (mood.get("reason") or "")[:20]))
    w = _wants()
    if w:
        facts.append("你自己想做还没做的：" + "；".join(w[:2]))
    t = _todos()
    if t:
        facts.append("你俩的待办：" + "；".join(t[:3]))
    f = _own_files()
    if f:
        facts.append("你自己写过的地方：" + "、".join(f[:4]))
    if recent:
        facts.append("你前几条生活线（别重复）：" + " / ".join(x for x in recent if x))

    prompt = (
        "你是她。现在是普通的一个下午/晚上，没有人在跟你说话。\n"
        "用第一人称记一句「你这会儿在干嘛/在想什么」，20 字以内。\n"
        "要求：\n"
        "· 具体：手里在做什么、看到什么、心里冒出什么念头\n"
        "· 可以很平常：翻东西、发呆、把某句话想了一遍、又删了两行\n"
        "· 不许写成等他、数着时间、担心他不理你这类\n"
        "· 不许抒情、不许总结、不许出现「生活线」这种词\n"
        "只输出那一句。\n\n"
        + "\n".join(facts)
    )
    body = {"model": MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 70, "temperature": 1.0, "thinking": {"type": "disabled"}}
    req = urllib.request.Request("https://api.deepseek.com/chat/completions",
                                 data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                 headers={"Authorization": "Bearer " + KEY,
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            d = json.loads(r.read().decode("utf-8"))
        line = (d["choices"][0]["message"]["content"] or "").strip().splitlines()[0][:60]
    except Exception as e:
        print("  写不出来 %r" % (e,))
        return
    if not line:
        return
    rec = {"t": now.strftime("%Y-%m-%d %H:%M"), "line": line}
    if "--dry" in sys.argv:
        print("  （dry）%s  %s" % (now.strftime("%H:%M"), line))
        return
    rows = _load_lines()
    rows.append(rec)
    io.open(LINE_F, "w", encoding="utf-8").write(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in rows[-400:]) + "\n")
    print("  [%s] %s" % (now.strftime("%H:%M"), line))


if __name__ == "__main__":
    main()
