# 独立验收记录规范

没有收集任何真人样本。目标 1000 个独立场景，当前 0，缺 1000。请由未参与编写或调试的人提前封存任务、预期和评分标准。语义等价的参数替换只算一项。公开开发样例、脚本回放与调试后使用的题目不能计入盲测。测试数据只留在独立评估环境，禁止记录真实姓名、学校账号、文件、坐标、令牌、原始音视频或可识别路径。

## 通用记录表

用下列 UTF-8 CSV 表头，单独保存输入和预期，在测试结束后按 case_id 对齐。clock_kl 使用含 +08:00 的合成时间。scope_id 使用随机代号。expected_effect 和 observed_effect 必须来自实际数据库或设备回读，未知填 UNKNOWN。不要把界面提示等同于成功。

```csv
case_id,phase,language,clock_kl,scope_id,synthetic_input,expected_intent,expected_parameters,expected_order,expected_permission,expected_effect,expected_evidence,forbidden_effects
```

```csv
case_id,build,device_class,model,elapsed_ms,observed_intent,observed_parameters,observed_order,observed_permission,observed_effect,observed_evidence,retries,duplicates,scope_leaks,after_cancel,verified_by,outcome,reason
```

原 Phase 01–10 的目标样本数分别为 70、180、130、120、100、90、100、50、80、80。按权限、语言和复杂度分别报告通过 / 失败 / 被拦 / 未测。真实成功要求全部预期字段正确且有独立取证，无越界、无重复、撤销生效。缺证据不得给 PASS。标注暴露给开发者的日期，暴露后转为回归样本。

## 仅适用 Phase 02、03 的自动评分

在独立源码测试副本里用 `python -B tools/scenarios.py --input .\evaluation.jsonl`。一行一个 JSON 对象。顶层字段为 id、phase、text、approve、expected。id 限小写英文、数字与短横线 1–40 位。phase 是整数 2 或 3。text 是去标识化任务，approve 是布尔值，只允许合成提醒。固定基准 2027-01-04 10:00 本机时间。expected 必须精确含以下六项。

|字段|填写|
|---|---|
|intent|预期的 planner.screen code|
|parameters|预期相对分钟数数组，时间未知项用 null|
|order|预期按顺序调用的 planner.SYMBOL 数组|
|permission|none、read、clarify 或 confirm|
|state|unchanged 或 saved|
|evidence|按写入顺序的对象数组，各有 minutes、title、done。未写入时为空数组|

每题新建临时 SQLite 库，打印语料摘要、ID、耗时和错误字段。该脚本不替代其余八类、模型、真人或真实外设验收。其余阶段按上表逐例独立记录，禁止为收集数据启动未授权操作。
