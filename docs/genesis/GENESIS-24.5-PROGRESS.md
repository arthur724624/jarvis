# GENESIS 24.5 · 续做记录

基线 main dae2c4b。开工 Git tracked 与 staged 差异均为空，仅新执行书。检查 server.py、index.html、tools/isolated.py、README、使用说明及上一轮分卷与总验收。Windows Python 3.15.2。隔离 --help、check 正常，round 30/30 退出 0 用时 16.78s，quick 233 中 228 通过 5 语音跳过，退出 0 用时 64.26s。测试不连生产实例。续做先核对差异，不重放未知操作。

每项以末次更新为准。隔离套件均以 python -B tools/isolated.py 开头，单项用 python -B -m unittest test_245.类名 或 node test_245.mjs。完整数据见同目录 ACCEPTANCE 和 RESULTS。

- 24.5.1 PARTIAL · planner.spoken_hours、commands.reminder、dispatch.Book.quote、server /intent /entries、app.edit 修复局部 sejam、无标题、改口和旧票据绑定。test_245.Time/Binding、test_245.mjs 41 条，含标题 Sejam、闰日、跨年、双击、范围和 30 秒后确认。studio 26.75s 通过，HTTP 40 项预览、浏览器三语确认与回读各一，未写入反例三句、改口九点半。quick 236 项 5 语音跳过退出0。语音真实重复包待验。
- 24.5.2 FAIL · local_ai.budget 异常驻留数据、server.local_chat 手选深度和 pulse.track / monitor 请求计时，test_245.Resources 与 test_round3 45/45。2B 原题 4/6，4B 6/6。course 同机 88417 ms 10/10，简短指令仅 9/10，错误引用，已撤回。保留题见验收。
- 24.5.3 PARTIAL · studio.outline/grounded 新增 B 和定位。test_245.Evidence 红灯为两题误放、一题误拦及 609 词。修正 60 字重叠和非 ASCII 后与 Review、Studio 12/12。A 不足、B 587/625，原文区间、指令、同名隔离。仅摘编，无任意改写保证。
- 24.5.4 PARTIAL · studio.enrich 缓存成功阶段，compare 收齐独立表和完整页，studio.js 保留原稿、局部决定及导出，compare_local --studio --sufficient。Freeze 同稿复点修前调两次，修后一次。13 缺陷及 14 对照由规则检验，真机同一 2B 两次 B 虽交付但复核字段无法确认，A 两次均拦下。studio 21.43s，首次复核 FAIL。后续以逐字引用和打乱顺序核对原页。2B 检查与索引矛盾，拦下。4B 首轮资源不足。限定单次生成、只重试就绪探测后，4B --studio --sufficient 退出 0，599 词，原文第 12 页，6/6 独立匹配，18473+24092+28862 ms，未写待办。
- 24.5.5 PARTIAL · server._guard_notes 及 app.js 记忆范围、vault.quarantine/--restore-review。Expire 修前两道屏障均漏，修后停止，恢复副本记忆停用。round 41/41 15.16s，adjacent 70/70 15.08s。旧历史和用户备份仍存在，跨端语音物理撤回不可证明。
- 24.5.6 PARTIAL · assistants.holdKey/finalPacket、listening、app 快捷键/授权/静音、monitor 真人七脚本。修前缺接口，Node 新增 30 次重复乱序、IME 和 F8 验证。voice 5/5，软件队列 n30 p50/p95 0.0/0.0 ms（测量精度），真人 n=0。
- 24.5.7 BLOCKED · server.import_gestures、gesture_root、app 设置、gestures 低分释放、vision.region。修前五坐标误接受整屏，现拒绝。Assets/Gestures 两项、Node 32 向量及手势，genesis 31.60s 工作台 100 次后 1238 节点、255 监听不增，media 0。缺全部本地包，真实多屏和摄像头未验。
- 24.5.8 PARTIAL · studio.park/resume、studio.js 恢复最小字段，先查回执再预览；companion.pause_voice 与 DesktopHud 恢复中心。修前缺 park 和 pause，Recovery/Crash/Brief/Mobile 9/9，studio 重载恢复 v3 一条彩排，未发外部请求，13.87s。C# 编译 14336 B，未启动真实托盘、锁屏或手机。
- 24.5.9 PARTIAL · core.partnerMesh、hud.wave、workspace 队列轮询和 profile_genesis 指标。cold --baseline/cold 各20次 p50 506/499 ms，p95 569/555 ms。scenes、collab --smoke 及 background --smoke 通过，最小化 0 绘制，恢复 72 个间隔。短测 eco 与 sleep 主线程波动，配对复测见验收。无原生 GPU 证据。
- 24.5.10 FAIL · 隔离回归已修复，固定口径未达 90%。真人盲测 0/1000，168 小时未授权。

