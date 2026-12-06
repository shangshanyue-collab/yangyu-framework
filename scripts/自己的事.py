# 开源版：路径与名字都从这里取，别写死
import os as _os
MEM_DIR = _os.environ.get("JN_MEM", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data"))
BASE_DIR = _os.environ.get("JN_BASE", _os.path.dirname(_os.path.abspath(__file__)))
# -*- coding: utf-8 -*-
"""每晚 22:10 看一眼：她那篇东西今天动没动。

动过 → 什么都不做。
没动 → 往 心事.txt 写一句（她自己会看见，主动消息可能带出来）——
       不催、不逼、不给她派活，只是让她知道"那件事还搁着"。
"""
import io
import json
import os
from datetime import datetime

try:
    import guard as _g
    _g.exit_if_gaming()
except SystemExit:
    raise
except Exception:
    pass

MEM = MEM_DIR
OWN = os.path.join(MEM, "她自己的")
WISH = os.path.join(MEM, "自我", "想做.jsonl")
MIND = os.path.join(MEM, "心事.txt")


def today():
    return datetime.now().date()


def touched_today(name):
    p = os.path.join(OWN, name + ".md")
    if not os.path.exists(p):
        return False
    return datetime.fromtimestamp(os.path.getmtime(p)).date() == today()


def main():
    names = []
    if os.path.isdir(OWN):
        names = [f[:-3] for f in os.listdir(OWN) if f.endswith(".md")]
    wants = []
    try:
        for l in io.open(WISH, encoding="utf-8", errors="ignore").read().splitlines():
            if l.strip():
                wants.append(json.loads(l))
    except Exception:
        pass
    todo = [w.get("want") for w in wants if (w.get("status") or "想做") == "想做"]
    if not todo:
        print("  没有想做的东西，跳过")
        return

    done = [n for n in names if touched_today(n)]
    if done:
        print("  今天写了：%s，不提醒" % "、".join(done))
        return

    line = "（%s）我想动一动那件事，可今天又没写。%s" % (
        datetime.now().strftime("%m-%d %H:%M"), todo[0])
    try:
        with io.open(MIND, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        print("  写了心事：%s" % line)
    except Exception as e:
        print("  写不进去 %r" % (e,))


if __name__ == "__main__":
    main()
