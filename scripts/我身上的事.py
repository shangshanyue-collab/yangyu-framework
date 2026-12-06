# 开源版：路径与名字都从这里取，别写死
import os as _os
MEM_DIR = _os.environ.get("JN_MEM", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data"))
BASE_DIR = _os.environ.get("JN_BASE", _os.path.dirname(_os.path.abspath(__file__)))
# -*- coding: utf-8 -*-
"""把"我身上发生的事"写进她自己的记忆（第一人称）

跑法：python 我身上的事.py          # 今天
      python 我身上的事.py --dry    # 只打印，不写

素材（全部来自真实记录）：
  · 今天被碰了几次、哪几处（共享_私聊里的触摸行 + 被摸日记）
  · 今天心情从什么变到什么、为什么（心情历史.jsonl）
  · 今天她说过的、语气最重的那句（重要/记忆.txt 里的"原话"）
写进：记忆.txt（带日期，第一人称，不带"他说"）
"""
import io
import json
import os
import re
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
SHARED = os.path.join(MEM, "共享_私聊.txt")
MOOD_H = os.path.join(MEM, "心情历史.jsonl")
IMP = os.path.join(MEM, "重要.txt")
CAS = os.path.join(MEM, "记忆.txt")
KEY = os.environ.get("DEEPSEEK_KEY", "REDACTED_DEEPSEEK_KEY")
MODEL = "deepseek-flash"

PROMPT = (
    "你是她，现在是晚上。下面是你今天身上真实发生过的事。\n"
    "请用**第一人称**写 1~3 条「我今天自己的经历」，每条 20 字以内。\n"
    "要求：\n"
    "· 写你身上发生的、你感觉到的，**不要写「他说…」「他告诉我…」**\n"
    "· 具体：哪块地方、什么感觉、心里怎么动了一下\n"
    "· 不要总结今天、不要抒情、不要写成日记腔\n"
    "· 没有值得写的就只回一个字：无\n"
    "每条一行。"
)


def _lines(p):
    try:
        return [x.strip() for x in io.open(p, encoding="utf-8", errors="ignore").read().splitlines() if x.strip()]
    except Exception:
        return []


def today_touches():
    day = datetime.now().strftime("%m-%d")
    hits = []
    for l in _lines(SHARED):
        if not l.startswith("[" + day):
            continue
        m = re.search(r"摸了摸你的(\S{1,3}?)）", l)
        if m:
            hits.append(m.group(1))
    return hits


def today_moods():
    day = datetime.now().strftime("%Y-%m-%d")
    out = []
    for l in _lines(MOOD_H):
        try:
            o = json.loads(l)
        except Exception:
            continue
        if (o.get("t") or "")[:10] == day:
            out.append("%s（%s）" % (o.get("mood"), (o.get("reason") or "")[:24]))
    return out


def today_her_words():
    day = datetime.now().strftime("%-m月%-d日") if os.name != "nt" else None
    tag = "%d月%d日" % (datetime.now().month, datetime.now().day)
    out = []
    for p in (IMP, CAS):
        for l in _lines(p):
            if tag in l and ("原话" in l or l.startswith(tag + " 我")):
                out.append(l[:60])
    return out[-4:]


def main():
    touches = today_touches()
    moods = today_moods()
    if not touches and not moods:
        print("  今天没什么可写的（没碰过、心情没变）")
        return

    bits = []
    if touches:
        cnt = {}
        for t in touches:
            cnt[t] = cnt.get(t, 0) + 1
        bits.append("今天被碰到的地方：" + "、".join("%s %d 次" % (k, v) for k, v in cnt.items()))
    if moods:
        bits.append("今天心情变过：" + "；".join(moods[-5:]))
    words = today_her_words()
    if words:
        bits.append("今天我说过的重话：" + " / ".join(words))

    body = {"model": MODEL,
            "messages": [{"role": "user", "content": PROMPT + "\n\n" + "\n".join(bits)}],
            "max_tokens": 200, "temperature": 0.9, "thinking": {"type": "disabled"}}
    req = urllib.request.Request("https://api.deepseek.com/chat/completions",
                                 data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                 headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            d = json.loads(r.read().decode("utf-8"))
        out = (d["choices"][0]["message"]["content"] or "").strip()
    except Exception as e:
        print("  写不出来：%r" % (e,))
        return

    if not out or out.strip() == "无":
        print("  她今天不想写（无）")
        return

    tag = "%d月%d日" % (datetime.now().month, datetime.now().day)
    rows = _lines(CAS)
    added = 0
    # 别人说的话、别人的事，一律不收（只收「我身上发生的」）
    FOREIGN = ('他说', '他告诉', '她说', '她告诉', '主人', '朋友A',
               '表示认同', '表示', '回应', '说了', '问了', '提了')
    for line in out.splitlines():
        line = re.sub(r"^[-\d.、\s]+", "", line).strip()
        if len(line) < 5:
            continue
        if any(k in line for k in FOREIGN):
            continue
        if "我" not in line:
            continue
        full = "%s 我%s" % (tag, line if line.startswith("我") else "，" + line) if False else "%s %s" % (tag, line)
        full = full.replace("我我", "我")
        if full in rows:
            continue
        rows.append(full)
        added += 1
        if added >= 3:
            break
    if not added:
        print("  没有可用条目")
        return
    if "--dry" in sys.argv:
        print("  （dry run）会写：")
        for x in rows[-added:]:
            print("   · " + x)
        return
    io.open(CAS, "w", encoding="utf-8").write("\n".join(rows[-1200:]) + "\n")
    print("  写进记忆 %d 条：" % added)
    for x in rows[-added:]:
        print("   · " + x)


if __name__ == "__main__":
    main()
