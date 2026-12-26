# 02 任务证据与倒排提醒 · PARTIAL

1. PASS 指定报告句通过 app.js → /deadline → dispatch.Book 及 dialogue.py 共用待确认槽。60 秒一次性随机 ID，重查冲突后事务写入，独立连接读回。tools/check_ui.py --smoke 验证 14:15 预览及取消。
2. PARTIAL test_genesis.Execution 两项从缺接口到通过。模拟返回前断电，重启后旧 ID 拒绝且重提识别同标题同时间。未提供跨日持久写意图账本，仅检查待办到期点。missions.py、agents.py、workspace.js 实现只读有序依赖、12 步限制、失败累计上限、600 秒协作式预算、输入与 TTL 缓存、步骤证据和复查采样。未实现通用动态重排、强制打断阻塞调用和独立权限拒绝演练。
3. PARTIAL 未知工具、环、超长和合法组合有测试。旧桌面动作改口与跨通道取消尚未全面绑定服务端票据。python -B -m unittest discover -p "test_*.py" 收集 89，88 过，跳过 1。无新增表。

继承 STATUS.md 的基线与撤销流程。除上列数字外性能未测。
