# Round 20 · 可关闭的建议收件箱

基于 5de7eda 加本机工作树。复测用 `python -B tools/isolated.py round`。

|项目|状态|入口与测试|证据、限制及下一步|
|---|---|---|---|
|R20.1|PARTIAL|advice.inbox、workspace.insights · round|工作状态或简报入口，按需、无模型、不自动播报。已有系统告警开关独立|
|R20.2|PARTIAL|advice.collect、preferences · round|五类事件，临时库验证到期、资料撤销、压力时效和版本键。已接课程周末静默、前台明确开启、安静时段、每日最多三次。手机联动待验|
|R20.3|PARTIAL|app.js 早间简报 / 晚间收尾 · round|前三条及依据、稍后30分钟、关闭与恢复。晚间优先补资料，早间优先出发。未针对个人习惯学习|
|R20.4|PARTIAL|test_genesis1524.Brief · round|4/4，重复10次、安静跨午夜、周末规则、日限额、过期剔除。未统计独立误报和漏报，未测跨时区休眠|