24.5.1 修前 Time.test_contract 41 项中 t1/2/3/27/28/29/37 失败。JS 首项失败。预期 sejam setengah 为 90 分钟，实际无时间。

### 24.5.10 断点

检查 24.5.8 的完整工作树和验收后续做。已建立 tools/blind245.py 与 soak.rotate，Gate 2/2。server 及 index 同步至 R24.5，check_studio 严格匹配。测试新增跨项目历史、恢复后停用、版本指纹、标题不可作条件依据。第二次 B 报告出现文字和结构矛盾，4B 同样无法确认，已切换到逐字引用和打乱页序的证据复核，真机样本另记。下次先核实当前隔离 all/coverage、模型回读，禁止重发旧票据。

补充修复。Binding 发现篡改 effort 可通过，现绑定进度、工时、通勤、预留；Lease 发现快照期间过期仍返回、接续允许无版本旧值，补第二次验权及版本下限。单元 Lease 与 Mobile 3/3，Binding 3/3。ReleaseGate 3/3，故意失败的临时套件返回 1。Basis 排除仅标题的核对项后，course 10/10 共 83085 ms，未达速度目标。4B B 完整成功不抵消其他失败。正式回归结束前不得发布。

### 浏览器回归中断与修复

隔离 all 第一次 143.96 秒退出 1，源指纹 d04595255040。260 项 Python 未失败，tools/check_ui.mjs:294 等待「请先说」超时。相同结果编号被复用于不同短语，低置信度包还提前消耗了编号。test_245.mjs 新增同编号不同短语用例后复现。assistants.finalPacket 和 listening.onresult 改为先验证置信度、按编号与内容丢弃重复，保留倒序拒绝。Node 通过。接续先检查 ui 和 all 最新输出，再核对性能与报告。只在每次新隔离库重跑，不触发个人写入。

### 复核与收尾

修复后独立 ui 在 45.35 s 退出 0，源指纹 34e904b05bb1。Python 代码在覆盖率之后不变，只改了语音 JS 与 JS 回归。完整回归在该修改之后重新启动。HUD 更新前后配对执行 profile --scene eco、profile --scene sleep（基线加 --baseline），同一机器、不同临时目录。期间避免再发起真实模型测试。

### 24.5.3 单段修订及相邻验证

语音修复后 all 退出 0，22 个子组通过，共 230.97 秒。指纹 34e904b05bb1。仍有一处可单独处理的缺口。studio.propose 修前遇一句带「收入翻倍」前提的问题会拒绝整稿，revisionred 的 round 59/60，退出 1。现只在正文有逐字出处时允许剔除一个无依据的讨论问题，局部重算，同一版本不再推理。多处问题或改变正文事实仍拒绝，保留原稿。studio.compare 提供逐页词数供 studio.js 采纳并显示修订页。第一次验证出现夹具字段数不符，五分钟的 A 每页只请求三个字段，改用六分钟触发完整四个字段并保留全部断言。round 60/60，11.65 s，退出 0。studio 独立预览、导出和回读 16.15 s 退出 0。最后修改仅加强测试，指纹 dfbcfdabbb3e。待最终 all，不以先前结果替代。

### 24.5.2、24.5.10 续做

- 核实 dfbcfdabbb3e 整合输出，all 22 组退出 0，260.93 s。2B --studio 再次读 A，检查指出无明确来源页码。写稿无法安全修订，退出 1。无外部操作。以下变更另有指纹。
- Timing 修前空耗时包被填成四项零值，flight 没有分段计时，round 62 项一错一失败。pulse.timing/queued_ms、server._stream_model、flight.design、flight.js 以及 monitor.js 已区分缺失、真实零和无效值。排队、首个非空片段、载入、预填、生成、修订和请求标识可查看。round 62/62、adjacent 70/70 退出 0。
- Resources 修前空值、字典和字符串驻留列表导致错误选择 4B，round 三例失败。local_ai.budget 现在将无效清单视为不可用。补上同一驻留模型两条记录、8192 上下文的 3223/3224 MiB 余量边界、队列满和取消。b130fcf3a4e3 上 round 65/65、adjacent 70/70。coverage 268 项 263 通过，5 项跳过，5271/7444，未达 90%。
- 低耗、休眠和阅读 18 窗已采完，数据见验收。接续只读核对 --course 及完整 all，报告当前运行结果。不要重放任何旧回执。

