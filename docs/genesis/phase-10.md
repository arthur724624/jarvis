# 10 故障恢复与发布验收 · PARTIAL

1. PARTIAL companion.py 对已授权后台唤醒进程故障退避 4、8、16 秒，第四次失败暂停，休眠或关闭不重启。主服务没有外部看门狗。missions.py、workspace.js 原经验草稿包含输入和错误原文，改成固定类型和核实方法，失败只给待复测提示。缺经验版本回退及自动复测证明。pulse.py、monitor.js、server.py 在内存限制 64 次故障和 40 个计时，仅导出预览字段。vault.py 合成旧库、重复升级、回退副本、拒绝覆盖、坏备份拒绝通过。test_genesis.Recovery 从两个失败到四项通过。dispatch.py、desktop.js、app.js 增加桌面与单设备动作参数绑定和防重放。test_genesis.OneShot 通过。合成语音改口取消验证没有请求动作。
2. PARTIAL tools/acceptance.py 1024 个参数化课表 674 有解 350 无解，穷举对照全过，关键词 Recall@3 48/48，越界 0。tools/line_coverage.py 主解释器 29 模块 3716/5869 行约 63.32%，低于 90%。未取得 1000 条独立盲测。tools/soak.py 首次短测累计活跃 6.09 秒、6 轮、无失败或重复，工作集首尾 37.63→37.80 MiB，句柄 193→193。长测未启动，不能推算 168 小时。手动 CI 配置未远端验证。
3. PASS 已生成 RELEASE.md。最终 python -B tools/regress.py --integration --voice --android 返回 0。102 个 Python 测试，101 过、主环境跳过的合成语音 1 项在独立环境通过。两个 Node 组、Chrome 工作台/HUD/视觉、临时 Android 签名通过。路由、独立评测详见发布记录。仍暂缓发布。

继承 STATUS.md 的基线与撤销流程。除上列数字外性能未测。
