# 开源版：路径与名字都从这里取，别写死
import os as _os
MEM_DIR = _os.environ.get("JN_MEM", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data"))
BASE_DIR = _os.environ.get("JN_BASE", _os.path.dirname(_os.path.abspath(__file__)))
# -*- coding: utf-8 -*-
"""每天提醒你看提议箱（只有真有待定的时候才弹，不烦人）

跑法：python 提醒提议.py            # 有待定 → 托盘气泡提醒；没有 → 什么都不做
      python 提醒提议.py --force    # 不管有没有都弹（测试用）
"""
import io
import json
import os
import sys
from datetime import datetime

try:
    import guard as _g
    _g.exit_if_gaming()
except SystemExit:
    raise
except Exception:
    pass

MEM = MEM_DIR
SELF_DIR = os.path.join(MEM, "自我")
BOX = os.path.join(SELF_DIR, "提议箱.jsonl")
LOG = os.path.join(SELF_DIR, "提醒记录.jsonl")
BAT = os.path.join(BASE_DIR, "看提议.bat")


def _lines(p):
    try:
        return [x.strip() for x in io.open(p, encoding="utf-8", errors="ignore").read().splitlines() if x.strip()]
    except Exception:
        return []


def pending_items():
    out = []
    for l in _lines(BOX):
        try:
            o = json.loads(l)
        except Exception:
            continue
        if (o.get("status") or "待定") == "待定":
            out.append(o)
    return out


def days_since(t):
    try:
        d = datetime.strptime((t or "")[:16], "%Y-%m-%d %H:%M")
        return (datetime.now() - d).days
    except Exception:
        return 0


def toast(title, text):
    """Windows 托盘气泡（不装任何东西）。"""
    ps = r'''
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$n = New-Object System.Windows.Forms.NotifyIcon
$n.Icon = [System.Drawing.SystemIcons]::Information
$n.BalloonTipTitle = "%s"
$n.BalloonTipText  = "%s"
$n.Visible = $true
$n.ShowBalloonTip(15000)
Start-Sleep -Seconds 16
$n.Dispose()
''' % (title.replace('"', "'"), text.replace('"', "'"))
    import subprocess
    try:
        subprocess.run(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                       timeout=40, capture_output=True,
                           creationflags=0x08000000,   # 不弹黑框
                       )
        return True
    except Exception:
        return False


def main():
    os.makedirs(SELF_DIR, exist_ok=True)
    items = pending_items()
    if not items and "--force" not in sys.argv:
        return
    n = len(items)
    oldest = min((days_since(x.get("t")) for x in items), default=0)
    if n == 0:
        toast("她提的事", "（测试）没有待定的提议。")
        return
    head = "她提了 %d 件事等你看" % n
    if oldest >= 3:
        head += "（最老的一条压了 %d 天）" % oldest
    text = "第一条：%s\n双击桌面「看提议」→ 把 [待定] 改成 [给] 或 [不给]" % (items[0].get("want") or "")
    ok = toast(head, text)
    try:
        with io.open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": datetime.now().strftime("%Y-%m-%d %H:%M"),
                                "n": n, "oldest_days": oldest, "toast": ok}, ensure_ascii=False) + "\n")
    except Exception:
        pass
    print("  提醒：%s（%d 条待定，最老 %d 天，气泡 %s）" % (head, n, oldest, "弹了" if ok else "没弹成"))


if __name__ == "__main__":
    main()
