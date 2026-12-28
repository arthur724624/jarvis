# Round 15 · 推理、时间与资源

基于 5de7eda 加本机工作树。复测用 `python -B tools/isolated.py quick`。

|项目|状态|入口与测试|证据、限制及下一步|
|---|---|---|---|
|R15.1|PARTIAL|planner.contract / verify、app.js、commands.js，node test_genesis1524.mjs · quick|两端32向量，三种75分均落临时库，改口只澄清。手工改动须另确认，旧兼容入口没有同等证据绑定|
|R15.2|PARTIAL|flight.design 原文校验 · quick|限制额外必填作者或标题，比例校验保留。语义误判、长文和纠正仍待查|
|R15.3|PARTIAL|pulse.slot、local_ai.budget · quick|队列24，异常驻留量拒绝计入，4B阈值5200不变。保留原预留和饥饿防护，仍缺多负载趋势|
|R15.4|PARTIAL|server.py、monitor.js 响应诊断 · quick|预填充、生成、排队、加载和首字。未单列全部工具及检索耗时|
|R15.5|FAIL|test_genesis1524.Intent、Readback，tools/compare_local.py --deep --managed --diagnostic · quick|4B 单批6/6，2B仍把75误为90。2B热态12次8对，p95 2052ms。试加分数计算指令仍4错、p95 2291ms，撤回该实验。复杂任务84571ms，未缩短30%|

隔离 check 拒绝越界，coverage 基线203项，198通过5跳过，固定29模块4840/6955。quick 207项，202通过5跳过，后增回读测试单独5/5。路由200+50+24全过。4B独立CPU实例启动前6015 MiB，可用最低采样2549 MiB，权重2934 MiB，VRAM加载0，首字8.420/1.047/1.212/1.168/1.104/1.089秒。6次尝试，无拦截或报错，正常卸载，无需补测。历史分批见RELEASE。未关闭间歇HTTP 500问题。

2B --fast --managed --diagnostic --profile --windows 1，6次4对，2错0拦截，60秒热态12次8对4错，首字p50/p95 979/2052 ms，最低3417 MiB，正常卸载。目标2000 ms未过。模型题组只有3条。

分数换算通用提示词实验只修改探针，不改变预期值或产品规则。首次可用 2562 MiB，低于 3100 MiB，未加载。内存恢复后 6 次回答有 2 错，同一题两位分别报 90、150，热态 12 次 8 对，首字 1313/2291 ms，最低 2579 MiB。与原提示相比没有改善，撤回实验。工具与模型结果分列，不能用最终规则掩盖裸模型失败。
