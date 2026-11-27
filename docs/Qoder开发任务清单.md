# 在 Qoder 里可以做的真实开发任务（附截图点）

> 大赛要求作品"使用 Qoder 完成开发与部署"，作品帖要写清"哪几步交给 Qoder、你改了什么"。
> 下面是**还没做、确实有价值**的改进任务，你可以挑 2–3 个交给 Qoder 完成。每做完一个就截图（Qoder 对话 + 改动结果），作品帖第七节如实记录。
> 每个任务都可以用现成的测试验收：`python3 tests/test_system.py`、`node tests/test_engine.js`、`python3 tests/check_submission.py`。

## 第 0 步（必做）：让 Qoder 理解项目

在 Qoder 中打开项目根目录，发送：

> 阅读 README.md、docs/Qoder部署指南.md、src/blueprint.py、web/engine.js，说明这个项目的架构、线上静态版和本地完整版的区别，然后运行 tests/test_system.py 和 tests/check_submission.py 告诉我结果。

📸 截图：Qoder 给出的架构说明 + 测试结果。

## 任务 A：破题结果可分享链接（推荐，评委能直接感知）

> 在破题向导里加一个"复制分享链接"按钮：把当前赛题文本压缩编码进 URL hash（如 `#blueprint?q=...`），别人打开链接自动填入并生成破题结果。改 web/app.js，保持静态站点可用，完成后运行 export_static.py 和 tests/test_engine.js。

📸 截图：对话、按钮效果、用分享链接打开后的结果。

## 任务 B：破题向导"我的历史"

> 用 localStorage 保存最近 5 次破题输入与时间，在破题向导输入框下方展示，点击即可恢复。不要改动 engine.js 的算法，只改 web/app.js 和 web/style.css。

## 任务 C：深色模式

> 为 web/style.css 增加 prefers-color-scheme: dark 的深色主题，保证对比度足够，引用胶囊、表格、抽屉在深色下可读。

## 任务 D：打印 / 导出 PDF 友好的破题提纲

> 增加 @media print 样式：打印破题向导结果时隐藏导航和按钮，表格不截断，引用显示为纯文本。

## 最后一步（必做）：用 Qoder Sites 发布

> 运行 python3 src/export_static.py，然后把 site 目录发布到 Qoder Sites，站点名 modeling-compass，访问策略设为 public。

📸 截图：发布确认、`/sites` 面板里的公开状态、无痕窗口打开的线上页面。

---

### 作品帖第七节怎么写（示例结构，按实际情况改）

1. **理解与验证**：用 Qoder 阅读代码、解释架构、运行测试（附截图）。
2. **功能迭代**：交给 Qoder 实现了 ×××（附对话截图）；我修改了 ×××（例如调整交互、修复边界情况）。
3. **部署**：用 Qoder Sites 发布并设为公开访问（附截图）。

如果项目早期部分是用其他工具或手工完成的，建议如实说明，不要把非 Qoder 完成的部分写成 Qoder 完成。
