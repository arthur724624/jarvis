# Round 17 · 记忆检索与失效

基于 5de7eda 加本机工作树。复测用 `python -B tools/isolated.py round`。

|项目|状态|入口与测试|证据、限制及下一步|
|---|---|---|---|
|R17.1|PARTIAL|agents.setup / attributes，workspace.addDetails · round|增量迁移 v17，凭据规则、创建时间与到期停用。老记录时间未知。需更多凭据格式|
|R17.2|PARTIAL|app.js usableMemory · round|问来源、修改范围与语言、删除上一条按当前角色和项目过滤。自然语言指代仅处理最近记录|
|R17.3|PARTIAL|semantic._rows、agents.recall、server.active_note · round|召回、项目恢复与偏好回退过滤停用及过期项。旧导出、备份、历史生成的正文不会自动擦除|
|R17.4|PARTIAL|test_genesis1524.Memory · round|2次指定项目取值均正确，越界0，停用、过期、删除均无结果，拒绝并发旧版，注入中途迁移失败回滚。复现在途删除仍返回完成，新增队列版本重查和失效暂停，Memory 3/3。普通流式聊天的历史文本仍可能保留|

python -B -m unittest test_genesis1524 test_genesis914.Course 10/10。
