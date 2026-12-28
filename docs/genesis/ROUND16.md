# Round 16 · 语音所有权与打断

基于 5de7eda 加本机工作树。复测用 `python -B tools/isolated.py voice`。

|项目|状态|入口与测试|证据、限制及下一步|
|---|---|---|---|
|R16.1|PARTIAL|app.js startListening、offline.finish · voice|Whisper 首次授权后按住 Ctrl+空格，单次、持续、停止及网页锁。后台音色独立，IME 冲突待验|
|R16.2|PARTIAL|assistants.safeSpeech、local_speech.spoken_text · voice|过滤敏感行、链接、代码。合成轻声和双讲通过，未验真人语种切换|
|R16.3|PARTIAL|app.js stop / interruption，node test_genesis1524.mjs · voice|改口后半句填入空白草稿，隐藏暂停，未在蓝牙实机验证|
|R16.4|PARTIAL|monitor.js、test_voice.py · voice|独立5/5，队列30次p50/p95均低于本次计时分辨率显示0ms，不是物理静音。手工登记仅本页，真人n=0|

独立语音覆盖192/550。合成音频通过，未切换真实设备。