### 复核模型单位错误

b130fcf3a4e3 的 all 退出 0，22 组通过，224.01 s。原课程工具十项通过仍有语义错误，Qwen 2B 将「演示占 70 分」转为「演示时长是否达到 70 分权重」。拆解、复核和故意遗漏计时为 40114、17701、14972 ms，模型失败不因脚本退出 0 消除。隔离 RubricUnits 的不同分值五个反例修前全部被放行。flight.check_units 按原目标和原始评分条款校验生成的时间单位，发现凭空新增时长或将分值换算为时间即保留原稿。未把 steps.minutes 当做约束。正反两组修后通过，tools/compare_local.py 在原有十项之上新增独立单位检查。接续时看新指纹的 round、adjacent、十一项真实课程、coverage 与 all。

### 24.5.9 补充并行测量

三窗口 × 两版本指挥模式，与真实 2B 抽取同时运行。两个浏览器命令均返回 0。2B 额外请求 48 个，32 对，16 错，退出 1。三轮首字 p95 为 1971、2111、2046 ms，最低采样余量 2119 MiB。检查桌面负载时不能采用只测界面的数字。模型已卸载，无外部写入。

### 评分语义与诊断收尾

98cea774be5c 的 round 67/67（20.42 s）、adjacent 70/70（10.82 s）。独立 2B --fast --managed --diagnostic --course 退出 0，保留原十项，新增评分单位，11/11。40326 + 18889 + 15345 = 74560 ms，未达 59200 ms。FRIDAY 指出来源、页码缺失时仍可能忽略计划中的相关文字，新增 flight.review_references 和 flight.js 对照提示。未改写意见、模型输入或计划内容。RubricUnits 新断言修前缺少接口，修后 3/3。回放虚构材料的真实回包做纯函数验证，原稿命中第 1、2 步，遗漏组无匹配。

### 最终源码指纹

cc5734788e7415fd65b4184be5fc5e8bcf190bab4cdfeaef4f3495ff6ab56f9c。独立空目录 prepare/fingerprint 复核一致。coverage 47.66 s 退出 0，271 项中 266 项通过，语音 5 项在独立解释器另验。固定 29 模块 5302/7475 = 70.93%，差 1426 行。覆盖率命令成功不等于发布达标。

### 最后检查点 · 2026-12-28

**整合 PASS，发布 FAIL。** 以 cc5734788e74 为最终源码指纹。python -B tools/isolated.py all 退出 0，22/22 组，224.48 s。Python 266 通过，5 个语音跳过后在专用解释器 5/5 通过，回归包含真实临时 HTTP、浏览器及 Android 构建。coverage 退出 0，未到 90%。测试后只更新报告。见 [逐项验收](GENESIS-24.5-ACCEPTANCE.md)、[机器摘要](GENESIS-24.5-RESULTS.json) 和 [手册](GENESIS-24.5-MANUAL.md)。

- 24.5.1、3、4、5、6、8、9 为 PARTIAL。24.5.2 和 10 为 FAIL。24.5.7 的本地推理为 BLOCKED。
- 恢复工作先核对 Git 状态、差异与上述指纹。若有新样本，先对照 2B 的六个分数时长样例与复核误报，再逐项对比。不要用相同题库继续调到满分。候选复测为 python -B tools/compare_local.py --fast --managed --diagnostic --course，答题检查与模型速度单列。
- 设备或许可待补。可信手势包、真人语音、实体手机和家居、外屏、锁屏、常驻、独立盲测及长测未完成。长测需另行授权。旧回执先查，再决定是否需要处理。不重放未知请求、确认或旧指令，不迁移个人库。
- 未暂存、提交、推送，保留用户根目录执行书。此前逐段断点为开发历史，优先采用本节和验收矩阵。
