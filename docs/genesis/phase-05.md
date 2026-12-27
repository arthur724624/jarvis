# 05 按项目恢复与删除一致性 · PARTIAL

## 第三轮增量 · PARTIAL

浏览器验证主动保留上一版、保存后撤销、天气超时及无效响应提示。删除与历史撤销清理使用临时库验证。

工作台可生成带独立编号的同名项目。原项目字符串不变，历史重名不猜测归属。可选保留上一版并撤销，删除同时清除撤销数据。词法中英马同义回归 72/72、越界 0，未验证自然问题分布。 [复现与记录](ROUND3.md)

以下为历史验收记录。

工作台近期上下文在进程内，长期事实、事件、项目和经验在 entries，文档在 sources/passages，向量在 vectors，持久检查点在 agent_jobs。本轮沿用现有 reviewed，不复制历史内容。
1. PASS app.js → server.py /resume-project → semantic.resume 按当前角色、项目和本机日期取最近记录及持久步骤。两个 Dashboard、无向量、跨角色及未选项目测试通过。只展示，不重放。
2. PARTIAL 原向量失败回退会返回期间已删除的记录。修复后重新核对 ID、内容与范围，手动检索传角色项目。编辑删除时清当前网页会话，原备份仍可能有旧值。无历史修订表、跨标签缓存清理和历史任务内容抹除。
3. PARTIAL test_upgrade.test_trips 模拟交通，完整改期、静默与跨重启去重未验收。python -B -m unittest test_genesis.Recall test_jarvis.Suite.test_memory_scope_and_schedule test_jarvis.Suite.test_semantic_cache test_upgrade 首次 1 失败。修正 Phase 03 agents.py 角色准备串行导致的同步等待，保留 pulse 单通道推理后 14/14。tools/check_ui.py --smoke 通过。

继承 STATUS.md 的基线与撤销流程。除上列数字外性能未测。

## 第二轮 Phase 05 · PARTIAL → PARTIAL

Phase 04 check_ui 重跑通过，含合成设备变化、唤醒、打断、关闭。Phase 05 agents 增量增加 revision/revision_source，server 在事务中检查旧版本，app 广播不含原文的失效通知并提示历史任务副本，semantic 离线增加学费、截止、通勤同义检索，保留向量失效触发器和检索后权限复验。Memory + Recall 4/4，JM HomeVerse 同名分角色，每月改每年 RM10,000，离线 tuition 仅返新版，旧版本删除被拒，改期跨 setup 只提醒一次。不同所有者可区分；同名同所有者仍需独立项目 ID，实际多标签页并发、天气失效与静默跨日待验。

### 第二轮补验

后续已补跨午夜静默，Memory 3/3。check_ui.py --round2 验证两标签页编辑和删除同步。保留到期与安全提醒，天气服务实测待授权。
