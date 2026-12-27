# 07 项目复查与交付 · PARTIAL

## 第三轮增量 · PARTIAL

新增可信合成 React 和 Next.js 构建、双路由交互、下载内容及二次失败回滚。两组各 6 个视口通过。仅有 Vue 编译器，运行时构建待验。文献测试使用合成出版记录。 [复现与记录](ROUND3.md)

以下为历史验收记录。

1. PASS timetable.html 叠加课程、地点过滤。tools/check_ui.py Chrome 生成课表，冲突阻止、筛选空结果、导出、重载和重新导入四项数据通过。不自动存个人课表。
2. PARTIAL tools/project/review.mjs 添加附加站内路径检查、三宽度对比、键盘焦点、控制台异常、敏感文件名过滤、基线哈希和命令提醒。node tools/project/test.mjs 路径、TSX、Vue、失败回滚与并发编辑保留通过。缺 Vite 项目依赖，未真跑非首页构建。仅对可信项目执行，副本仍共享依赖、具备本机权限，未实现通用三版修复和多语言工具链。
3. PASS project_bundle.py 补接口及数据模型说明。Chrome 导出后在临时目录解包执行 check.py 1/1，含新增修改冲突非法输入和删除，浏览器记录操作也通过。research.py 补出版日期与未知标记，test_genesis.Sources 及 test_next 两条来源测试 3/3，未请求实际外网。

继承 STATUS.md 的基线与撤销流程。除上列数字外性能未测。

## 第二轮 Phase 07 · PARTIAL → PARTIAL

本地 npm 缓存隔离安装 Vite 7.3.8，node tools/project/test.mjs 与 vite_test.mjs 通过。两次构建，Chrome 访问 / 和 /reports，每轮 390/768/1366 三宽度，以 Tab、Enter、点击检查计数器；子路由溢出 454/76/0 → 0/0/0，首页 0。验证失败回滚，验证中被外改停止写入。builder 和 webapp 三版流程保存逐版原因、通过版摘要，research 标注未核实详情。两项修复 + Sources 3/3，check_ui 有实际 HTML 及 SQLite 临时导出运行。React/Next/Vue 未跑完整构建，JSX/TSX/Vue 解析测试不代表应用验收；未联网回查，任意 Vite 工程不自动试写三版。

### 第二轮补验

浏览器集成在临时目录验证导出的 app.py 和 check.py 与仓库模板一致，随后直接运行导出包的服务与浏览器读写检查。
