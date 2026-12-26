# 05 按项目恢复与删除一致性 · PARTIAL

工作台近期上下文在进程内，长期事实、事件、项目和经验在 entries，文档在 sources/passages，向量在 vectors，持久检查点在 agent_jobs。本轮沿用现有 reviewed，不复制历史内容。
1. PASS app.js → server.py /resume-project → semantic.resume 按当前角色、项目和本机日期取最近记录及持久步骤。两个 Dashboard、无向量、跨角色及未选项目测试通过。只展示，不重放。
2. PARTIAL 原向量失败回退会返回期间已删除的记录。修复后重新核对 ID、内容与范围，手动检索传角色项目。编辑删除时清当前网页会话，原备份仍可能有旧值。无历史修订表、跨标签缓存清理和历史任务内容抹除。
3. PARTIAL test_upgrade.test_trips 模拟交通，完整改期、静默与跨重启去重未验收。python -B -m unittest test_genesis.Recall test_jarvis.Suite.test_memory_scope_and_schedule test_jarvis.Suite.test_semantic_cache test_upgrade 首次 1 失败。修正 Phase 03 agents.py 角色准备串行导致的同步等待，保留 pulse 单通道推理后 14/14。tools/check_ui.py --smoke 通过。

继承 STATUS.md 的基线与撤销流程。除上列数字外性能未测。
