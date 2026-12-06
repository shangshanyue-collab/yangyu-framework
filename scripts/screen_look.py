# -*- coding: utf-8 -*-
"""共用：抓一眼越越的屏幕 → 一句话描述（给"偷看"和"她问你在干嘛"共用）

· 截图只在内存里过，不落盘
· 明确要求视觉模型"不要复述屏幕上的文字"
· 锁屏时返回空（不偷看锁屏）
"""
import base64
import os
import json
import urllib.request

KEY = os.environ.get("DEEPSEEK_KEY", "REDACTED_DEEPSEEK_KEY")
MODEL = "deepseek-flash"

PROMPT = (
    "这是他电脑的屏幕截图。请用 1~2 句中文说明**他这会儿在干什么**"
    "（在用什么软件、大致在做什么事），像旁观者随口说一句。"
    "不要逐字复述屏幕上的文字，不要念聊天内容、密码、文件名。"
)


def locked():
    """桌面锁着就别看（看了也只是锁屏）。"""
    try:
        import ctypes
        user32 = ctypes.windll.user32
        h = user32.OpenInputDesktop(0, False, 0x0100)
        if not h:
            return True
        user32.CloseDesktop(h)
        return False
    except Exception:
        return False


def grab_b64(max_w=1280, quality=72):
    try:
        from PIL import ImageGrab
    except Exception:
        return ""
    try:
        im = ImageGrab.grab()
        if im.width > max_w:
            im = im.resize((max_w, int(im.height * max_w / im.width)))
        import io as _io
        buf = _io.BytesIO()
        im.save(buf, "JPEG", quality=quality)
        return base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return ""


def describe(question=""):
    if locked():
        return ""
    b64 = grab_b64()
    if not b64:
        return ""
    payload = {
        "model": MODEL,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": PROMPT + (("\n（他问：" + question + "）") if question else "")},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
        ]}],
        "max_tokens": 200,
        "temperature": 0.4,
        "thinking": {"type": "disabled"},
    }
    try:
        req = urllib.request.Request(
            "https://api.deepseek.com/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=90) as r:
            d = json.loads(r.read().decode("utf-8"))
        return (d["choices"][0]["message"]["content"] or "").strip()
    except Exception:
        return ""




def idle_sec():
    """他多久没动鼠标键盘了（秒）。失败返回 -1。"""
    try:
        import ctypes

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

        li = LASTINPUTINFO()
        li.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
            return -1
        ms = ctypes.windll.kernel32.GetTickCount() - li.dwTime
        return max(0, int(ms / 1000))
    except Exception:
        return -1


def idle_text():
    """人话版：正在用 / 3 分钟没动 / 多半睡过去了。"""
    s = idle_sec()
    if s < 0:
        return ""
    if s < 60:
        return "正在用"
    if s < 300:
        return "%d 分钟没动鼠标键盘" % (s // 60)
    if s < 900:
        return "%d 分钟没动，可能在看东西" % (s // 60)
    if s < 3600:
        return "%d 分钟没动，多半人不在" % (s // 60)
    return "很久没动了（%d 小时）" % (s // 3600)





def foreground_process():
    """前台进程名（只要名字，不要标题）。"""
    try:
        import ctypes
        import ctypes.wintypes as wt
        import subprocess
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        if not hwnd:
            return ""
        pid = wt.DWORD()
        ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "(Get-Process -Id %d -ErrorAction SilentlyContinue).ProcessName" % pid.value],
            capture_output=True, timeout=10,
                creationflags=0x08000000,   # 不弹黑框
            )
        return r.stdout.decode("utf-8", "ignore").strip()
    except Exception:
        return ""


if __name__ == "__main__":
    print(describe("我在干嘛"))
