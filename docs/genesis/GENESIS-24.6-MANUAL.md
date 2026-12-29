# GENESIS 24.6 Windows 操作与复核

在项目根目录用普通 Windows 账号运行。先核对恢复中心、待处理的计划和两名助理队列。回执不明时只查询原任务。关页面不会结束后台服务。要重启，请先在后台设置里选「退出本机服务」，确认期间提醒会暂停。不要终止不认识的 Ollama 实例。

## 五分钟体验

```powershell
python -B server.py --safe-mode
python -B tools/hardware_246.py --inspect --json
python -B tools/gestures_246.py --verify
.\Start-Command.cmd
```

1. 第一条检查静态文件、内存 SQLite 和依赖标志后退出。第二条只读 CPU、物理内存与独显，独立命令行没有正在运行的服务归属，不能据此判断 GPU 在推理。最后一条等价于 `python -B server.py --command-window`，也可以使用 `.\Start-Jarvis.cmd`。检查页面与服务均为 R24.6，旧页面请关闭后重开。
2. 暂时关闭朗读，保持本地模式。说法可直接打字。输入「ingatkan saya dalam setengah jam untuk belajar」，核对本地时间加 30 分钟。输入「改成半小时后」只更新编辑中的草稿。取消后换「ingatkan saya dalam suku jam untuk belajar」应为 15 分钟。再输入「每天早上8点提醒我吃药」，表单里的「重复」应为每天，下面一行写出从哪天开始。输入「过几天提醒我交表」应打开表单、保留「交表」并请你填时间。输入「设一个关窗的提醒，今晚10点」应直接填好内容和时间。输入「我有哪些提醒」会列出待办，输入「取消明天的闹钟」只会告诉你在哪里修改，不会新建也不会删除。不要在真实库确认测试任务。
3. 设置 → 响应诊断 → 推理设备与实际驻留。旧版默认「沿用原策略」。选择快速模式，要求 JARVIS 对一段虚构资料做简短总结，然后立即刷新设备。再用深度档让 FRIDAY 分析一段虚构代码。看实际模型、服务角色、时间戳、上下文和该模型驻留值。没有真实生成时可能显示空闲。第一次使用显卡要编译一次，实测约 1 到 2 分钟，之后不再需要。
4. 只有同一实例的模型确实加载且显存字节大于零，才可确认至少部分卸载。混合表示 CPU 和 GPU 都有驻留。整机显存、利用率和 CUDA 驱动版本均不能单独证明推理归属。刷新 30 秒后显示过期。主页的 GPU 显示「休眠」表示独显已断电、上次读数为空闲，这时不会为了读数去唤醒它。最后一次计时与当前模型可能来自不同请求，分别核对模型名。浏览器里没有看到实时数据时，先查服务版本和任务回执。
5. 用隔离的 `python -B tools/isolated.py studio` 检查虚构讲稿，不用个人课件。手动试用时只在独立试用库选课件和评分表，选择两名助理各自的档位。第一次 FRIDAY 看原资料，JARVIS 起草，最后 FRIDAY 对照同一版逐页核查。超过时长、缺引用、模型冲突或中断都需人工处理。同模型多阶段会显示同模型。保存和恢复只保留选项与资料版本等元数据，不保存确认凭证。仅在明确要写入时确认发布。

## 建议的设置

这台电脑建议选「自动加速」。默认仍是「沿用原策略」，由你决定是否切换：

1. 设置 → 响应诊断 → 推理设备与实际驻留。
2. 选「自动加速」，按「保存到下次启动」并确认。
3. 确认没有进行中的任务，在后台设置里选「退出本机服务」，再运行 `.\Start-Command.cmd`。
4. 问一句话，回到同一处按「刷新设备」。显示「加速服务 · 全部 GPU 驻留 · qwen3.5:4b」和约 2766 MiB 的模型显存，才算 4B 真的在显卡上。

