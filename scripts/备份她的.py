# 开源版：路径与名字都从这里取，别写死
import os as _os
MEM_DIR = _os.environ.get("JN_MEM", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data"))
BASE_DIR = _os.environ.get("JN_BASE", _os.path.dirname(_os.path.abspath(__file__)))
# -*- coding: utf-8 -*-
"""每天给她自己的东西存一份（她写的东西、自省、人格卡）

跑法：python 备份她的.py
存到：<JN_BACKUP>/每日/YYYY-MM-DD/（默认 JN_BACKUP = <JN_BASE>/备份）
只留最近 14 天。
"""
import io
import os
import shutil
from datetime import datetime, timedelta

try:
    import guard as _g
    _g.exit_if_gaming()
except SystemExit:
    raise
except Exception:
    pass

SRC = MEM_DIR
DEST_ROOT = os.path.join(
    os.environ.get("JN_BACKUP", os.path.join(BASE_DIR, "备份")), "每日"
)
KEEP_DAYS = 14

ITEMS = [
    (os.path.join(SRC, "她自己的"), "她自己的"),
    (os.path.join(SRC, "自我"), "自我"),
    (os.path.join(SRC, "生活线.jsonl"), "生活线.jsonl"),
    (os.path.join(SRC, "心结.jsonl"), "心结.jsonl"),
    (os.path.join(SRC, "共享待办.jsonl"), "共享待办.jsonl"),
    (os.path.join(SRC, "重要.txt"), "重要.txt"),
    (os.path.join(SRC, "记忆.txt"), "记忆.txt"),
    (os.environ.get("JN_PERSONA", os.path.join(BASE_DIR, "persona_example.md")), "人格卡.md"),
]


def main():
    day = datetime.now().strftime("%Y-%m-%d")
    dst = os.path.join(DEST_ROOT, day)
    os.makedirs(dst, exist_ok=True)
    n = 0
    for src, name in ITEMS:
        try:
            if os.path.isdir(src):
                target = os.path.join(dst, name)
                if os.path.isdir(target):
                    shutil.rmtree(target)
                shutil.copytree(src, target)
                n += 1
            elif os.path.isfile(src):
                shutil.copy2(src, os.path.join(dst, name))
                n += 1
        except Exception as e:
            print("  跳过 %s：%r" % (name, e))
    size = 0
    for root, _, files in os.walk(dst):
        for f in files:
            try:
                size += os.path.getsize(os.path.join(root, f))
            except Exception:
                pass
    print("  备份完成：%s（%d 项，%.1f MB）" % (dst, n, size / 1048576.0))

    try:
        cutoff = datetime.now() - timedelta(days=KEEP_DAYS)
        for d in os.listdir(DEST_ROOT):
            p = os.path.join(DEST_ROOT, d)
            if os.path.isdir(p) and d < cutoff.strftime("%Y-%m-%d"):
                shutil.rmtree(p, ignore_errors=True)
                print("  清掉旧备份：%s" % d)
    except Exception:
        pass


if __name__ == "__main__":
    main()
