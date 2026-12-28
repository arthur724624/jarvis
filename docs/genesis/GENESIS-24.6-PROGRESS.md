# GENESIS 24.6 开发记录

基线 f3cf0b437d351617df39c6d1cc088a91d7601116。2026-12-28 仅新增原始执行书。已检查历史分卷、报告、Git、启动和隔离复制。两条 --help 与 isolated.py check 退出 0。临时 HOME 与随机端口。常驻主服务 11439 默认屏蔽 CUDA，原双服务的 2B 在另一端口。JARVIS_GPU=1 禁止 dual，旧 compare_local 探针强制 CPU。父环境三项均未设置。nvidia-smi 报告 616.56、4096 MiB，不能据此认定加速。

24.6.1 进行中，24.6.2–10 TODO。

24.6.1 PARTIAL。新增 engine246.py、tools/hardware_246.py --inspect --json，读取 Windows 物理内存和 nvidia-smi，拒绝不明来源 /api/ps。python -B -m unittest test_246.Hardware 2/2，quick 271 项跳过 5，退出 0，round 68 项退出 0。CPU i5-12500H，16004 MiB，首次采样可用 5788 MiB。服务级界面尚待接入。
24.6.2 compare_local 新增 --backend 与受管进程驻留采样。--help 正常，未加 --managed 已拒绝。先跑 fast CPU 和 GPU。

24.6.2 首轮 tools/compare_local.py --fast --managed --diagnostic --backend cpu / gpu 使用默认 55 秒。2B Q8_0，CPU 4/6，GPU 前两次请求超时，余下 2/4，/api/ps 实际混合驻留 1895877834 字节。超时仍计失败。已加独立冷启动 --cold-limit 180，热态期限不变；临时组内共享 CUDA 编译缓存，不跨测试组保留。4B 及 3×60s 对照进行中。

24.6.3/4 PARTIAL。engine246.select、local_ai.schedule/adaptive/diagnostics、pulse.reserve、monitor 设备卡与 /pulse 已接。仅用户确认后写入本地 compute-mode，下次启动生效，默认 legacy。自动与 GPU 优先先走单一主队列，不争显存。保留原先两服务、手选专家，32GB 不自动升级 9B。用户未切换。验证前 Routing 缺 select/preference，修后 test_246 6 项通过，round 74/74、studio 退出 0，adjacent 失败（旧的 3 参数 sample），已改为通过 slot 记录热态计时。新测试含 16004/32008 MiB、阈值、取消、切档、超时与安全回退，32GB 仅注入。
24.6.5 新四题 --fresh --rules 返回 [255,330,140,43]，退出 0。固定、保留与新题分列。24.6.6 已复现 setengah jam、suku jam 纯短语识别与完整 contract 均缺截止，今晚十一点半也缺时间。

24.6.3–6 回归。修正 sample 兼容性后 adjacent 70/70、round 75/75、studio 18.21 秒，均退出 0。planner.py、commands.js、dispatch.py、server.py、app.js 与 time245.json 增加短时长、标点、午夜与改稿，保留旧向量。python -B -m unittest test_245.Time、node test_245.mjs 返回 0；固定时钟浏览器预览、双击、三语临时库回读通过。24.6.7 开始。

24.6.7 PARTIAL。studio.py / studio.js / local_ai.single_generation 增加每稿固定写稿及审阅档位，禁止指定模型失败后冒充成功。A、B、C 测试含 4 分钟目标、否定、图表缺项和空页，test_246.Roles + test_245.Binding 五项通过，round 77/77，studio 退出 0。tools/daily246.py --help 退出 0。正在分批留存真实驻留与复核结果。

24.6.8 PARTIAL。重读执行书、24.5 验收、工作树，基线不变。首次校验 npm SRI 与 Google generation / MD5 成功，未固定清单时禁止切换。首次正式安装自动审批额度失败，指针不存在。用户再次授权且审批恢复，tools/gestures_246.py --install、--verify 均 0。node tools/gesture_offline.mjs 初次退出 1，回退仍是 SIMD。gestures.js 增加显式 nosimd 和释放后重跑 0，两个不同 WASM 各实际推理一张空帧，CPU XNNPACK，外部请求零。未打开摄像头。并行探针发现 Windows 临时目录锁，已对仅本次目录清理加限时重试。

24.6.8–9。真实资源 --self-test 临时根切换、损坏保护、回滚、重新导入通过。重复断网 SIMD 与 nosimd 退出 0。vision.py 改用 memory.free，core.js 与 vision.js、app.js 接入 640/1024 MiB 余量保护，暂停与重启。独立 voice 5/5；新增 30 次软件停播、合成相机测试通过但 studio 总退出 1，测试脚本误在不透明子帧写 localStorage。已限定顶层页面，未放宽沙箱，继续复验。

24.6.9 复验成功。studio 33.87 秒，真实浏览器临时库 61 条、30 次合成停播 p95 1.5 ms、拒绝、暂停与关闭均通过。round 81、adjacent 70、commands、check 退出 0。诊断发现日常探针精简环境漏了 PROGRAMFILES，nvidia-smi 报错，单独补此项后正常。保留设备限制并分开模型不可见与低内存。加速端口明确拒绝连接才允许同请求退回主服务一次，500、超时、取消不重发。已增加 --split-review 与恢复讲稿档位。24.6.10 开始，等待最终隔离指纹。

24.6.7 / 10 修复回合。4B GPU 三次独立审阅后出现 ResourceLimit。local_ai.release_after_stage 仅在收到已结束的本机结构化回执、独占主通道、归属一致、内存低时请求释放该实例中的同一模型，再重新测量，阈值未调整。Failover、Resources、Evidence 局部 12 项通过，计划重跑受影响的 round、coverage、all 和三次 4B 复核。

日常路径复验。c6#7 原策略与 #8 自动均退出 0。4B 主服务 CPU（显存 0），2B 动态端口实际混合（1895877834 字节），各答对临时 35 分钟；全新 GPU 缓存下首字分别 123.826 / 112.876 秒，不是热态。c6#2 第三步在 flight.design 选型被拦，已将独占且收到完成回执的释放检查接到课程规划，自动选择只对同档同上下文计入受管服务可复用 CPU 部分，CPU 回退仍独立验证。7 项相关局部测试通过。运行最终 round、adjacent、coverage、all、HUD 性能和复核对照。

24.6.10 首次 all 退出 1，17 个子命令通过后 hud 的 reduced motion should settle 失败。tools/check_hud.mjs 增加固定 100 与 3500 ms 重绘断言，独立 hud 退出 1，稳定复现。根因是静态模式重绘仍取时间驱动的空闲粒子步长，且延迟 WebGL 就绪会发不必要的重绘。core.js 固定静态粒子密度，保留此前像素断言并追加跨阈值检查，重新跑 HUD / all。跨年四个时区偏移 Python 与 JS 各 8 项通过。

24.6.10 继续。静态绘制跨空闲阈值的固定用例已通过，但原始 540 ms 对照在独立 hud 中又间歇失败。加入仅失败时输出的帧尺寸与时间追踪。三次跟踪回归和临时副本连续 9 次重载通过，暂不把间歇现象评为已根治。d6 混合讲稿三次完整复核退出 0。4B 课程三步检查通过但后采样时已卸载、工具退出 2，故不当成 GPU 对照通过。flight.design 调整为读完关闭回复、记录驻留后再释放，仍在同一排他槽内。已重新通过相关 7 项局部测试。
