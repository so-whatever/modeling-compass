# 🧭 建模罗盘 · 数模国赛破题与溯源工作台

> **2026 Qoder 高校创造力大赛 · StudyHack（学习科研）赛道参赛作品**
>
> 在线体验（Qoder Sites，公开访问、免登录、免 API Key）：**https://modeling-compass-6kblrxe9v2n.qoder.website**
>
> 拿到一道新赛题，3 分钟找到该学哪几篇国奖论文——每一条建议都能点回原文页码核对。

---

## 为什么做这个项目？

传统“把几十篇数模 PDF 丢进通用知识库/ChatGPT”在实际参赛中有三大痛点：

1. **新题迁移难**：拿到一道全新赛题，不知道该对标哪几年的真题，也不知道每个小问该选什么「保底模型 + 冲奖亮点算法」。
2. **切块黑盒与串号幻觉**：通用 RAG 容易把同一篇论文的碎片塞满 Top-K，既答不出“这类题通用怎么做”（缺跨篇统计），又经常编造公式参数与虚假出处。
3. **只给套路不给对比**：同一道国赛题往往有 3～5 条截然不同的拿奖路线（例如 `2020-B 穿越沙漠` 有人用动态规划+马尔可夫链，有人先证“仅在矿山停留”压缩状态空间再用贪心/回溯），单篇阅读极易陷入思维定式。

本项目将 **30 篇精校国赛获奖论文（构成 9 组完整的同题多解对照集）** 拆解为 **100% 通过原文一致性核验的结构化卡片** 与 **1,909 个页码级知识块（99.4% 页码覆盖）**，无需配置任何外部数据库或 API Key 即可开箱运行，接入大模型后进一步解锁深度定制生成。

---

## 核心功能亮点

### 1. 新题破题与建模方案向导（核心实战场景）
- **输入新赛题即出方案**：粘贴新赛题背景与各小问（或一键体验内置的 5 类典型新题场景；若仅输入总体描述，系统自动按国赛标准三问递进结构拆解）。
- **多路对标历年真题组**：融合卡片 BM25、子问题结构对齐、受控词表特征与原文块检索，定位最相似的历年国赛题组（附迁移理由与各篇路线摘要）。
- **分问「稳健保底 + 冲奖进阶」双路线推荐**：逐问推荐受控模型族、具体模型与求解算法，提炼获奖范文的破题巧思（如状态空间压缩引理、主客观组合赋权、双算法互证），并绑定具体历史子问题与原文页码证据。
- **防失分红线 + 摘要骨架 + 72 小时分工表**：检索真实范文的灵敏度/稳健性检验写法，生成填空式国赛高分摘要模板与建模/编程/写作三人时间表，支持 **一键复制或下载 `.md` 破题提纲**。

### 2. 9 组同题多解横向对比矩阵
- 覆盖 `2018-B`、`2018-C`、`2019-C`、`2020-B`、`2020-C`、`2021-C`、`2021-D`、`2022-E`、`2023-B` 共 **9 组同题多解（每题 2～5 篇获奖论文）**。
- 可视化并排对照同一赛题下不同获奖队伍的 **受控模型族、全文核心算法、问题 1～4 拆解差异、交叉检验手段与专家拆解点评**。

### 3. 页码级溯源问答 + 原文 PDF 直达（零配置可用）
- **四路自动路由**：自动识别 `定位论文`、`题型聚合`、`同题对比`、`细节检索`（问“哪几篇”强制按论文去重）。
- **双模式无缝切换**：
  - **离线结构化证据速答（默认兜底，无需 API Key）**：评委或用户开箱即点即答，100% 由卡片统计与原文片段结构化拼装，零幻觉、零报错。
  - **大模型深度生成（支持网页端一键配置）**：右上角「模型设置」内置 DeepSeek、通义千问、Kimi、硅基流动、Ollama 本地模型预设（密钥仅存浏览器本地），也可通过环境变量配置。
- **点引用直跳原文与 PDF 指定页**：所有回答、破题方案与评测报告中的 `[2020-B-1385 §5.2 p.9]` 均为可点击胶囊，一键定位抽屉对应章节或打开 **PDF 原文第 9 页**。

### 4. 受控词表核验与五维防幻觉评测体系
- **受控词表 v2（`src/taxonomy.py`）**：7 大题型（含明确标出 `0 篇` 语料缺口的机理建模/概率与仿真，绝不拿常识硬凑）、19 个互斥模型族、9 项交叉方法；`verify_cards.py` 对摘要、模型、算法、子问题四项做原文回查（**30/30 全部 100% 通过**）。
- **五维独立判分（`src/judge.py`）**：要点命中（独立裁判模型）+ 锚点覆盖（代码）+ 数字逐字回证（代码）+ 引用真实性校验（代码）+ 语料缺口剥离（代码），配套 `audit_sample.py` 人工盲审抽样。

---

## 系统架构