| 实测，热态 | 首字（中位） | 生成速度 | 26 次提取题答错 |
|---|---:|---:|---:|
| 2B，CPU | 971 ms | 9.5 tok/s | 11 |
| 2B，自动加速 | 209 ms | 40.5 tok/s | 11 |
| 4B，CPU | 964 ms | 7.2 tok/s | 5 |
| 4B，自动加速 | 256 ms | 46.0 tok/s | 4 |

显卡一次只放一个模型。2B 和 4B 互换约要 15 秒，所以「自动」档的短问题会直接用已经在显卡上的 4B。最后一次回答后约 3 分钟，模型离开显卡，内存紧张时更早。玩游戏或剪片时若显存不够，会改用 CPU。

这些数字都在插电时测得。用电池时的模型速度没有测过，显卡推理也会更耗电。想省电可以改选「仅 CPU」。

## 切换、限额和退回

设备和 2B/4B 的模型档位分开。选择「仅 CPU」后按「保存到下次启动」并确认。检查队列和回执后退出本机服务，再运行 `.\Start-Command.cmd`。恢复原双服务请按相同步骤选「沿用原策略」，也可点恢复按钮。设置保存在本机 `.local-ai/compute-mode`，不改注册表或系统环境。配置缺失时使用原策略。若应用无法打开，停止本机服务后可把这一个偏好文件改名留存，再启动。

```powershell
if ((Test-Path -LiteralPath .local-ai/compute-mode) -and !(Test-Path -LiteralPath .local-ai/compute-mode.previous)) {
  Rename-Item -LiteralPath .local-ai/compute-mode -NewName compute-mode.previous
}
.\Start-Command.cmd
```

「自动加速」更重视交互、语音和内存余量。「GPU 优先」也会在设备受限或资源不足时退至主服务，不保证全显存。明确拒绝连接时可以在交付前换主服务。超时、500、已出文字或提交结果不明时不要重放。已有外部限制优先。原策略下 JARVIS_GPU=1 会取消原双服务并允许主服务用 GPU，JARVIS_DUAL=0 禁止双服务。无需改动它们。若独显不可见，使用 CPU 配置。首次冷启动请等模型状态明确再切换。

升级内存后重跑硬件命令，对照 Windows 任务管理器的物理内存、可用量与槽位。总量跨过 28000 MiB 后自动档按更大物理内存计算额外余量，仍保留 4B 的 5200 MiB 门槛。没有自动开启 9B 或双模型并发。32 GB 不能增加 4 GB 独显容量。

**数据库**：第一次正常启动会给待办表加一列「重复」和一个修订触发器，原有内容不变，不需要手动操作。旧版 24.5 可以直接打开升级后的库，但不认识「重复」：每天或每周的提醒在旧版里只响一次。回到新版后会补提醒一次，然后照常重复。这一来一回已用真实的 24.5 代码在临时库上验证。

正式使用前先在恢复中心创建并验证独立备份，带加密的备份保留原 Windows 账号。停服后可从独立的旧版源码备份启动，保留当前目录、库、手势包、偏好文件。旧版不识别本轮设备选项。不要复制覆盖真实库、清理缓存或将旧确认重新发出。更多数据恢复条件见 [24.5 手册](GENESIS-24.5-MANUAL.md)。

## 手势资源

```powershell
python -B tools/gestures_246.py --help
python -B tools/gestures_246.py --check
python -B tools/gestures_246.py --plan
python -B tools/gestures_246.py --verify
python -B tools/gestures_246.py --self-test
node tools/gesture_offline.mjs
```

校验固定 npm 包、Google 对象版本与模型摘要，清单 SHA-256 为 `991f462f21a2b09b7fa601384f2678546d7de3a4ad27975f80ee94d56e57b63f`。断网验证使用已装的 Chrome 与项目内 Playwright，两个全新离线上下文各输入一张无手画布，无麦克风或摄像头。--self-test 只在临时副本测试指针切换和损坏。若校验失败请停用，不要手动改哈希。

以下为互斥的维护操作，按目标单独选择。只有 --install 联网，需要明确授权。已有有效版时不会重复安装。首次安装使用验证后原子切换，其他版本不会被覆盖。--rollback 仅停用这份已识别的首次安装，保留目录和指针副本，输出 restoreFrom。离线重装把下例目录名换成输出的 32 位名称，导入前验证固定清单。安装不授予摄像头权限。

