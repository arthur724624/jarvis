# Round 18 · 汇报草稿与可核实发布

基于 5de7eda 加本机工作树。复测用 `python -B tools/isolated.py studio`。

|项目|状态|入口与测试|证据、限制及下一步|
|---|---|---|---|
|R18.1|PARTIAL|studio.outline、courseDesk、flight.config · studio|聊天或知识库选择课程与两份资料。复用指挥舱单步彩排。英文先摘编原文，非完整自主撰稿。跨重启暂存不足|
|R18.2|PARTIAL|studio.handle、flight.handle · studio|确认限五分钟，版本重查，事务发布和按 ID 回读。复现撤销后再次确认重复写入，加入仅存随机编号的 retired_flights_v1，撤销及移除后旧请求均拒绝，Studio 5/5。并发确认恰好一项，撤销、过期和撤权拒绝。重启仅查账|
|R18.3|PARTIAL|studio.js、flight.save · studio|修改时间与稿长旧卡失效，确认前有目的和撤销说明。关闭页面丢失未保存草稿|
|R18.4|PARTIAL|tools/check_studio.mjs、test_genesis1524.Studio · studio|隔离Chrome第一次配置路径错误，分开系统临时区与用户目录后发现改口时初始化顺序错误，修后退出0。导出重读、无日历写入、临时库事务回滚通过，未测真实断电|

临时格式资料和时钟，未调用真人或联网。python -B tools/isolated.py round 另验并发、丢回执查询与旧票据。

修改表单后立即撤掉旧确认，重新预览生成同一草稿的新修订和新票据。Chrome 从聊天改口后检查 v2，1920×1080 模拟 125% 和 150% 根节点缩放，最初关闭按钮越界，限制对话框高度后实测顶部 101.59 和 106.59 px，可正常点击。另验证课程周末静默和前台提示开关。旧测试 test_atomic 的注入原先复用刚撤销的 ID，新逻辑会先拒绝该 ID。保留原回滚场景，以新操作 ID 检验第二行插入触发 transaction 错误，另加旧 ID 必须拒绝的断言。
