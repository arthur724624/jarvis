# 04 语音交接与取消 · PARTIAL

1. PASS test_genesis.Speech 原把明天三点直接排在 03:00，现 dialogue.py、app.js 要求澄清。模拟两角色切换、RAM 和取消后确认不可写。desktop.js 新增停止短语。local_speech.py 最终解码提供校园词提示。
2. PARTIAL 页面确认监听 → Web Locks 同源互斥 → 心跳停止后台 → 识别。offline.js 丢弃乱序旧转写，duplex.py 清理旧部分结果。monitor.js 显示最近唤醒及声音降级。Chrome tools/check_ui.py 合成轨、旧模型打断、停止释放通过。Node 命令及语法过。语音环境 python -B test_voice.py 1/1，合成轻声、80ms 延迟回声、双讲与声纹过滤。无 Web Locks 环境不互斥，跨浏览器、设备切换、真实多说话人和断网接管未验收。
3. BLOCKED 未开真实麦克风，未测每小时误唤醒、实际停播和首段 p95。300ms 和 1.5 秒是目标。

继承 STATUS.md 的基线与撤销流程。除上列数字外性能未测。
