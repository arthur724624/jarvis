# Round 21 · 汇报空间与离线手势

基于 5de7eda 加本机工作树。复测用 `python -B tools/isolated.py genesis`。

|项目|状态|入口与测试|证据、限制及下一步|
|---|---|---|---|
|R21.1|PARTIAL|spaceDesk、course.validated · genesis|新增汇报并排和仅讲稿演示。演示清除无关面板，但非操作系统隐私隔离，外屏未测|
|R21.2|PARTIAL|space.showStep · genesis|原有选择和来源联动通过，课程进入时再查版本。长时间开窗过期需重开|
|R21.3|BLOCKED|server.gesture_asset、gestures.html · genesis|缺少本地包，拒绝开麦克风或相机前加载，未下载。路径和被改资源测试通过。实际冷启动缺包|
|R21.4|PARTIAL|gestures.js、handFilter · genesis|去掉左右手分数及固定 1 分，使用 tracked 布尔门控和尺度、21点范围和连续帧稳定门槛、平滑与迟滞。合成抖动、镜像、丢手、换手和越界通过。手势只能调整布局。相机未验|
|R21.5|PARTIAL|tools/check_genesis.mjs · genesis|Chrome 100次开关强制GC前后均1236节点、255监听器、2文档，JS 堆 4337924→4422136 字节，关联流 0→0，未量物理句柄与实机流。20次切换、权限拒绝、窄屏通过|

手动安装仅供已取得合法资源的用户。把 @mediapipe/tasks-vision 0.10.14 的 vision_bundle.mjs、wasm/vision_wasm_internal.js、wasm/vision_wasm_internal.wasm、wasm/vision_wasm_nosimd_internal.js、wasm/vision_wasm_nosimd_internal.wasm 及对应 hand_landmarker.task 放在 .local-ai/gestures。另提供 manifest.json，version 为 0.10.14，license 记录实际包和模型的许可，六个相对文件名分别对应可信来源的 SHA-256 小写十六进制。自行生成哈希不能证明来源可信。每项限制 24 MB。此机未找到已安装副本，实际许可、体积和校验和待核对。移走该目录即禁用，不影响键鼠。
