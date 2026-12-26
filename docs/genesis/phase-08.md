# 08 显示模式与独立演示 · PARTIAL

1. PARTIAL tools/check_flight.py --hud --before 及 --hud，Chrome 实际渲染 .taste-skill/look/hud-{before,after}-*.png，360×800、390×844、768×1024、1366×768、1920×1080 和两种等效 CSS 视口全部横向溢出 0。125/150% 并非 Windows 真机缩放。手检手机和桌面，未全量键盘验收。
2. PARTIAL index.html、style.css、app.js、core.js 保留原面板，加入可折叠简洁模式、待办摘要、低耗与静态。20 次面板切换、离线、模式恢复通过，未逐项检查监听器。server.py 暴露独立 showcase.html/js，限制联网；合成排课按区间计算，手动确认后重排，Esc 重置，测试无 POST。未验收真实协作双核心。
3. PARTIAL python -B tools/check_flight.py --hud --profile，Chrome 无头默认视口，预热 12.5 秒，依次空闲每模式 n10 每秒 CDP TaskDuration 差值 p50/p95 完整 55.5/66 ms 低耗 45.5/48 ms；JS 堆分别 4.9/5 与 3.4/3.5 MiB。受 GC 与顺序影响，非整机 CPU、总内存或帧率。

继承 STATUS.md 的基线与撤销流程。除上列数字外性能未测。
