# Round 24 · 综合验收与回退

基于 5de7eda 与本地差异。命令统一以 `python -B tools/isolated.py` 开头。PASS 仅针对该行明确限定的命令或断言。分项以[总表](ROUND15-24-ACCEPTANCE.md)为准。

|项目|状态|入口与复测|证据、限制及下一步|
|---|---|---|---|
|R24.1|PARTIAL|tools/isolated.py、tools/regress.py · check / quick|白名单临时目录、越界拒绝、分组与 JSON 摘要。缺依赖非零退出。硬件、真人、模型和长测分开。只覆盖列出的环境组合|
|R24.2|PASS|tools/isolated.py all / adjacent / studio / round|隔离整合 242.53 s 退出 0，231 项含独立语音 5 项。相邻 70/70。新增崩溃和恢复后专组 30/30。仅指规定的可用隔离回归命令|
|R24.3|PARTIAL|tools/lifecycle.py、tools/profile_genesis.mjs · cold / scenes|20 次冷启动，首页 509.03/564.95 ms。1366×768 短测及 1080p 缩放，详见 HUD24.md。缺持续和真机数据|
|R24.4|PARTIAL|core.js、workspace.js · scenes / collab --smoke / background --smoke|两组低耗 p95 回退，启动错峰及缓存波形后短测 73→63 ms/s，需持续复核。最小化无重绘，恢复有绘制。缺物理 GPU、长时趋势|
|R24.5|PARTIAL|test_genesis1524.Crash、Restore、test_genesis914 · round / coverage|事务前及回执前子进程强退，0 条和 1 条。DPAPI 新目录恢复、HTTP 对账通过。故障注入矩阵见总表，物理断电未测|
|R24.6|FAIL|tools/line_coverage.py · coverage / voice / studio|末次汇总 29 模块 5058/7221，新模块 371/393。未达 90%。独立盲测 0/1000，模板 BLIND24.md。未启动长稳|
|R24.7|PARTIAL|ROUND15-24-ACCEPTANCE.md、RELEASE.md · git diff --check|本机试用，阻止发布。原启动器的真实窗口、系统锁屏、实体设备及持续测试待验|

- 详细 [HUD 测量](HUD24.md)、[独立评估规范](BLIND24.md)、[可恢复发布检查](RELEASE.md)。
- Windows 主环境 3.15.2。默认 quick 只跑纯逻辑和临时库等开发测试。all 增加已安装的独立语音运行环境、浏览器、Android 临时构建。短 HUD 场景使用 scenes、collab --smoke、background --smoke。受保护的 Windows 加密、浏览器与语音测试需在获准的隔离环境进行。回环专用模型探针不包含在 all，脚本默认不跑 168 小时长测。
- 历史中间回归失败包括草稿初始化顺序、麦克风计时同名函数冲突、缩放时关窗越界、撤销重放、删除后旧回复、否定被删以及旧回滚测试复用已作废编号。复现与修复见分卷，不能以最终回归覆盖历史模型失败。
