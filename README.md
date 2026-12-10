# 知序 · StudyFlow

知序把学习目标拆成每日任务。你可以在日历里查看安排，完成任务后打卡，下次打开时接着学。Windows 演示版自带一份 28 天的 Python 学习示例，整个体验可以在本机离线完成。

**[下载 Windows x64 演示版 · v0.1.0（约 30 MB）](https://github.com/frankzhou98765/StudyFlow-OSS/releases/download/v0.1.0/StudyFlow-v0.1.0-Windows-x64.zip)** · [查看发行说明](https://github.com/frankzhou98765/StudyFlow-OSS/releases/tag/v0.1.0)

![知序学习日历，展示内置 Python 学习示例的每日安排](docs/images/learning-calendar.png)

## 第一次使用

1. 下载上面的演示 ZIP，选择 Windows 的“全部解压缩”，双击 **启动知序.cmd**。浏览器会打开本机地址。
2. 从左下角打开 **账户与设置 → 设置 → 关于知序**，展开 **载入新的 Python 示例** 并确认。
3. 打开 **日历** 查看安排，在学习集的 **每日任务** 中勾选一项任务。
4. 在启动窗口按 `Ctrl+C` 退出。保留解压目录，下次双击启动时就能看到之前的打卡。

演示包自带 Python 和网页依赖，使用示例无需模型密钥。学习记录写入解压目录的 `demo-data/`。分享演示时可以直接转发下载链接。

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

在浏览器打开 `http://127.0.0.1:8010`。源码运行时，默认数据目录为 `data/`。若希望探索真实 AI 功能，请在自己的环境中配置模型服务和个人密钥，费用按所选服务商计收。

## 开发与验证

- `src/` 是 Vue 前端，`backend/` 是 FastAPI 后端。学习记录使用 SQLite 保存。
- 运行 `.\.venv\Scripts\python.exe -m pytest -q` 检查演示计划、学习集、日历和打包行为。
- 运行 `.\.venv\Scripts\python.exe scripts/windows_demo/build.py` 构建 Windows 演示包。构建器从 Git 提交读取源码，按 SHA-256 校验下载的运行时与依赖。
- 在安装了 Microsoft Edge 的 Windows 上，可以从项目根目录运行 `node tests/windows_demo_smoke.mjs <ZIP路径>`。该检查从压缩包实际启动程序，验证打卡、重启后的记录和模型请求数。

欢迎通过 Issues 报告复现步骤。截图可以使用内置示例，日志请隐去个人信息和服务凭据。[提交 Issue](https://github.com/frankzhou98765/StudyFlow-OSS/issues)

## 许可

知序的原创源码采用 MIT 许可证。第三方组件和品牌标识适用各自的条款。[MIT 许可证](LICENSE) · [第三方声明](THIRD_PARTY_NOTICES.md)
