# Round 19 · 单帧区域与文档视觉

基于 5de7eda 加本机工作树。复测用 `python -B tools/isolated.py studio`。

|项目|状态|入口与测试|证据、限制及下一步|
|---|---|---|---|
|R19.1|PARTIAL|vision.review、live · studio|原单窗口跟随加五分钟截止，手工图片和单帧可裁剪后分析。未验证实体锁屏|
|R19.2|PARTIAL|knowledge.sections、vision.safeLine · studio|PPTX 限制路径、页序、宏与解压量，按关系找备注，空白页明确未读。敏感 OCR 文字遮挡，不能保证检测所有凭据|
|R19.3|PARTIAL|studio.outline、vision.review · studio|标明文件、区域与页码。原有监测仅报告变化，未实现多屏精确定位|
|R19.4|PARTIAL|test_genesis1524.Documents、tools/check_studio.mjs · studio|空白页原先静默丢失，修后 Chrome 真实导入、Markdown 下载和回读通过。node test_genesis1524.mjs 两种比例换算通过。实体屏幕未采集|
