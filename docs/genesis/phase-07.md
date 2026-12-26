# 07 项目复查与交付 · PARTIAL

1. PASS timetable.html 叠加课程、地点过滤。tools/check_ui.py Chrome 生成课表，冲突阻止、筛选空结果、导出、重载和重新导入四项数据通过。不自动存个人课表。
2. PARTIAL tools/project/review.mjs 添加附加站内路径检查、三宽度对比、键盘焦点、控制台异常、敏感文件名过滤、基线哈希和命令提醒。node tools/project/test.mjs 路径、TSX、Vue、失败回滚与并发编辑保留通过。缺 Vite 项目依赖，未真跑非首页构建。仅对可信项目执行，副本仍共享依赖、具备本机权限，未实现通用三版修复和多语言工具链。
3. PASS project_bundle.py 补接口及数据模型说明。Chrome 导出后在临时目录解包执行 check.py 1/1，含新增修改冲突非法输入和删除，浏览器记录操作也通过。research.py 补出版日期与未知标记，test_genesis.Sources 及 test_next 两条来源测试 3/3，未请求实际外网。

继承 STATUS.md 的基线与撤销流程。除上列数字外性能未测。
