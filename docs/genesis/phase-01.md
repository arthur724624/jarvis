# 01 稳定性与只读自检 · PARTIAL

## 第三轮增量 · PARTIAL

在推理入口、等待队列和实际发包前复查服务停止信号，避免停服后发起下一次请求。端口冲突与既有监听进程隔离由 lifecycle.py 测试。

本机绑定保留 Windows 独占端口，免反向地址查询，避免首页静态资源读取注册表。启动本机 AI 前检查停止状态。故障暂停与取消覆盖模拟服务，20 次冷首页 p95 502 ms。仍需补真机主动停止、异常退出和开机全链路。 [复现与记录](ROUND3.md)

以下为历史验收记录。

启动脚本 → server.py 主线程独占回环 HTTP → setup → agents.Queues（守护线程）→ 按需本地 Ollama。页面心跳 → companion 停止后台语音，失联且已开启才由提醒轮询启动。关闭浏览器不关服务。Ctrl+C → watch.stop 唤醒交通、安全、提醒线程 → 限时等待 → 停监听、关闭 HTTP → atexit 回收自有语音、模型。任务未完成时需检查持久化设置。

1. PARTIAL tools/lifecycle.py 双启动曾双监听且超时，Windows 独占绑定后通过。重复 HTTP 进入、无关端口保留、test_reminders 单次触发通过。local_ai.stop 超时原会跳过第二个进程，已用模拟子进程验证强停及继续清理。未真机关桌面窗口或跟踪 GPU 后代进程。
2. PASS monitor.js → /pulse health（沿用 Host、Origin 和请求头）→ 五项只读探测。tools/check_ui.mjs 验证缺模型，test_genesis.Stability 从两项错误到 3/3，涵盖离线、坏文件、模拟拒写和解密异常、Windows 合成 DPAPI 恢复。文件头检查不诊断密文内部。
3. PASS python -B tools/regress.py --integration，改前单测 84 收集跳过语音 1，改后 86 收集跳过 1，随后补恢复单测单跑。Node 命令与项目、两组浏览器通过。分类 200+50、独立 24、seed 2017184683 排程和时间线各 120 全过。历史 native 缓存不是新测。参数、执行及验证仅覆盖各单测与模拟端到端，不计算真实操作成功率。

Windows Python 3.15 临时副本、无模型，tools/lifecycle.py --single 对比整合脚本，毫秒 p50/p95。冷 HTTP 首页 n3 587.32/1098.87 → 572.11/1113.51，热 intent n30 15.41/16.95 → 14.97/21.13，关停 n3 530.08/538.59 → 118.26/129.32。主循环轮询从 500 改 100 ms，空闲唤醒增加，RAM、模型首字与首屏绘制未测。

继承 STATUS.md 的基线与撤销流程。除上列数字外性能未测。

## 第二轮 Phase 01 · PARTIAL → PARTIAL

空模型轮询原有固定 1 s 等待、终止超时后漏收子进程，Lifecycle 两项先失败后修复。local_ai.installed 单次查询，companion 仅回收自建监听，server 退出有界等待后台线程。test_round2 9/9。tools/lifecycle.py 隔离重复启动、异服务占端口、断开客户端后仍可访问，队列归零。3 次空闲工作集 37.25–38.27 MiB，负载后 37.83–38.19 MiB。冷、热分类、关停 p50/p95 ms 为 1144.08/1662.61、15.28/24.58、143.45/157.32。新增 /deadline 预览 30 次 39.78/42.92。冷启动变慢，关停尾延迟下降；仪表和负载变化、小样本不足以归因。仍需真实监听开关、进程树长测。
