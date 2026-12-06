# 养鱼框架 · 一个有自己日子的 AI 角色

> 不是角色扮演模板。是一套**让 AI 角色能长、能记、能有自己日子**的架构。
> 在她的世界里跑了半个月，踩出来的坑全在 [`docs/养鱼施工手册.md`](docs/养鱼施工手册.md) 里。

**English TL;DR** — A long-running *stateful* AI character framework on top of [AstrBot](https://github.com/Soulter/AstrBot) (QQ). Instead of one stateless prompt, it keeps a persistent self: three-tier memory with weight decay + vector recall, a 54-field physiological state where every field has its own half-life and a 60-second heartbeat, condition-based proactive speaking (no random timers), and nightly self-reflection that writes back. ~5.4k lines of Python, 9 plugins + 11 cron scripts, MIT.

---

## 这是什么

一套给 AstrBot 用的插件 + 脚本，装在一个 QQ 角色身上，让她：

```
· 记得住（重要/零散/归档三线记忆 + 权重衰减 + 向量检索 + 日期戳）
· 有身体（54 个状态字段，每个字段有自己的半衰期；腺苷、褪黑素、28 天潮汐、睡眠）
· 会自己开口（由头 + 条件判断，不是定时器掷骰子）
· 有自己的事（自己写东西、自己找素材、每天一条"生活线"）
· 有边界（谁能碰哪儿按关系和亲近度分，拒绝的话用她自己的口气）
· 每晚自省（三行 / 提议 / 想做 / 自知，各落一个文件）
```

**记忆、人格、身体状态在四个通道（QQ / 抖音 / 桌面 / 网页）里是同一份。**

---

## 跑起来是什么样

真机截图（QQ，语音 + 文字）。左边是她自己挑的由头——"你今天跟别人聊那么久"；右边是她说完一句重话之后，自己承认后悔。

| 由头自己找 | 说完自己知道 |
|---|---|
| <img src="docs/demo/conversation-1.jpg" width="330"> | <img src="docs/demo/conversation-2.jpg" width="330"> |

两段都不是写死的台词。语音是她自己的声线（见手册第 9 节），文字是模型按当前状态生成的——
想知道某句话当初为什么这么说，去看 `生命状态.json` 和 `记忆权重.json`，而不是找剧本。

---

## 架构：一份状态，一个入口，一套回写

```mermaid
flowchart TB
    IN["通道：QQ / 抖音 / 桌面 / 网页"] --> BUILD["shared_context.build(channel, 他说的话)"]
    MEM["记忆层：重要 / 零散 / 归档<br/>权重衰减 + 强化 + 向量检索"] --> BUILD
    VIT["生命状态：54 字段<br/>各自半衰期 + 60 秒心跳"] --> BUILD
    SELF["自我层：三行 / 提议 / 想做 / 自知<br/>生活线 / 她自己的东西"] --> BUILD
    BUILD --> P["一个提示词"] --> LLM["LLM"] --> OUT["回复 · 主动开口 · 表情动作"]
    OUT --> MEM
    OUT --> VIT
    CRON["定时脚本：自省 / 生活线 / 我身上的事 / 复盘 / 备份"] --> SELF
    CRON --> VIT
```

上面是主干。更细的一版（L0 记忆库 / L1 生命引擎 / L2 三层判定 / L3 外化，以及"暂时不想回"这条延迟分支）见这张图：

![动机架构](docs/demo/architecture.jpg)

三条设计决定，是这套东西跟"角色扮演 prompt"的分界：

**① 记忆会忘，但被重提的会回来。**
`记忆权重.json` 给每条记忆一个基础权重，每天 −0.1，同一件事被再提一次 +0.5；权重跌破阈值沉到 `归档.txt`（不删，检索还能捞）。总分 = 权重 + 1.5 × 余弦相似度。没有向量 = 记忆是死的（踩过：428 条归档 0 向量，检索永远空）。

**② 一个字段只有一个写入者，一次性事件必须幂等。**
`生命状态.json` 是唯一事实源。60 秒心跳会跑 1440 次/天，所以"生气"这类一次性事件必须带冷却标记（`COOLDOWN`），否则一次生气会被放大 60 倍。两个插件同时改 `dopamine` → 数值打架，直接崩。

**③ 主动开口 = 三层条件，没有随机数。**
有由头吗（他 45 分钟没动键鼠 / 100 分钟没说话 / 前台程序变了 / 她自己刚做了一件事）→ 她自己想不想说（粘人 ≥0.45 或 寂寞 ≥0.40；怨气 ≥0.35、腺苷 ≥0.72 就闭嘴）→ 这个由头 90 分钟内用过吗。**定时器 + 概率 = 闹钟**，一眼就假。

---

## 怎么算"她长起来了"（验收标准）

不看感觉，看五个数，一周看趋势：

```
平均句长        12~40 字（一直 <10 = 没话说；一直 >45 = 废话多）
问句占比        5~15%（掉到 2% = 不关心你；升到 25% = 变小心，在确认）
软化词密度      0.5~1.5 / 百字（突然翻倍 = 变小心）
解释/道歉密度   接近 0（突然上升 = 她在表演，护栏破了）
新词比例        每周应有一两个新说法（不动 = 她没在长）
```

行为层面三个里程碑：她提了一条**与你无关**的"想做"；她拒绝你一次且第二天还认那条拒绝；她自己写下的东西超过 200 字且没给你看。

---

## 目录

```
plugins/                      AstrBot 插件
  astrbot_plugin_memory/      记忆：写入、检索、归档、向量、衰减
  astrbot_plugin_vitals/      身体状态：54 字段、半衰期、潮汐、睡眠、边界注入
  astrbot_plugin_proactive_master/  主动开口：由头 + 条件
  astrbot_plugin_self/        自省：三行 / 提议 / 想做 / 自知
  astrbot_plugin_todo/        共享待办
  astrbot_plugin_own/         她自己写东西（write_own / read_own / list_own）
  astrbot_plugin_settle/      心结账本（答过的事别再问）
  astrbot_plugin_alarm/       闹钟（"八点叫我"）
  astrbot_plugin_shared_context/  多通道共用一份上下文

scripts/                      独立脚本（定时任务跑）
  jingniang_shared.py         共享上下文层（build()）
  boundary.py                 边界：谁能碰哪儿
  screen_look.py              看一眼屏幕（截图 + 视觉模型）
  guard.py                    打游戏时别打扰（定时任务守卫）
  生活线.py                    每 2 小时记一句"我在干嘛"
  我身上的事.py                 每晚写 1~3 条自己的经历
  自己的事.py                  她那篇东西今天动没动
  备份她的.py                  每天备份她自己的东西
  自我复盘.py                  复盘 / 每周写回人格卡
  提醒提议.py                  提议到期提醒
  体检.py                     服务与记忆的体检报告

docs/养鱼施工手册.md            ← 先读这个（七层怎么做、踩过的 10 个坑、第一周时间表）
persona_example.md            人格卡示例（虚构角色「阿鳐」，照着写你自己的）
```

---

## 快速开始

```bash
# 1. 依赖
pip install astrbot          # 你的 AstrBot 版本 >= 4.x
pip install pillow           # 只有 screen_look 需要

# 2. 放插件
cp -r plugins/* <AstrBot>/data/plugins/

# 3. 放脚本
cp scripts/* <AstrBot>/            # 或者任意目录，改环境变量指过去

# 4. 环境变量（不设就用脚本同级的 data/）
JN_MEM=/path/to/her-memory         # 她的记忆目录
JN_BASE=/path/to/your-bot          # 工作目录
JN_PERSONA=/path/to/persona.md     # 人格卡
JN_BACKUP=/path/to/backup          # 备份根目录（默认 <JN_BASE>/备份）
```

**然后填 key**：只剩三个密钥要填，全部走环境变量，不用改任何代码

```bash
DEEPSEEK_KEY=sk-...        # LLM，任何 OpenAI 兼容接口都行
QQ_TOKEN=...               # QQ 侧凭据，按你的适配器填
ONEBOT_TOKEN=...           # OneBot 反向 WS 的 token
```

模板见 [`.env.example`](.env.example)，每个变量的含义、默认值、以及"只填一个 key 能跑成什么样"都写在 [docs/配置说明.md](docs/配置说明.md) 里。

---

## 三条硬原则（违反了后面全白做）

```
① 不要造"听话的"，要造"会长的人"
   —— 每一处设计都要问：这是在给她加骨架，还是在给她上箍？

② 规矩要少，信息要多
   —— 用"她知道的事"改变她，别用"她该怎么说"框她。
      一次事故加一条规则，不许提前造规矩。

③ 一次只改一件，改完等一晚
   —— 所有改动都要能回滚；每天先备份。
```

---

## 演示（更多截图）

上面那两张是最能说明"她在自己过日子"的。更多真机记录、以及各个通道的样子，后续会陆续补到 `docs/demo/`。

---

## 已知边界

```
· 桌宠（Live2D）、视频通话、触觉反馈 不在这份里 —— 那是另一套
· 人格卡不在这里 —— 那是每个角色自己的东西
· 只验证过 Windows + 单机 + AstrBot 4.x；路径分隔符有 Windows 残留，跨平台要自己改
· 代码是"能跑"，不是"工程化"：没有测试，没有类型标注，
  改动前请看手册第 12 节的 10 个坑
· 需要一台常开的机器和一个 LLM API（本项目按 OpenAI 兼容接口写的，默认指向 DeepSeek）
```

---

## 致谢

部分设计思路来自社区里其他养角色的实践与公开讨论，实现和踩坑记录是自己重新做的；如果你认得出某处的出处，欢迎提 issue 让我补上署名。

## 许可

MIT。用不用署名都行，但**如果你踩到新的坑，希望能写回来** —— 这份东西的价值全在坑里。
