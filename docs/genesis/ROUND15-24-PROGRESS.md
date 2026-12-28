# GENESIS 15–24 续做记录

起点 main 5de7edaa2d8867bb18d1a26b395f976cc50667dc 加未跟踪的用户执行书。初查两份 diff 为空。以下结果以本地增量工作树为准。源码快照 .local-ai/round15-before-5de7eda.zip 已用 zipfile -t 核验。停服后只在空目录展开并对比源码，不覆盖资料，不重发结果未知的操作。

|编号|状态|实现与验证|证据、边界与下一步|
|---|---|---|---|
|R15.1|PARTIAL|planner.contract / verify、app.js、commands.js，node test_genesis1524.mjs · quick|两端32向量，三种75分均落临时库，改口只澄清。手工改动须另确认，旧兼容入口没有同等证据绑定|
|R15.2|PARTIAL|flight.design 原文校验 · quick|限制额外必填作者或标题，比例校验保留。语义误判、长文和纠正仍待查|
|R15.3|PARTIAL|pulse.slot、local_ai.budget · quick|队列24，异常驻留量拒绝计入，4B阈值5200不变。保留原预留和饥饿防护，仍缺多负载趋势|
|R15.4|PARTIAL|server.py、monitor.js 响应诊断 · quick|预填充、生成、排队、加载和首字。未单列全部工具及检索耗时|
|R15.5|FAIL|test_genesis1524.Intent、Readback，tools/compare_local.py --deep --managed --diagnostic · quick|4B 单批6/6，2B仍把75误为90。2B热态12次8对，p95 2052ms。试加分数计算指令仍4错、p95 2291ms，撤回该实验。复杂任务84571ms，未缩短30%|
|R16.1|PARTIAL|app.js startListening、offline.finish · voice|Whisper 首次授权后按住 Ctrl+空格，单次、持续、停止及网页锁。后台音色独立，IME 冲突待验|
|R16.2|PARTIAL|assistants.safeSpeech、local_speech.spoken_text · voice|过滤敏感行、链接、代码。合成轻声和双讲通过，未验真人语种切换|
|R16.3|PARTIAL|app.js stop / interruption，node test_genesis1524.mjs · voice|改口后半句填入空白草稿，隐藏暂停，未在蓝牙实机验证|
|R16.4|PARTIAL|monitor.js、test_voice.py · voice|独立5/5，队列30次p50/p95均低于本次计时分辨率显示0ms，不是物理静音。手工登记仅本页，真人n=0|
|R17.1|PARTIAL|agents.setup / attributes，workspace.addDetails · round|增量迁移 v17，凭据规则、创建时间与到期停用。老记录时间未知。需更多凭据格式|
|R17.2|PARTIAL|app.js usableMemory · round|问来源、修改范围与语言、删除上一条按当前角色和项目过滤。自然语言指代仅处理最近记录|
|R17.3|PARTIAL|semantic._rows、agents.recall、server.active_note · round|召回、项目恢复与偏好回退过滤停用及过期项。旧导出、备份、历史生成的正文不会自动擦除|
|R17.4|PARTIAL|test_genesis1524.Memory · round|2次指定项目取值均正确，越界0，停用、过期、删除均无结果，拒绝并发旧版，注入中途迁移失败回滚。复现在途删除仍返回完成，新增队列版本重查和失效暂停，Memory 3/3。普通流式聊天的历史文本仍可能保留|
|R18.1|PARTIAL|studio.outline、courseDesk、flight.config · studio|聊天或知识库选择课程与两份资料。复用指挥舱单步彩排。英文先摘编原文，非完整自主撰稿。跨重启暂存不足|
|R18.2|PARTIAL|studio.handle、flight.handle · studio|确认限五分钟，版本重查，事务发布和按 ID 回读。复现撤销后再次确认重复写入，加入仅存随机编号的 retired_flights_v1，撤销及移除后旧请求均拒绝，Studio 5/5。并发确认恰好一项，撤销、过期和撤权拒绝。重启仅查账|
|R18.3|PARTIAL|studio.js、flight.save · studio|修改时间与稿长旧卡失效，确认前有目的和撤销说明。关闭页面丢失未保存草稿|
|R18.4|PARTIAL|tools/check_studio.mjs、test_genesis1524.Studio · studio|隔离Chrome第一次配置路径错误，分开系统临时区与用户目录后发现改口时初始化顺序错误，修后退出0。导出重读、无日历写入、临时库事务回滚通过，未测真实断电|
|R19.1|PARTIAL|vision.review、live · studio|原单窗口跟随加五分钟截止，手工图片和单帧可裁剪后分析。未验证实体锁屏|
|R19.2|PARTIAL|knowledge.sections、vision.safeLine · studio|PPTX 限制路径、页序、宏与解压量，按关系找备注，空白页明确未读。敏感 OCR 文字遮挡，不能保证检测所有凭据|
|R19.3|PARTIAL|studio.outline、vision.review · studio|标明文件、区域与页码。原有监测仅报告变化，未实现多屏精确定位|
|R19.4|PARTIAL|test_genesis1524.Documents、tools/check_studio.mjs · studio|空白页原先静默丢失，修后 Chrome 真实导入、Markdown 下载和回读通过。node test_genesis1524.mjs 两种比例换算通过。实体屏幕未采集|
|R20.1|PARTIAL|advice.inbox、workspace.insights · round|工作状态或简报入口，按需、无模型、不自动播报。已有系统告警开关独立|
|R20.2|PARTIAL|advice.collect、preferences · round|五类事件，临时库验证到期、资料撤销、压力时效和版本键。已接课程周末静默、前台明确开启、安静时段、每日最多三次。手机联动待验|
|R20.3|PARTIAL|app.js 早间简报 / 晚间收尾 · round|前三条及依据、稍后30分钟、关闭与恢复。晚间优先补资料，早间优先出发。未针对个人习惯学习|
|R20.4|PARTIAL|test_genesis1524.Brief · round|4/4，重复10次、安静跨午夜、周末规则、日限额、过期剔除。未统计独立误报和漏报，未测跨时区休眠|
|R21.1|PARTIAL|spaceDesk、course.validated · genesis|新增汇报并排和仅讲稿演示。演示清除无关面板，但非操作系统隐私隔离，外屏未测|
|R21.2|PARTIAL|space.showStep · genesis|原有选择和来源联动通过，课程进入时再查版本。长时间开窗过期需重开|
|R21.3|BLOCKED|server.gesture_asset、gestures.html · genesis|缺少本地包，拒绝开麦克风或相机前加载，未下载。路径和被改资源测试通过。实际冷启动缺包|
|R21.4|PARTIAL|gestures.js、handFilter · genesis|去掉左右手分数及固定 1 分，使用 tracked 布尔门控和尺度、21点范围和连续帧稳定门槛、平滑与迟滞。合成抖动、镜像、丢手、换手和越界通过。手势只能调整布局。相机未验|
|R21.5|PARTIAL|tools/check_genesis.mjs · genesis|Chrome 100次开关强制GC前后均1236节点、255监听器、2文档，JS 堆 4337924→4422136 字节，关联流 0→0，未量物理句柄与实机流。20次切换、权限拒绝、窄屏通过|
|R22.1|PARTIAL|studio.enrich / propose、courseDesk · studio|明确点击后串行三段，FRIDAY 先读可读页，再由 JARVIS 独立写稿。标记同模型和原文，尚未在真实课程全流程验证|
|R22.2|PARTIAL|studio.inspect_report、flight.design · studio|复算词差、评分项、页码和来源。附加必填字段最多纠正一次。已接回读初稿摘要校验、逐页复查和否定保护，使用替身验证，真实稿未通过|
|R22.3|PARTIAL|studio._pending、studio.js · studio|有界草稿32份，确认五分钟，每稿最多4次模型请求。中断保留原稿，成功复核在本页重用。没有跨重启模型断点|
|R22.4|FAIL|test_genesis1524.Review、check_studio.mjs · studio|缺引用、错误合计、虚构要求及不存在页拦截，断线仍可导出、并排查看。Review 5/5。真实2B草稿含无依据陈述，拦截后原稿保留，真实任务 FAIL。未量独立误报率|
|R23.1|PARTIAL|server.py 单实例、DesktopHud.cs、watch_service · ui|保留启动器与最多三次延迟重试，未改系统设置。server.py --safe-mode 离线静态文件和内存 FTS 自检通过。未做托盘实机|
|R23.2|PARTIAL|app.js sleep / 恢复中心 · ui|休眠清理草稿和待播提示，核实入口可查看旧回执、诊断和队列。系统锁屏和真休眠待验|
|R23.3|PARTIAL|personal.LivePair、live.js · ui|服务端单活、一小时截止及25秒空闲上限，选中任务范围和事务版本。模拟旧会话、重复、超时均拒绝，离线文件仍为独立人工确认流程|
|R23.4|PARTIAL|tools/check_ui.py · ui|模拟灯具和回读通过，无真设备。Android 另见总表|
|R23.5|PARTIAL|test_genesis1524.Mobile、tools/check_ui.py · ui|首次麦克风计时诊断按钮失效，修复统计函数重名后完整UI退出0，WebRTC真实本机浏览器对、语音替身、权限和撤销通过|
|R24.1|PARTIAL|tools/isolated.py、tools/regress.py · check / quick|白名单临时目录、越界拒绝、分组与 JSON 摘要。缺依赖非零退出。硬件、真人、模型和长测分开。只覆盖列出的环境组合|
|R24.2|PASS|tools/isolated.py all / adjacent / studio / round|隔离整合 242.53 s 退出 0，231 项含独立语音 5 项。相邻 70/70。新增崩溃和恢复后专组 30/30。仅指规定的可用隔离回归命令|
|R24.3|PARTIAL|tools/lifecycle.py、tools/profile_genesis.mjs · cold / scenes|20 次冷启动，首页 509.03/564.95 ms。1366×768 短测及 1080p 缩放，详见 HUD24.md。缺持续和真机数据|
|R24.4|PARTIAL|core.js、workspace.js · scenes / collab --smoke / background --smoke|两组低耗 p95 回退，启动错峰及缓存波形后短测 73→63 ms/s，需持续复核。最小化无重绘，恢复有绘制。缺物理 GPU、长时趋势|
|R24.5|PARTIAL|test_genesis1524.Crash、Restore、test_genesis914 · round / coverage|事务前及回执前子进程强退，0 条和 1 条。DPAPI 新目录恢复、HTTP 对账通过。故障注入矩阵见总表，物理断电未测|
|R24.6|FAIL|tools/line_coverage.py · coverage / voice / studio|末次汇总 29 模块 5058/7221，新模块 371/393。未达 90%。独立盲测 0/1000，模板 BLIND24.md。未启动长稳|
|R24.7|PARTIAL|ROUND15-24-ACCEPTANCE.md、RELEASE.md · git diff --check|本机试用，阻止发布。原启动器的真实窗口、系统锁屏、实体设备及持续测试待验|

## 最后接续位置 · 2026-12-28

R24.1 本机开发版。已执行到 R24.7。[总验收与回退](ROUND15-24-ACCEPTANCE.md) · [机器记录](ROUND24-RESULTS.json) · [性能](HUD24.md) · [盲测模板](BLIND24.md)。46 个编号，1 PASS、41 PARTIAL、1 BLOCKED、3 FAIL。整合退出 0，末次 quick 233 项有 5 项独立语音跳过，独立语音另跑 5 项通过。未启动真实用户实例、真实录制、设备操作或长测。

优先复核 R15.5、R22.4、R24.6。先运行 `python -B tools/isolated.py quick`，之后使用未参与调优的合成材料及受限本机模型探针。2B 对分数时间仍错，当前规则保底，复杂任务未提速。真稿无依据的内容被拒绝，不能松绑或用虚构内容凑字数。R21.3 等待可信离线资源。未核实写入只查账。已复现并修复撤销重放、旧记忆迟到、缩放关窗、否定丢失。原始样本、错误和限制保留在分卷。
