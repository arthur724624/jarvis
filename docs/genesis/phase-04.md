# 04 语音交接与取消 · PARTIAL

## 第三轮增量 · PARTIAL

增强设备变化失效、后台取消、旧定时器隔离，识别向导按角色记录按键至命中时间。3 个独立语音用例与合成网页流程通过。真实唤醒、误唤醒、停播和蓝牙仍须授权。 [复现与记录](ROUND3.md)

以下为历史验收记录。

1. PASS test_genesis.Speech 原把明天三点直接排在 03:00，现 dialogue.py、app.js 要求澄清。模拟两角色切换、RAM 和取消后确认不可写。desktop.js 新增停止短语。local_speech.py 最终解码提供校园词提示。
2. PARTIAL 页面确认监听 → Web Locks 同源互斥 → 心跳停止后台 → 识别。offline.js 丢弃乱序旧转写，duplex.py 清理旧部分结果。monitor.js 显示最近唤醒及声音降级。Chrome tools/check_ui.py 合成轨、旧模型打断、停止释放通过。Node 命令及语法过。语音环境 python -B test_voice.py 1/1，合成轻声、80ms 延迟回声、双讲与声纹过滤。无 Web Locks 环境不互斥，跨浏览器、设备切换、真实多说话人和断网接管未验收。
3. BLOCKED 未开真实麦克风，未测每小时误唤醒、实际停播和首段 p95。300ms 和 1.5 秒是目标。

继承 STATUS.md 的基线与撤销流程。除上列数字外性能未测。

## 第二轮 Phase 04 · PARTIAL → PARTIAL

app.js 设备切换、心跳超时停收，释放前中止旧输入；offline.js 拒迟到识别；companion 拒乱序取消和 partial。monitor 增加 Hey Jarvis/Friday、混说、轻声、回声、双人、播放中改口 8 秒分组人工向导，负例整窗计数，不保留音频。Voice + Lifecycle 3/3。首次 check_ui 仍按旧文案定位且未选择 Friday，已调整为明确选中并核对角色，重跑见后文。未接真实麦克风、蓝牙或扬声器，误唤醒/24h、有效唤醒率及停播 p95 空缺。

### 第二轮补验

check_ui 选择 Hey Friday 后合成测试通过。语音解释器 3.12.16 下运行 test_voice.py 的两项合成测试通过，真实唤醒、误唤醒和停播时延未测。