```mermaid
flowchart LR
    PDF["国赛获奖 PDF\n(data/raw)"] --> MinerU["MinerU 解析 + 页码映射\n(content_list.json)"]
    MinerU --> Cards["受控词表卡片 x30\n(verify_cards 100% 核验)"]
    MinerU --> Chunks["标题边界去噪切块 x1,909\n(99.4% 页码覆盖 + bge-m3 向量)"]

    Cards --> BP["新题破题向导\n(src/blueprint.py)"]
    Chunks --> BP
    Cards --> CMP["同题多解矩阵 & 题型反查\n(/api/compare · /api/aggregate)"]
    Cards --> QA["四路路由问答引擎\n(src/qa.py)"]
    Chunks --> QA

    BP --> Out1["保底/冲奖双路线 + 摘要骨架\n一键导出破题提纲 .md"]
    QA --> Out2["带 [论文 §章节 p.页码] 答案\n(离线结构化速答 / LLM 深度归纳)"]
    Out1 & Out2 & CMP --> Drawer["全文目录抽屉 + PDF #page 直达"]
```

---

## 两种运行形态

| | 线上版（Qoder Sites，评委体验用） | 本地完整版（`./start.sh`） |
|---|---|---|
| 运行 | 纯静态，浏览器内计算（`web/engine.js`） | FastAPI + PyTorch |
| 检索 | BM25 | BM25 + bge-m3 语义 + RRF + bge-reranker |
| 破题向导 / 同题对比 / 离线问答 / 引用校验 | ✓ | ✓ |
| PDF 原文直达 | 章节全文 + 页码 | ✓ |
| 体积 | 约 4.5 MB | 约 2.5 GB（模型 + PDF） |

两种形态共用同一份前端与视图逻辑（`src/kb_views.py`）；浏览器引擎是 Python 算法的逐函数移植，`tests/test_engine.js` 对路由、检索排序、破题提纲全文等 **120 项**做逐项比对，全部一致。

```bash
python3 src/export_static.py       # 生成 site/，再用 Qoder Sites 发布（见 docs/Qoder部署指南.md）
python3 tests/test_system.py       # Python 端：语料不变性 / 破题向导 / 离线问答
python3 tests/gen_parity.py && node tests/test_engine.js   # 浏览器引擎 vs Python 一致性
```

参赛材料：[`docs/天池作品帖.md`](./docs/天池作品帖.md) · [`docs/Qoder部署指南.md`](./docs/Qoder部署指南.md) · [`docs/Qoder开发任务清单.md`](./docs/Qoder开发任务清单.md) · [`docs/路演讲稿.md`](./docs/路演讲稿.md)

提交前自检：`python3 tests/check_submission.py`（站点完整性、隐私路径、密钥、数据是否同步、剩余待填项）

---

## 1 分钟快速启动（本地完整版）

### 1. 环境准备

项目内置预计算好的 `cards.json`、`chunks.jsonl` 与 `emb.npy`，**无需重新跑 PDF 解析即可直接启动**：

```bash
# 若尚未创建虚拟环境（Python 3.10+ / 3.11 推荐）
python3 -m venv .venv_m2
.venv_m2/bin/pip install -r requirements.txt

# 启动 Web 工作台（默认 http://127.0.0.1:8765）
./start.sh
```

浏览器打开 **http://127.0.0.1:8765** 即可体验全部 8 个功能模块（无需提前配置 API Key）。

### 2. 配置大模型（可选，解锁深度生成）

- **方式 A（推荐，网页端即配即用）**：点击页面右上角 **「离线速答 · 配模型」**，一键选择 DeepSeek / 通义千问 / Kimi / Ollama 预设并填入 API Key（仅保存在本地浏览器）。
- **方式 B（服务端环境变量）**：
  ```bash
  export KB_LLM_BASE_URL=https://api.deepseek.com/v1
  export KB_LLM_API_KEY=sk-你的密钥
  export KB_LLM_MODEL=deepseek-chat
  ./start.sh
  ```

### 3. 命令行工具速览

```bash
# 1) 新题破题向导：直接生成参赛破题提纲 Markdown
.venv_m2/bin/python src/blueprint.py --preset preset-opt --out my_plan.md

# 2) 跨论文检索（RRF 融合 + 按论文去重）
.venv_m2/bin/python src/search.py --q "哪几篇用马尔可夫链处理天气" --mode fuse --per-paper --k 5

# 3) 卡片与原文一致性核验（30/30 全过）
.venv_m2/bin/python src/verify_cards.py

# 4) 批量跑系统质量评测集 + 自动五维判分（需配置 KB_LLM_*）
.venv_m2/bin/python src/qa.py --suite system --batch --grade
```

---

## 目录导航

- [`使用文档.md`](./使用文档.md)：完整操作手册、HTTP API 说明、建库流水线、评测口径与故障排查
- [`src/blueprint.py`](./src/blueprint.py)：新题破题与建模方案向导引擎（子问题拆解、真题对标、双路线推荐、提纲导出）
- [`src/qa.py`](./src/qa.py) / [`src/search.py`](./src/search.py)：四路问答路由、离线结构化速答、BM25 + bge-m3 + RRF + Reranker 检索
- [`src/taxonomy.py`](./src/taxonomy.py) / [`src/verify_cards.py`](./src/verify_cards.py)：受控词表与卡片回证校验
- [`src/judge.py`](./src/judge.py) / [`eval/`](./eval)：系统质量集（12 题）、冻结对照集（20 题）、检索难例集（12 题）与五维客观裁判
- [`web/`](./web)：零构建依赖的现代响应式前端工作台
