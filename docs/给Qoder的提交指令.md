# 给 Qoder 的提交指令（按顺序逐条复制粘贴）

> 用法：打开 Qoder.app → Open Folder → 选本项目根目录 → 在对话框里**一次只粘贴一条**，等 Qoder 做完、你截图后再发下一条。
> 📸 = 这一步要截图（作品帖第七节要用）。

---

## 指令 1：保存基线 + 理解项目 📸

```
请先在终端执行 git add -A && git commit -m "参赛版基线"，保存当前状态。
然后阅读 README.md、docs/Qoder部署指南.md、src/blueprint.py、web/engine.js、web/app.js，
用中文简要说明：这个项目解决什么问题、整体架构、线上静态版（site/）和本地完整版的区别。
最后依次运行：
python3 tests/test_system.py
python3 tests/check_submission.py
把测试结果告诉我。
```

## 指令 2：用 Qoder 开发一个新功能——破题结果分享链接 📸

```
请在破题向导里新增"复制分享链接"功能，要求：
1. 在破题结果顶部按钮栏（id="bp-copy-md" 所在的 .bp-actions）加一个按钮"复制分享链接"；
2. 点击后把当前赛题文本、选中的题型和特征标签编码进 URL hash，格式 #blueprint?d=<base64url(JSON)>，复制到剪贴板并 toast 提示；
3. 页面启动时如果 hash 里带 d 参数，自动切到破题向导、填入文本和标签并自动生成结果；
4. 只改 web/app.js（必要时 web/style.css），不要改 web/engine.js 和 src/ 下的算法；
5. 中文需正确编码（用 TextEncoder + base64url），超长文本截断到 3000 字。
完成后运行：
python3 src/export_static.py
python3 tests/gen_parity.py
node tests/test_engine.js
python3 tests/check_submission.py
确认全部通过。
```

## 指令 3：再开发一个——最近破题历史 📸

```
在破题向导输入框下方新增"最近破题"列表：
用 localStorage 保存最近 5 次生成破题时的输入（文本前 40 字作为标题 + 时间），点击即可恢复输入并重新生成，提供"清空历史"按钮。
只改 web/app.js 和 web/style.css，风格与现有 chip 一致，手机 390px 宽度下不溢出。
完成后运行 python3 src/export_static.py 和 python3 tests/check_submission.py。
```

## 指令 4：本地预览验收 📸

```
在终端运行 python3 -m http.server 8790 --directory site，
然后告诉我打开 http://127.0.0.1:8790 应该检查哪些页面。
```
（你自己在浏览器里点一遍：首页 → 破题向导点示例 → 点蓝色论文编号 → 复制分享链接再打开 → 同题对比 → 问答。没问题后回到 Qoder 按 Ctrl+C 停掉服务。）

## 指令 5：提交代码 + 发布到 Qoder Sites 📸（最关键）

```
请执行 git add -A && git commit -m "用 Qoder 新增分享链接与破题历史"。
然后把 site 目录作为静态站点发布到 Qoder Sites：
- 站点名：modeling-compass
- 发布目录：site（根目录下直接是 index.html 和 data/）
- 访问策略：公开（public），任何人无需登录即可访问
发布完成后告诉我公开访问链接，并确认访问策略确实是 public。
```
Qoder 会让你确认写操作，确认即可。也可以输入 `/sites` 在面板里检查是否为 Public。

## 指令 6：回填链接 📸

```
把 Qoder Sites 公开链接 <粘贴你的链接> 填入：
1. README.md 顶部"【部署后填入链接】"处；
2. docs/天池作品帖.md 第一节"【待填：https://xxxx】"处；
然后重新运行 python3 src/export_static.py，并在 Qoder Sites 重新发布 modeling-compass，
最后运行 python3 tests/check_submission.py 告诉我还剩哪些待填项。
```

---

## Qoder 做不了、需要你自己做的

1. **无痕窗口验收**：用浏览器无痕/隐私窗口打开公开链接，确认不需要登录、页面正常。
2. **补齐作品帖**：打开 `docs/天池作品帖.md`，填团队信息、Qoder ID；第七节按上面实际做过的指令 1–6 如实写（交给 Qoder 做了什么、你改了什么），配上截图。
3. **发帖**：天池 →「2026 Qoder 高校创造力大赛」赛题页 → 左侧「论坛」→ 发新帖：
   - 标题复制 `docs/天池作品帖.md` 第一行（去掉 `#`）；
   - 正文复制其余内容（删掉开头 `>` 开头的提示行），插入截图；
   - **截止：2026-11-30 18:00（北京时间）**，建议 29 日前发完，留出修改时间。
4. 发帖后再打开一次帖子里的链接，确认评委能点开。
