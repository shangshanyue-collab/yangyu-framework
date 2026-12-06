# -*- coding: utf-8 -*-
"""打游戏的时候别来打扰（定时任务统一走这里）

判断"他在打游戏"：
  ① 前台窗口是全屏（盖满整个屏幕）—— 绝大多数全屏游戏都这样
  ② 或者前台进程名在黑名单里（列表 / 电竞类）
只在游戏里才跳过；桌面、浏览器看视频都不算（窗口不是全屏）。

用法（脚本最上面）：
    try:
        import guard; guard.exit_if_gaming()
    except SystemExit:
        raise
    except Exception:
        pass
"""
import os
import sys

GAME_NAMES = {
    "cod", "codmw", "codhq", "modernwarfare", "blackops",
    "cs2", "csgo", "valorant", "league of legends", "leagueclient", "dota2",
    "overwatch", "apex_legends", "r5apex", "pubg", "tslgame",
    "gta5", "gtav", "rdr2", "eldenring", "sekiro",
    "genshinimpact", "yuanshen", "starrail", "bh3",
    "warthunder", "worldoftanks", "wows", "nba2k", "fifa", "fc24", "fc25",
    "deltaforce", "escapefromtarkov", "eft", "hunt", "phasmophobia",
}


def _foreground():
    """(进程名小写, 是否全屏)"""
    try:
        import ctypes
        import ctypes.wintypes as wt
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return "", False
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        # 进程名
        name = ""
        try:
            import subprocess
            r = subprocess.run(["powershell", "-NoProfile", "-Command",
                                "(Get-Process -Id %d -ErrorAction SilentlyContinue).ProcessName" % pid.value],
                               capture_output=True, timeout=8,
                                   creationflags=0x08000000,   # 不弹黑框
                               )
            name = r.stdout.decode("utf-8", "ignore").strip().lower()
        except Exception:
            name = ""
        # 窗口是否盖满屏幕
        rect = wt.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        sw = user32.GetSystemMetrics(0)
        sh = user32.GetSystemMetrics(1)
        w = rect.right - rect.left
        h = rect.bottom - rect.top
        full = (w >= sw - 8) and (h >= sh - 8)
        # 主屏以外的全屏（多显示器）也算
        if not full and (w >= sw * 0.95) and (h >= sh * 0.95):
            full = True
        return name, full
    except Exception:
        return "", False


def is_gaming():
    name, full = _foreground()
    if name and any(g in name or name in g for g in GAME_NAMES):
        return True, name
    if full:
        return True, name or "全屏程序"
    return False, name


def exit_if_gaming(verbose=True):
    gaming, who = is_gaming()
    if gaming:
        if verbose:
            print("  [guard] 他在游戏里（%s），这次跳过" % who, flush=True)
        try:
            sys.stdout.flush()
        except Exception:
            pass
        sys.exit(0)
    return False


if __name__ == "__main__":
    print(is_gaming())
