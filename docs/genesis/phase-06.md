# 06 视觉与敏感信息提示 · PARTIAL

1. PARTIAL vision.js 新增 OCR 原文坐标、敏感词提醒及顶部 15% 本轮遮挡。node test_commands.mjs 新差分用例从缺函数到通过。未测真实 VS Code、表格、窄屏和模糊图识别率。
2. PARTIAL app.js 限制共享源切换、静音停采。暂停或停止会中止当前请求、清除遮罩，超时停止。tools/check_ui.py --vision Chrome 合成流和模拟 OCR，指令文本不触发工具、暂停清画布通过。系统锁屏、浏览器不支持限制时的切换及后端推理终止未验收。单帧附件仍需手动移除。
3. PARTIAL 同一帧 5.4 秒间隔跨两轮，实际一次 OCR，旧逻辑每轮调用，未做同录像延迟与准确率比较。未打开真实设备。

继承 STATUS.md 的基线与撤销流程。除上列数字外性能未测。