```powershell
python -B tools/gestures_246.py --install
# 停止手势并退出服务后才按需回滚
python -B tools/gestures_246.py --rollback
# 单独选择本地导入
python -B tools/gestures_246.py --import-dir ".local-ai/gestures/<restoreFrom>"
```

真人测试另需本人打开视觉输入 → 开启摄像头与手势，授权后先用暂停和继续，确认丢手释放。关闭相机结束视频流，Esc 退出空间工作台。画面持续分析暂缓时视频预览可能仍在采集，请用关闭按钮彻底停止。手势只能用于界面操作，保留键盘和鼠标。

## 可重做的隔离实验

先用 --help 查看选项。每次只运行一条模型实验，使用已有权重和临时目录。首次 GPU 冷启动可能很慢。--cold-limit 180 只影响首个提取请求。CPU 是对照工具的默认后端，gpu 要求证据，auto 允许按资源选择。应用调度策略用 daily246 另验。带 --rules 的三条不用模型，几秒完成，会列出规则、页面预览、写入临时库再读回的分钟数，任何一层不符就返回非零。

```powershell
python -B tools/isolated.py check
python -B tools/compare_local.py --help
python -B tools/compare_local.py --managed --fast --rules
python -B tools/compare_local.py --managed --fast --fresh --rules
python -B tools/compare_local.py --managed --fast --held --rules
python -B tools/compare_local.py --managed --fast --diagnostic --backend cpu
python -B tools/compare_local.py --managed --fast --diagnostic --backend gpu --cold-limit 180
python -B tools/compare_local.py --managed --deep --diagnostic --backend cpu
python -B tools/compare_local.py --managed --deep --diagnostic --backend gpu --cold-limit 180
python -B tools/compare_local.py --managed --fast --diagnostic --backend auto --held --profile --cold-limit 180
python -B tools/compare_local.py --managed --fast --diagnostic --backend gpu --course
python -B tools/compare_local.py --managed --deep --diagnostic --backend gpu --studio --sufficient
python -B tools/compare_local.py --managed --deep --diagnostic --backend auto --studio --sufficient --split-review
python -B tools/daily246.py --managed --mode legacy
python -B tools/daily246.py --managed --mode auto
python -B tools/isolated.py coverage
python -B tools/isolated.py all
```

回归分组及退出码见验收记录。浏览器测试需本地 Chrome 和已有项目依赖。语音测试依赖本项目的 .local-ai/voice 环境、Whisper、唤醒模型。只在需要时按原项目 Install-Voice.ps1 说明经授权补齐，未自动安装新引擎。软件停声仅测合成对象。耳机、外放、蓝牙需外部同步计时。切换设备和锁屏前手动静音、停止监听并关闭画面共享，恢复后核对设备和权限。

`python -B tools/isolated.py soak` 约五秒。另行授权后才可在隔离副本执行 `python -B tools/soak.py --hours 168`。Ctrl+C 停止，检查 .local-ai/genesis-soak/long.jsonl 最后完整记录，确认无异常后用 `python -B tools/soak.py --hours 168 --resume` 恢复统计。重建临时库，停机时间不计入。只覆盖本地 HTTP 与 SQLite 合成操作，不能代替真人、手机、锁屏或外接设备测试。

## 需要你本人决定的事

下面这些不会自动发生，助手和脚本也不会替你做：

- 切换「推理设备」，或退出正在运行的本机服务。
- `python -B tools/gestures_246.py --install`，会从官方地址下载手势资源。已经装好，不需要重复执行。
- `python -B tools/soak.py --hours 168`，连续运行 168 小时。
- 打开麦克风、摄像头或屏幕共享，连接手机，控制家居设备。
- 运行 `Install-Voice.ps1`，或给 Whisper 另装 `nvidia-cublas-cu12`。
- 提交或推送代码，更新显卡驱动，修改 BIOS、注册表或防火墙。
