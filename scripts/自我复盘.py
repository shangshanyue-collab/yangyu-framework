# 开源版：路径与名字都从这里取，别写死
import os as _os
MEM_DIR = _os.environ.get("JN_MEM", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data"))
BASE_DIR = _os.environ.get("JN_BASE", _os.path.dirname(_os.path.abspath(__file__)))
# -*- coding: utf-8 -*-
"""她的人格自调整：每天复盘 + 每周写回（只写"她最近的口气"，不动规则）

跑法：
  python 自我复盘.py           # 每天：从今天的真实对话里抽 3 条"她今天的样子"
  python 自我复盘.py --week    # 每周：汇总一周，写进人格卡附录（最多 6 条，滚动）

设计上的底线：
  · 只写人格卡末尾的【她最近的样子】附录，**不碰身份区和规矩**
  · 每次改卡前备份成 .bak_auto_时间戳，并把 diff 记进 自我\\改动记录.jsonl
  · 抽不出东西就写"没有"，不硬凑（她的自省插件也是这条规矩）
"""
import io
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta

try:
    import guard as _g
    _g.exit_if_gaming()
except SystemExit:
    raise
except Exception:
    pass

BASE = BASE_DIR
MEM = MEM_DIR
PERSONA = os.path.join(BASE, "persona_jingniang.md")
SELF_DIR = os.path.join(MEM, "自我")
DAILY = os.path.join(SELF_DIR, "复盘.jsonl")
CHANGELOG = os.path.join(SELF_DIR, "改动记录.jsonl")
KEY = os.environ.get("DEEPSEEK_KEY", "REDACTED_DEEPSEEK_KEY")
MODEL = "deepseek-flash"
APPENDIX = "## 她最近的样子（自动记录 · 可删）"

PROMPT_DAY = (
    "下面是她（一个 AI 陪伴角色）今天真实说过的话。\n"
    "请只根据这些话，抽出**她今天表现出来的样子**，最多 3 条：\n"
    "· 新的口头说法、说话习惯（她实际用过的词，不要你想象）\n"
    "· 对某件事的新偏好/新态度\n"
    "· 明显的情绪变化或反常\n"
    "每条一行，14 字以内，用第三人称写（「她…」），**不要编**。\n"
    "如果没有值得记的，只回一个字：无"
)

PROMPT_WEEK = (
    "下面是她这一周的复盘记录。请把**重复出现 2 次以上、或明显是长期倾向**的，"
    "合并成最多 4 条，每条 16 字以内，第三人称（「她…」）。\n"
    "只写她的口吻/习惯/倾向，不要写事件经过。\n"
    "如果都不够格，只回一个字：无"
)


def _lines(p):
    try:
        return [x.strip() for x in io.open(p, encoding="utf-8", errors="ignore").read().splitlines() if x.strip()]
    except Exception:
        return []


def today_lines():
    """今天她在各通道说过的话。"""
    out = []
    day = datetime.now().strftime("%m-%d")
    for l in _lines(os.path.join(MEM, "共享_私聊.txt")):
        m = re.match(r"\[(\d\d-\d\d) [^\]]+\] 我: (.*)", l)
        if m and m.group(1) == day and "（" not in m.group(2)[:2]:
            out.append(m.group(2))
    try:
        for l in _lines(os.path.join(MEM, "live2d对话.jsonl")):
            o = json.loads(l)
            if (o.get("t") or "")[:5] == day:
                t = (o.get("me") or "").strip()
                if t and "（" not in t[:2]:
                    out.append(t)
    except Exception:
        pass
    return out[-80:]


def llm(prompt, text, max_tokens=200):
    body = {
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt + "\n\n===== 记录 =====\n" + text}],
        "max_tokens": max_tokens,
        "temperature": 0.3,
        "thinking": {"type": "disabled"},
    }
    req = urllib.request.Request(
        "https://api.deepseek.com/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=180) as r:
        d = json.loads(r.read().decode("utf-8"))
    return (d["choices"][0]["message"]["content"] or "").strip()


def do_day():
    os.makedirs(SELF_DIR, exist_ok=True)
    lines = today_lines()
    print("  今天她说了 %d 句" % len(lines))
    if len(lines) < 8:
        print("  太少，今天不记（不硬凑）")
        return
    out = llm(PROMPT_DAY, "\n".join("- " + x for x in lines))
    if not out or out.strip() == "无":
        print("  抽不出东西（无）")
        return
    rec = {"t": datetime.now().strftime("%Y-%m-%d %H:%M"), "n": len(lines), "items": out}
    with io.open(DAILY, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print("  记下了：\n" + "\n".join("   · " + x for x in out.splitlines()[:4]))


def _week_records():
    cut = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
    out = []
    for l in _lines(DAILY):
        try:
            o = json.loads(l)
        except Exception:
            continue
        if (o.get("t") or "")[:10] >= cut:
            out.append(o.get("items") or "")
    return out


def do_week():
    os.makedirs(SELF_DIR, exist_ok=True)
    recs = _week_records()
    print("  这一周有 %d 天复盘" % len(recs))
    if len(recs) < 2:
        print("  天数太少，不写回")
        return
    out = llm(PROMPT_WEEK, "\n".join(recs))
    if not out or out.strip() == "无":
        print("  不够格（无）")
        return
    items = [re.sub(r"^[-\d.、\s]+", "", x).strip() for x in out.splitlines() if x.strip()][:4]
    items = [x for x in items if x and x != "无"]
    if not items:
        return

    # 读卡，找附录
    try:
        card = io.open(PERSONA, encoding="utf-8").read()
    except Exception as e:
        print("  读不到人格卡：%r" % (e,))
        return

    # 备份
    bak = PERSONA + ".bak_auto_" + datetime.now().strftime("%Y%m%d_%H%M%S")
    io.open(bak, "w", encoding="utf-8").write(card)

    if APPENDIX in card:
        head, tail = card.split(APPENDIX, 1)
        old_items = [x.strip("- ").strip() for x in tail.splitlines() if x.strip().startswith("- ")]
        merged = (old_items + items)
        # 去重 + 只留最近 6 条
        seen, keep = set(), []
        for x in merged:
            if x not in seen:
                seen.add(x)
                keep.append(x)
        keep = keep[-6:]
        new_tail = "\n\n" + "\n".join("- " + x for x in keep) + "\n"
        new_card = head + APPENDIX + new_tail
    else:
        new_card = card.rstrip() + "\n\n" + APPENDIX + "\n\n" + "\n".join("- " + x for x in items) + "\n"

    io.open(PERSONA, "w", encoding="utf-8").write(new_card)
    rec = {"t": datetime.now().strftime("%Y-%m-%d %H:%M"), "added": items, "backup": os.path.basename(bak)}
    with io.open(CHANGELOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print("  写进人格卡附录：\n" + "\n".join("   · " + x for x in items))
    print("  备份：%s" % os.path.basename(bak))
    print("  ⚠ 数据库里那份要同步：python .write_jingniang.py")


if __name__ == "__main__":
    if "--week" in sys.argv:
        do_week()
    else:
        do_day()
