# 09 手机接续与家居预览 · PARTIAL

1. PARTIAL live.js 与 phone.html 增加授权项数、进度、最近同步、到期检查、手机操作 ID 和会话去重。已连接页隐藏即断开。沿用手机密文文件、数据库事务去重及冲突拒绝。未实现断线自动重连、多设备持久列表及逐字段冲突合并。旧版未提供 cid 时由电脑生成。
2. PASS tools/check_ui.py 双 Chrome 页面 WebRTC 实连，电脑拒绝延后再批准 10:00 → 10:10，手机一条记录，断开通过。首次因 companion_ui.js 漏传 DOM 选择器未找到按钮，补齐重测通过。
3. PARTIAL personal.Home 白名单学习模式预览、60 秒一次确认、逐项复查及恢复提示。模拟灯成功、风扇请求失败、传感器只读、过期与重复拒绝通过。test_genesis.Devices 及 test_next 20/20。tools/check_android.py SDK 35 临时调试构建及 APK v2/v3 签名验证通过，有废弃接口和 Java 本地访问警告，未替换用户包。未真机测试 Android 锁屏、设备凭据或实体灯具。

继承 STATUS.md 的基线与撤销流程。除上列数字外性能未测。
