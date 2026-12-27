# 08 显示模式与独立演示 · PARTIAL

## 第三轮增量 · PARTIAL

空闲降帧，静态模式按需绘制，隐藏暂停，避免状态刷新碰撞。两轮标准与低耗交错测量。无头 Chrome 验证 20 次面板切换、减少动态效果、焦点、Esc、Alt+J 和隔离演示。读屏软件与物理缩放待验。 [复现与记录](ROUND3.md)

以下为历史验收记录。

1. PARTIAL tools/check_flight.py --hud --before 及 --hud，Chrome 实际渲染 .taste-skill/look/hud-{before,after}-*.png，360×800、390×844、768×1024、1366×768、1920×1080 和两种等效 CSS 视口全部横向溢出 0。125/150% 并非 Windows 真机缩放。手检手机和桌面，未全量键盘验收。
2. PARTIAL index.html、style.css、app.js、core.js 保留原面板，加入可折叠简洁模式、待办摘要、低耗与静态。20 次面板切换、离线、模式恢复通过，未逐项检查监听器。server.py 暴露独立 showcase.html/js，限制联网；合成排课按区间计算，手动确认后重排，Esc 重置，测试无 POST。未验收真实协作双核心。
3. PARTIAL python -B tools/check_flight.py --hud --profile，Chrome 无头默认视口，预热 12.5 秒，依次空闲每模式 n10 每秒 CDP TaskDuration 差值 p50/p95 完整 55.5/66 ms 低耗 45.5/48 ms；JS 堆分别 4.9/5 与 3.4/3.5 MiB。受 GC 与顺序影响，非整机 CPU、总内存或帧率。

继承 STATUS.md 的基线与撤销流程。除上列数字外性能未测。

## 第二轮 Phase 08 · PARTIAL → PARTIAL

/agents count 只附角色状态，workspace 在 #activity 绘制冰青、琥珀队列读数，简洁模式隐藏闲置行，失联显示 —。HUD 连接分段复核、实际朗读角色、失败、确认、收音和执行。tools/check_flight.py --hud --profile 实测 360/390/768/1366/1920 和两种缩算视口横溢出均 0，键盘打开关闭焦点返回、20 次切换画布数不变、演示零 POST。截图 .taste-skill/look/hud-after-*.png。各 10 秒 CDP TaskDuration 毫秒/秒 p50/p95 标准 69.5/85、低耗 52/62，堆 MiB 5.1/5.2 和 3.5/3.5。低耗比同期标准中位少 25%，两者慢于上轮 55.5/66、45.5/48。未验证 Windows 真机缩放和长期泄漏。
