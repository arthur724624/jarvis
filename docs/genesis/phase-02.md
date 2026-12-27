# 02 任务证据与倒排提醒 · PARTIAL

## 第三轮增量 · PARTIAL

网页单条提醒沿用操作编号。版本 2 凭据补核工时、进度、预留与通勤。响应诊断可人工结束已核对的未知操作，不再执行。测试含双击、旧编号、未知结果重新提议及重启。

写入与摘要同事务，重启独立核对标题、时间、完成状态，缺少可信摘要时保持未知。已通过改名、依赖变化、停止、重复及临时库恢复检查。外部设备回执丢失后只能先人工确认。 [复现与记录](ROUND3.md)

以下为历史验收记录。

1. PASS 指定报告句通过 app.js → /deadline → dispatch.Book 及 dialogue.py 共用待确认槽。60 秒一次性随机 ID，重查冲突后事务写入，独立连接读回。tools/check_ui.py --smoke 验证 14:15 预览及取消。
2. PARTIAL test_genesis.Execution 两项从缺接口到通过。模拟返回前断电，重启后旧 ID 拒绝且重提识别同标题同时间。未提供跨日持久写意图账本，仅检查待办到期点。missions.py、agents.py、workspace.js 实现只读有序依赖、12 步限制、失败累计上限、600 秒协作式预算、输入与 TTL 缓存、步骤证据和复查采样。未实现通用动态重排、强制打断阻塞调用和独立权限拒绝演练。
3. PARTIAL 未知工具、环、超长和合法组合有测试。旧桌面动作改口与跨通道取消尚未全面绑定服务端票据。python -B -m unittest discover -p "test_*.py" 收集 89，88 过，跳过 1。无新增表。

继承 STATUS.md 的基线与撤销流程。除上列数字外性能未测。

## 第二轮 Phase 02 · PARTIAL → PARTIAL

dispatch.operations_v1 用票据摘要、参数摘要、路由、期限、状态和关联提醒 ID 记录。倒排与记录同事务提交。网页 desktop/action/home 先持久化 unknown，确认结果区分 sent 与 verified，中断后核实旧请求只作标记，不重发。missions 拒绝非法依赖、丢弃超时结果及失效下游，agents 修复旧缓存键失配，语音处理确认过期。test_round2、test_genesis.Execution、test_flight 共 23 通过（沙箱 DPAPI 失败 9 项在隔离环境复跑），补人工核对后 5/5。模拟确认前取消、动作中异常、写后读回失败。仍需普通语音应用启动、跨端在途取消与多步骤统一流水，无法撤回已送达动作。

### 第二轮补验

网页多步操作现关联 step_links_v1 及 stopped_v1，普通提醒和语音计算器、记事本也接入。Effects + Execution 7 项通过，明确停止后重新启动不继续后续步骤。tools/check_ui.py --round2 验证重复批准被拒，只有一条提醒。
