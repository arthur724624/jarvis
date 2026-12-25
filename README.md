# JARVIS × FRIDAY

一个在 Windows 上运行的双助理控制台。用 JARVIS 安排任务，让 FRIDAY 分析电脑性能，或让两位助理一起检查方案。两种模式共用工具、提醒和本地知识库。

**[下载 ZIP](https://github.com/arthur724624/jarvis/archive/refs/heads/main.zip) · [完整使用说明](使用说明.md) · [查看 FRIDAY 界面](docs/friday.png)**

![JARVIS 蓝色控制台，包含系统监测、可旋转的三维点云和任务列表](docs/jarvis.png)

<details>
<summary>展开查看 FRIDAY 的橙红色界面和专业工具</summary>

![FRIDAY 控制台，提供性能分析、编程排错、数据分析和故障诊断](docs/friday.png)

</details>

两张截图使用示例任务、记忆和模拟系统指标。首次启动时，任务和记忆列表为空。

## 先体验控制台

1. 在 Windows 上安装 [Python 3.10 或更新版本](https://www.python.org/downloads/windows/)，确认终端运行 `python --version` 能显示版本。
2. 下载并解压 ZIP，双击 **Start-Jarvis.cmd**。保持命令窗口打开，在 Chrome 或 Edge 访问 [本机控制台](http://127.0.0.1:8765/)。
3. 试试下面的指令。结束时在命令窗口按 **Ctrl+C**。

也可以双击 **Start-Jarvis-Desktop.cmd**，用独立窗口、透明悬浮核心和托盘菜单打开控制台。快捷键为 **Ctrl+Alt+J**。桌面入口不更改开机设置。

**本机视觉**　输入「帮我看看哪里错了」，授权选择一个窗口，在本机识别文字和报错位置。确认后可交给 FRIDAY 4B 排错。摄像头识别和持续报错监测需单独开启。下载仓库后请先阅读[安装说明](使用说明.md#本机视觉与桌面模式)，模型不会随源码一起下载。

| 输入 | 效果 |
| --- | --- |
| 电脑为什么这么慢？ | 读取本机处理器、内存和磁盘指标，给出排查建议 |
| 明天下午3点提醒我交报告 | 核对时间后保存一条本机提醒 |
| 切换到 FRIDAY 模式 | 更换界面、语音偏好和默认工具栏 |
| 数据分析 | 粘贴从 Excel 复制的表格，在本机统计各列 |
| 打开计算器 | 预览 Windows 操作，确认后再执行 |

这些功能无需模型或 API Key。网页依赖本机 Python 服务，直接打开 `index.html` 只能看到启动提示。

## 启用本地 AI 对话

需要自由对话、代码分析和双助理复核时，再执行以下步骤。下载运行程序和两个模型需要联网，并占用数 GB 磁盘空间。**本地模式无需 API Key。**

1. 退出控制台服务。从 [Ollama 官方发布页](https://github.com/ollama/ollama/releases) 下载 Windows x64 便携包 `ollama-windows-amd64.zip`，参考 [Windows 官方说明](https://docs.ollama.com/windows)。
2. 在项目根目录创建 `.local-ai` 文件夹，将压缩包内容解压进去。确认存在 `.local-ai\ollama.exe` 和 `.local-ai\lib\`。这个项目使用独立的 Ollama 环境。
3. 在包含 `Start-Jarvis.cmd` 的目录打开 PowerShell，依次运行以下命令，等待每个模型下载完成。

```powershell
python -B local_ai.py --pull
python -B local_ai.py --pull --deep
```

4. 再次启动控制台，输入「一起讨论一个两小时的复习计划」。在默认的自动协作模式下，本机 Qwen 3.5 4B 依次扮演两个角色。点击「协作记录」查看初步答复与复核结果。日常短问答可选快速 2B。

## 双助理工作台

启动后输入「帮我准备明天的实验课」，核对计划，点击「确认并加入队列」。JARVIS 会读取待办并计算剩余工时。勾选检索后，它还会查询当前范围的记忆和知识库。FRIDAY 有独立的队列，可同时接收技术分析任务。两边共用本机推理服务。

- 在「双助理工作台 → 检查网页项目」选择包含 index.html 的目录，比较手机、平板和桌面宽度下的横向溢出。写入需另行确认，保留备份和撤销入口。
- 输入「工作状态」查看建议。在任务中填写进度、总工时和通勤时间，可倒推开始和出发时间。
- 关掉网页后仍想连续对话，可选装独立语音组件。已安装 uv 的 Windows 用户可在项目根目录运行 `powershell.exe -NoProfile -File .\Install-Voice.ps1`。安装后需要在设置中手动启用。详见[使用说明](使用说明.md#独立离线对话)。

## 多步计划、语义检索和后台提醒

- **多步计划**　试试「检查电脑性能，十五分钟后提醒我喝水，然后打开记事本」。Qwen 2B 可组合最多五步操作。核对清单后再确认，或取消全部。详见 [200 句指令分类和 30 句工具调用评测](工具调用评测.md)。
- **语义检索**　退出服务后，在项目根目录运行 `python -B local_ai.py --pull --embed` 下载可选的 Qwen3 Embedding 模型。重启后在「知识库 → 搜索原文和记忆」里选择范围。未安装向量模型时使用关键词搜索。
- **主动提醒**　默认开启内存、磁盘和即将到期的任务提醒。可在「设置 → 主动提醒与后台唤醒」里调整。
- **登录启动与离线唤醒**　两项默认关闭，需分别开启。后台唤醒需要 Windows 语音包、.NET Framework 和麦克风权限。服务仍在运行时，关闭网页约 12 秒后可说「贾维斯」重新打开控制台。

## 数学工具和 PDF 导入

在项目根目录运行以下命令安装 SymPy 和 pypdf，然后重启控制台。

```powershell
python -m pip install --target .local-ai/libs -r requirements.txt
```

## 数据与权限

- 输入「安全检查」或打开「设置 → FRIDAY 安全检查」，可查看本机防护、更新记录、登录失败、启动项、计划任务和 TCP 连接。Windows 默认每 5 分钟检查一次，可在面板关闭。仅提示，处理由你决定。
- 任务、记忆和知识库保存在 `jarvis.db`。已有明文数据库需在安全检查面板手动加密。支持 SQLite 序列化的 Windows Python 3.11+ 创建新库时默认使用当前用户的 DPAPI。请先阅读[加密与备份说明](使用说明.md#本机数据库加密)。分享时请使用仓库 ZIP，勿附带数据库、备份、令牌、文稿或 `.local-ai`。
- 控制台仅监听本机地址。请勿公开转发端口。Windows 操作受目标应用和权限限制，执行前请核对窗口和内容。
- 浏览器语音识别、天气和手势资源可能使用网络。可选的 Claude 模式会向云端发送请求，可能产生费用。
- 界面使用 Instrument Sans 字体，授权见 [OFL.txt](OFL.txt)。

## 开发测试

安装上述 Python 依赖后运行 `python -B test_jarvis.py`。如已安装 Node.js，可再运行 `node test_commands.mjs`。测试使用临时数据库和模拟 AI 回复。
