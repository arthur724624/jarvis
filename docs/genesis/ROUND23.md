# Round 23 · Windows 与手机接续

基于 5de7eda 加本机工作树。复测用 `python -B tools/isolated.py ui`。

|项目|状态|入口与测试|证据、限制及下一步|
|---|---|---|---|
|R23.1|PARTIAL|server.py 单实例、DesktopHud.cs、watch_service · ui|保留启动器与最多三次延迟重试，未改系统设置。server.py --safe-mode 离线静态文件和内存 FTS 自检通过。未做托盘实机|
|R23.2|PARTIAL|app.js sleep / 恢复中心 · ui|休眠清理草稿和待播提示，核实入口可查看旧回执、诊断和队列。系统锁屏和真休眠待验|
|R23.3|PARTIAL|personal.LivePair、live.js · ui|服务端单活、一小时截止及25秒空闲上限，选中任务范围和事务版本。模拟旧会话、重复、超时均拒绝，离线文件仍为独立人工确认流程|
|R23.4|PARTIAL|tools/check_ui.py · ui|模拟灯具和回读通过，无真设备。Android 另见总表|
|R23.5|PARTIAL|test_genesis1524.Mobile、tools/check_ui.py · ui|首次麦克风计时诊断按钮失效，修复统计函数重名后完整UI退出0，WebRTC真实本机浏览器对、语音替身、权限和撤销通过|

关闭常驻在设置关闭唤醒、自启动，结束托盘界面后仍需在服务窗口 Ctrl+C。
