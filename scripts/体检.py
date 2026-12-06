# 开源版：路径与名字都从这里取，别写死
import os as _os
MEM_DIR = _os.environ.get("JN_MEM", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data"))
BASE_DIR = _os.environ.get("JN_BASE", _os.path.dirname(_os.path.abspath(__file__)))
# -*- coding: utf-8 -*-
"""她体检 doctor：逐条自检，出报告，标出该修的地方。

跑法：python 体检.py            # 打一份报告到屏幕 + <JN_MEM>/体检报告.md
      python 体检.py --quiet    # 只写文件（给定时任务用）

检查项：
  1. 服务端口        AstrBot / SnowLuma / 语音桥 / 嵌入 / 视频 / ComfyUI / 我的窗口
  2. 插件与异常      日志里最近有没有 Traceback / 插件加载失败
  3. 记忆完整性      条数、日期覆盖率、向量覆盖、僵尸向量、僵尸权重
  4. 检索可用性      真发一次 embed，确认 512 维返回
  5. 提示词体积      四个通道各多少字
  6. 人格卡          行数/字数、有没有自动附录
  7. 定时任务        记忆体检 / 语气词基线 / 自我复盘
"""
import glob
import io
import json
import os
import re
import socket
import subprocess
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

BASE = BASE_DIR
MEM = MEM_DIR
PLUG = os.path.join(BASE, r"astrbot\data\plugins")
REPORT = os.path.join(MEM, "体检报告.md")

OK, WARN, BAD = "✅", "⚠️", "❌"
rows = []
problems = []


def add(level, name, detail):
    rows.append((level, name, detail))
    if level == BAD:
        problems.append("%s：%s" % (name, detail))
    elif level == WARN:
        problems.append("（小）%s：%s" % (name, detail))


def lines(p):
    try:
        return [x.strip() for x in io.open(p, encoding="utf-8", errors="ignore").read().splitlines() if x.strip()]
    except Exception:
        return []


def pnorm(t):
    return re.sub(r"[^\u4e00-\u9fa5a-zA-Z0-9]", "", t or "")


def port_up(port):
    s = socket.socket()
    s.settimeout(0.6)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def check_services():
    want = [
        (6185, "AstrBot", True),
        (3000, "SnowLuma（QQ）", True),
        (8000, "语音桥 bridge", True),
        (8100, "嵌入服务", True),
        (8800, "视频通话", False),
        (8188, "ComfyUI（画图，按需）", False),
        (8124, "黑色欧金金窗口", False),
    ]
    detail = []
    for port, name, must in want:
        up = port_up(port)
        if up:
            detail.append("%s %s" % (name, OK))
        elif must:
            detail.append("%s %s（该开没开）" % (name, BAD))
        else:
            detail.append("%s %s（按需，没开正常）" % (name, "·"))
    bad = [d for d in detail if BAD in d]
    add(BAD if bad else OK, "服务端口", "｜".join(detail))


def check_logs():
    logs = sorted(glob.glob(os.path.join(BASE, r"astrbot\data\logs\*.log")), key=os.path.getmtime, reverse=True)
    if not logs:
        return add(WARN, "插件异常", "没有日志文件")
    text = ""
    try:
        with io.open(logs[0], encoding="utf-8", errors="ignore") as f:
            text = f.read()[-400000:]
    except Exception:
        return add(WARN, "插件异常", "日志读不出来")
    # 启动/关闭时的噪音（taskkill 打断 AstrBot 自己的 CLI 启动）不算插件故障
    blocks = re.split(r"(?=Traceback \(most recent call last\))", text)
    real = []
    for b in blocks:
        if not b.startswith("Traceback"):
            continue
        if "astrbot.exe" in b[:600] and "click" in b[:2000]:
            continue      # 启动器被打断
        if "KeyboardInterrupt" in b or "CancelledError" in b:
            continue
        real.append(b)
    tb = len(real)
    err = len(re.findall(r"\[ERRO\]", text))
    if tb or err > 20:
        add(BAD, "插件异常", "最近日志里 Traceback %d 次 / ERRO %d 条" % (tb, err))
    elif err:
        add(WARN, "插件异常", "ERRO %d 条（无 Traceback）" % err)
    else:
        add(OK, "插件异常", "没有 Traceback")


def check_memory():
    imp = lines(os.path.join(MEM, "重要.txt"))
    cas = lines(os.path.join(MEM, "记忆.txt"))
    arc = lines(os.path.join(MEM, "归档.txt"))
    try:
        vec = json.load(io.open(os.path.join(MEM, "记忆向量.json"), encoding="utf-8"))
    except Exception:
        vec = {}
    try:
        w = json.load(io.open(os.path.join(MEM, "记忆权重.json"), encoding="utf-8"))
    except Exception:
        w = {}

    def dated(arr):
        return sum(1 for x in arr if re.search(r"\d{1,2}月\d{1,2}日", x))

    live = set(pnorm(x) for x in imp + cas + arc)
    live.discard("")
    vz = [k for k in vec if pnorm(k) not in live]
    wz = [k for k in w if pnorm(k) not in live]
    arc_cov = sum(1 for x in arc if pnorm(x) in vec)

    detail = ("重要 %d（带日期 %d）｜零散 %d（带日期 %d）｜归档 %d（有向量 %d）｜向量 %d｜权重 %d"
              % (len(imp), dated(imp), len(cas), dated(cas), len(arc), arc_cov, len(vec), len(w)))
    level = OK
    if len(imp) == 0 or len(cas) == 0:
        level = BAD
    if arc and arc_cov < len(arc) * 0.8:
        level = WARN
    if len(vz) > 40 or len(wz) > 200:
        level = WARN
    if level != OK:
        detail += "（僵尸向量 %d / 僵尸权重 %d，跑一次清理）" % (len(vz), len(wz))
    add(level, "记忆完整性", detail)

    # 日期覆盖是"她会不会把昨天当今天"的关键
    cov = (dated(imp) + dated(cas)) / max(1, len(imp) + len(cas))
    if cov < 0.5:
        add(WARN, "记忆日期覆盖", "只有 %.0f%% 的条目带日期（新写的会带；旧的没日期就会分不清今天/昨天）" % (cov * 100))
    else:
        add(OK, "记忆日期覆盖", "%.0f%%" % (cov * 100))


def check_embed():
    try:
        body = json.dumps({"texts": ["体检"], "query": True}).encode("utf-8")
        req = urllib.request.Request("http://127.0.0.1:8100/embed", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read().decode("utf-8"))
        v = (d.get("vectors") or [[0]])[0]
        add(OK if len(v) == 512 else WARN, "检索可用性", "embed 返回 %d 维" % len(v))
    except Exception as e:
        add(BAD, "检索可用性", "embed 不通：%r" % (str(e)[:80],))


def check_prompt():
    try:
        sys.path.insert(0, BASE)
        import jingniang_shared as S
        sizes = []
        for ch in ("qq", "douyin", "video"):
            sizes.append("%s %d 字" % (ch, len(S.build(ch, "体检一下"))))
        total = max(len(S.build(ch, "体检一下")) for ch in ("qq", "douyin", "video"))
        add(OK if total < 12000 else WARN, "提示词体积", "｜".join(sizes))
    except Exception as e:
        add(WARN, "提示词体积", "拼不出来：%r" % (str(e)[:80],))


def check_persona():
    p = os.path.join(BASE, "persona_jingniang.md")
    try:
        t = io.open(p, encoding="utf-8").read()
    except Exception:
        return add(BAD, "人格卡", "读不到")
    n = len(t.splitlines())
    auto = "她最近的样子（自动记录" in t
    add(OK if 20 <= n <= 60 else WARN, "人格卡", "%d 行 / %d 字%s" % (
        n, len(t), "（含自动附录）" if auto else ""))


def check_tasks():
    try:
        ps = ("Get-ScheduledTask | Where-Object { $_.TaskName -like '*鲸*' } | "
              "ForEach-Object { $_.TaskName }")
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                           capture_output=True, text=True, encoding="utf-8",
                               creationflags=0x08000000,   # 不弹黑框
                           errors="ignore", timeout=40)
        out = r.stdout or ""
    except Exception:
        return add(WARN, "定时任务", "查不了")
    want = ["她记忆体检", "她语气词基线", "她自我复盘"]
    have = [w for w in want if w in out]
    add(OK if len(have) == len(want) else WARN, "定时任务",
        "有：" + "、".join(have) if have else "一个都没有")


def main():
    check_services()
    check_logs()
    check_memory()
    check_embed()
    check_prompt()
    check_persona()
    check_tasks()

    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    out = ["# 她体检报告 · %s" % now, ""]
    out.append("| | 项目 | 情况 |")
    out.append("|---|---|---|")
    for level, name, detail in rows:
        out.append("| %s | %s | %s |" % (level, name, detail))
    out.append("")
    if problems:
        out.append("## 该处理的")
        for p in problems:
            out.append("- " + p)
    else:
        out.append("## 该处理的\n- 没有。")
    text = "\n".join(out)

    try:
        io.open(REPORT, "w", encoding="utf-8").write(text)
    except Exception:
        pass
    if "--quiet" not in sys.argv:
        print(text)
    print("\n（报告已写到 %s）" % REPORT)


if __name__ == "__main__":
    main()
