# 03 推理与独立复核 · PARTIAL

1. PASS agents.collaborate 原先直接标一致，现按结论、依据、假设和疑点提示两个角色，禁工具、独立输出上限 2400 字，单通道顺序执行。reasoning.py 倒推纠正两个 14:55 为 14:15，缺时段先问。不能验算的共识标待核实。解释打开应用归引用。
2. PARTIAL server.py、pulse.py 让自动模式在拥堵或 9B 连续三次首字慢时检查已装 4B。保留手动模式及固定算法。容量、首字前回退、半途异常不重播有测试。尚无完整来源校验、模型取消压测。
3. PARTIAL test_genesis.Review 新七组与 250 条和独立集做文本去重，规则 7/7，未证明模板完全隔离。模拟共同错误纠正 1 例。真实模型、参数、误执行、单双角色资源对比未测。沙箱内 DPAPI 失败，外部临时库 python -B -m unittest test_genesis.Review test_next test_pulse test_jarvis 67/67。独立评测同 01。

继承 STATUS.md 的基线与撤销流程。除上列数字外性能未测。
