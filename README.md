# 知序 · StudyFlow

**知序是一款面向自学者的开源 AI 学习规划工具。** 无论是准备一门考试，还是下班后学一项新技能，你都可以告诉知序自己想学什么、已经会什么、每周有多少时间。它帮你把目标拆成每天的学习和练习，排进日历。下次打开时，你能看到上次学到了哪里、今天该做什么。

**[下载 Windows x64 离线演示版 · v0.1.0（约 30 MB）](https://github.com/frankzhou98765/StudyFlow-OSS/releases/download/v0.1.0/StudyFlow-v0.1.0-Windows-x64.zip)** · [查看发行说明](https://github.com/frankzhou98765/StudyFlow-OSS/releases/tag/v0.1.0) · [从源码运行](#从源码运行)

## 知序怎么帮你学习

- **该从哪里开始？** 接入自己的模型服务后，你可以在「AI 对话」里写下“我学过一遍高数，离考试还有六周，每周有三个晚上能复习”。知序会拟出分阶段的学习方案。你可以先看任务内容和预计用时，确认后再加入计划。
- **今天具体做什么？** 在「日历」里看本周的安排，在「每日任务」里打开当天的练习，查看要做什么、怎样算完成。做完就勾选打卡，遇到的难点可以记在这门课的学习笔记里。
- **这周来不及怎么办？** 临时少了一个晚上，可以在日历里给未完成的任务改期。如果发现某一章还需要多练，也可以把困难告诉 AI，先看它建议怎么调整，再决定是否更新计划。

## 试一试 28 天 Python 入门计划

载入内置的 Python 示例后，你会看到 56 项任务，每天一项学习、一项动手练习。例如，打开「动手练习 · 条件判断」，当天要用 `if / elif / else` 把分数转换成成绩等级。最后一周的小项目是做一个命令行学习清单，可以添加任务、标记完成、统计进度。整个示例都能在本机离线体验，无需 API 密钥。

![学习日历的月视图，按日期展示 Python 入门计划中的学习和练习](docs/images/learning-calendar.png)

### 第一次使用

1. 下载上面的演示 ZIP，选择 Windows 的“全部解压缩”，双击 **启动知序.cmd**。浏览器会打开本机地址。
2. 从左下角打开 **账户与设置 → 设置 → 关于知序**，展开 **载入新的 Python 示例**，点击 **确认载入示例**。
3. 打开 **日历** 查看安排，在学习集的 **每日任务** 中勾选一项任务。
4. 在启动窗口按 `Ctrl+C` 退出。保留解压目录，下次双击启动时就能看到之前的打卡。

演示包已包含 Python 和网页依赖。你的学习记录保存在解压目录的 `demo-data/`。要把演示分享给别人，直接转发上面的下载链接即可。

## 从源码运行

以下命令适用于 Windows PowerShell，需要 Python 3.12、Node.js 24 和 pnpm 11.25。首次安装依赖需要联网。

```powershell
git clone https://github.com/frankzhou98765/StudyFlow-OSS.git
cd StudyFlow-OSS
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
pnpm install --frozen-lockfile
pnpm build
$env:PLANNER_MODE = "demo"
$env:PYTHON_DOTENV_DISABLED = "1"
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8010
```

在浏览器打开 `http://127.0.0.1:8010`。源码运行时，学习记录默认保存在 `data/`。上面的命令启动本地演示模式。若要围绕自己的目标与 AI 对话，在启动服务前将 `PLANNER_MODE` 设为 `llm`，并在本机环境变量中配置服务商的 `LLM_BASE_URL`、`LLM_MODEL` 和自己的 `LLM_API_KEY`。模型调用费用按所选服务商计收。

## 开发与验证

- `src/` 是 Vue 前端，`backend/` 是 FastAPI 后端。学习记录使用 SQLite 保存。
- 运行 `.\.venv\Scripts\python.exe -m pytest -q` 检查演示计划、学习集、日历和打包行为。
- 运行 `.\.venv\Scripts\python.exe scripts/windows_demo/build.py` 构建 Windows 演示包。构建器从 Git 提交读取源码，按 SHA-256 校验下载的运行时与依赖。
- 在安装了 Microsoft Edge 的 Windows 上，可以从项目根目录运行 `node tests/windows_demo_smoke.mjs <ZIP路径>`。该检查从压缩包实际启动程序，验证打卡、重启后的记录和模型请求数。

欢迎通过 Issues 报告复现步骤。截图可以使用内置示例，日志请隐去个人信息和服务凭据。[提交 Issue](https://github.com/frankzhou98765/StudyFlow-OSS/issues)

## 许可

知序的原创源码采用 MIT 许可证。第三方组件和品牌标识适用各自的条款。[MIT 许可证](LICENSE) · [第三方声明](THIRD_PARTY_NOTICES.md)
