# Qoder Sites 部署指南（10 分钟上线）

> 大赛硬性要求：**作品必须用 Qoder 开发与部署，并发布到 Qoder Sites、访问策略设为公开（public）**，评委点链接即可体验。
> 作品帖须在 **11 月 30 日 18:00 前** 发到天池赛题页论坛（以赛题页公告为准）。

## 为什么线上版是"纯静态"

| | 本地完整版（`./start.sh`） | 线上版（Qoder Sites） |
|---|---|---|
| 运行方式 | FastAPI + PyTorch | 纯静态 HTML/JS，浏览器内计算 |
| 检索 | BM25 + bge-m3 语义 + RRF + 重排 | BM25（与 Python 结果逐项一致，见 `tests/test_engine.js`） |
| 破题向导 / 同题对比 / 离线问答 | ✓ | ✓（同一套算法的 JS 移植，120 项一致性测试全过） |
| PDF 原文 | ✓（456 MB，本地） | 章节全文 + 页码（不托管 PDF） |
| 体积 | 约 2.5 GB（模型+PDF） | **约 4.5 MB** |
| 需要后端 / 登录 / Key | 否 | 否 |

静态化保证评委打开即用、不会因为后端冷启动或模型加载失败而白屏——这是"线上访问稳定、无报错"评分项的关键。

## 部署步骤

1. **在 Qoder 中打开项目**：启动 `Qoder.app` → Open Folder → 选择本项目根目录。
2. **生成静态站点**（在 Qoder 终端里执行，或直接让 Qoder 执行）：
   ```bash
   python3 src/export_static.py
   ```
   输出 `site/` 目录（`index.html`、`engine.js`、`app.js`、`style.css`、`data/`）。
3. **本地自检（可选）**：
   ```bash
   python3 -m http.server 8790 --directory site   # 浏览器打开 http://127.0.0.1:8790
   node tests/test_engine.js                       # 浏览器引擎与 Python 后端一致性
   ```
4. **发布到 Qoder Sites**：在 Qoder 会话里输入（自然语言即可，内置 Sites Skills 会处理）：
   > 把 `site` 目录作为静态站点发布到 Qoder Sites，站点名叫 `modeling-compass`，并把访问策略设为公开（public）。

   或输入 `/sites` 打开可视化面板完成发布与访问策略设置。写操作 Qoder 会让你确认，确认即可。
5. **验收**：用浏览器**无痕窗口**打开生成的链接，确认首页、破题向导、同题对比、问答都能用。
6. **回填链接**：把 Qoder Sites 地址填进 `docs/天池作品帖.md` 第一节和 `README.md` 顶部。

## 每次修改后重新发布

```bash
python3 src/export_static.py   # 重新生成 site/
```
然后在 Qoder 会话里说"重新发布 site 目录到 modeling-compass"。

## 常见问题

| 现象 | 处理 |
|---|---|
| 链接打开要求登录 | 访问策略没设为 public：`/sites` → 选中站点 → Sharing → Public |
| 页面空白 / 数据加载失败 | 确认发布的是 `site/` 目录本身（根目录下直接有 `index.html` 与 `data/`） |
| 改了前端没生效 | 重新执行 `export_static.py` 后再发布；浏览器强制刷新 |
| 评委配了模型 Key 但报"无法连接该服务" | 部分服务商禁止浏览器跨域直连；核心功能均为离线可用，可在帖子里注明"AI 增强为可选项" |
