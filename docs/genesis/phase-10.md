# 10 故障恢复与发布验收 · PARTIAL

1. PARTIAL companion.py 对已授权后台唤醒进程故障退避 4、8、16 秒，第四次失败暂停，休眠或关闭不重启。主服务没有外部看门狗。missions.py、workspace.js 原经验草稿包含输入和错误原文，改成固定类型和核实方法，失败只给待复测提示。缺经验版本回退及自动复测证明。pulse.py、monitor.js、server.py 在内存限制 64 次故障和 40 个计时，仅导出预览字段。vault.py 合成旧库、重复升级、回退副本、拒绝覆盖、坏备份拒绝通过。test_genesis.Recovery 从两个失败到四项通过。dispatch.py、desktop.js、app.js 增加桌面与单设备动作参数绑定和防重放。test_genesis.OneShot 通过。合成语音改口取消验证没有请求动作。
2. PARTIAL tools/acceptance.py 1024 个参数化课表 674 有解 350 无解，穷举对照全过，关键词 Recall@3 48/48，越界 0。tools/line_coverage.py 主解释器 29 模块 3716/5869 行约 63.32%，低于 90%。未取得 1000 条独立盲测。tools/soak.py 首次短测累计活跃 6.09 秒、6 轮、无失败或重复，工作集首尾 37.63→37.80 MiB，句柄 193→193。长测未启动，不能推算 168 小时。手动 CI 配置未远端验证。
3. PASS 已生成 RELEASE.md。最终 python -B tools/regress.py --integration --voice --android 返回 0。102 个 Python 测试，101 过、主环境跳过的合成语音 1 项在独立环境通过。两个 Node 组、Chrome 工作台/HUD/视觉、临时 Android 签名通过。路由、独立评测详见发布记录。仍暂缓发布。

继承 STATUS.md 的基线与撤销流程。除上列数字外性能未测。

## 第二轮 Phase 10 · PARTIAL → PARTIAL

tools/watch_service.py 仅显式 --run 启动前台看门狗，主动停止不重启，异常 4/8/16 s 退避后熔断。仅验替身，不改启动器。learning.feedback_v1 与工作台按版本撤销最近反馈，保留最多 200 次，清空同步删除。Recovery 5/5，包括过期回退、磁盘满保留原文件、电脑拒绝和导出超时。CI 保留手动触发并增加服务、短测和覆盖检查，未触发远端。语音环境 Python 3.12.16 单独 line_coverage.py --voice 有 2 项通过，voice_worker 29/135、local_speech 20/20、duplex 91/326，总 140/481 (29.11%)，为隔离语音测试解释器，不含实机常驻采集和其他子进程。合成回声残余功率比例 0.0，仅适用于此信号。check_android.py 临时构建 APK v2/v3 签名验证通过，有废弃 API 及 Java 原生访问警告。

首轮整合 127 项出现 1 错 2 失败，另有 2 项需语音环境。模型替身补齐实际流字段并加模型、stream 断言；只读自检先验证数据库才查操作，队列原始返回保持兼容，显式 roles=true 才返回分工。4 项复测通过。下一步读取最终总回归与覆盖日志。

### 第二轮补验

最终覆盖检查共 130 项，主环境 128 通过、2 项独立语音环境通过。相同 29 模块 4005/6160 = 65.02%，含新模块 4040/6196 = 65.20%，低于 90%。短测活跃 5.85 秒、5 次检查、失败 0、重复 0、队列 0、句柄 193，工作集 38.16 → 37.93 MiB。全套入口和分项限制见 ROUND2.md。
