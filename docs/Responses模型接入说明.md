# 给火眼配直连模型

年报里的「AI 筛选证据」用这里的配置。「AI 深度研判」在没配 AgentArts 时也能直连。「观点验真」只走 [AgentArts](AgentArts-和扫描财报.md)，这个页面报未配置时，请先核对启动的端口。

## 保存配置

先按 [README](../README.md#跑起来) 建好本地环境，在项目目录的 PowerShell 里运行

```powershell
.\configure-model.ps1
```

脚本默认请求 `https://www.bb-api.com/v1/responses`，模型 ID 是 `gpt-6.1-sol`。需要换服务商、模型或协议时，改用下面这条命令，先把示例地址和模型名换成自己的。基础地址写到版本号，脚本会补接口路径。

```powershell
.\.venv\Scripts\python.exe -m scripts.model_setup setup --base-url https://example.com/v1 --model example-model --api-type chat_completions
```

密钥在终端里输入，屏幕上看不到字符。直接按回车会取消。保存只写本机文件，重启要用它的火眼进程后生效。开发版和分享版是两个进程。

`data/runtime/model.json` 里存的是明文，能读这个文件的人也能读到密钥。Git 已忽略运行目录，交接源码时也要跳过这个目录。

如果重启后还在用旧配置，查启动进程的环境变量。`HUOYAN_LLM_BASE_URL`、`HUOYAN_LLM_API_KEY`、`HUOYAN_LLM_MODEL` 和 `HUOYAN_LLM_API_TYPE` 优先于文件。显式把密钥变量设为空串可以停用文件中的密钥。协议可选 `responses` 和 `chat_completions`。配置脚本默认写前者，旧配置缺协议时程序按后者读。

## 试一次请求

下面这条命令会向配置的服务发送一道固定短问题，可能计费。请求里没有财报。

```powershell
.\.venv\Scripts\python.exe -m scripts.model_setup check
```

成功表示服务返回了非空回答。实际研判还会发送选中的财报文字和指标，返回的数字、单位、因果关系仍要查原文。模型价格、路由和数据保留期限要看服务商约定，`store=false` 只表达客户端的存储偏好。

## 通了却拿不到答案

Responses 的输出预算包含推理 token。上限设得太小，模型可能在写出正文前就用完额度，所以火眼至少给 4096 个输出 token 的空间。实际用量看账单。

[app/llm.py](../app/llm.py) 只从 assistant 消息里取 `output_text`。请求中断、拒答或只有工具调用时，页面拿不到可用正文。协议测试用的是模拟响应，换了服务商还要用公开报告核对一次实际结果。
