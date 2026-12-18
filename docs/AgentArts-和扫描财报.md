# AgentArts 与扫描财报

## 在 AgentArts 上运行财报研判

火眼的年报、季报和半年报共用「AI 深度研判」。用户确认后，火眼整理本期复算数据与少量原文，并定向检索近 90 天已确认公司的公开公告。只在值得检验的经营变化上补查后续财报；后续数据不能解释本期原因，且只有研判实际使用的指标才显示为辅助证据。AgentArts 启用时，运行时进入准备和研判两阶段；火眼执行检索与复算，运行时调用所配置的模型生成结构化结论、理由与判断建议。系统区分公司披露和经验推断，并校验回传的数字和来源引用。公告检索基于巨潮资讯的有限返回，不是实时行情、全行业扫描或历史投资回测。

### 平台和推理模型是两层

AgentArts 是运行智能体的华为云平台，不是用来替换 `gpt-6.2-sol` 的模型名。调通后可以由 AgentArts 执行深度研判，再调用运行时配置的推理模型；若改用华为云已授权的模型，需另外核对其模型名、推理端点、接口协议、凭据和计费。第三方模型调用不应被写成使用了华为云赠送的模型额度。

参赛材料可分别说明「团队在 Codex 辅助下实现火眼网页、财报解析和规则核查」与「AgentArts 运行时承担实际验证过的研判步骤」。只有在公开年报、定期报告各有一次成功的真实 AgentArts 调用并保留运行日志后，才写成已通过端到端验收。不能把直接调用 GPT 的结果当成 AgentArts 运行证据。初赛作品要求及外部模型限制以[当届赛题 2 官方页面](https://e.huawei.com/cn/talent/#/ict/innovation-details?zoneCode=027425&zoneId=98269700&compId=85132021&divisionName=%E4%B8%AD%E5%9B%BD%E5%8C%BA&type=C002&isCollectGender=N&enrollmentDeadline=2026-11-30%2023%3A59%3A59)和同轮通知为准。

### 当前运行时部署

- 区域：西南-贵阳一（`cn-southwest-2`）；运行时：`huoyan-runtime`。截至 2026-12-07，`Latest` 指向 `v8`（镜像 `1.0.3-diagnostics`），`Stable` 仍指向历史的 `v3`（镜像 `1.0.1`），未用本次新凭据复测旧别名。
- 私有 ARM64 镜像：`swr.cn-southwest-2.myhuaweicloud.com/huoyan/huoyan-runtime:1.0.3-diagnostics`。镜像项目在 `agentarts_runtime/`，可按[华为云高代码部署文档](https://support.huaweicloud.com/highcode-agentarts/agentarts_10_056.html)构建新版本并更新同一个运行时。
- 入站：网关 `defaultgw`，IAM 认证，HTTP `8080`，前缀匹配；工作负载身份 `agent-huoyan-runtime`，运行时委托 `DefaultAgentArtsRuntimeAgency`。出站：允许访问模型服务的公网 API。
- 火眼网页和财报库仍由本机火眼服务提供，不需要为本机验收启动 ECS。运行时显示「正常」只代表部署和健康检查，不代表模型调用已通过。

### 配置两种凭证

1. **AgentArts 调用模型：** 在同区域的「智能体身份 → 出站身份」[添加 API Key 类型的出站身份](https://support.huaweicloud.com/usermanual-agentidentity/agentidentity_03_0013.html)，当前使用 `huoyan-model-v2`，在专用字段填模型服务的 API Key。仅授予火眼运行时工作负载访问该凭据所需的权限。不要把 Key 放到镜像、普通环境变量、聊天或日志中。华为云通过 [CSMS 托管并计费](https://support.huaweicloud.com/price-dew/dew_03_0006.html)；即使不调用模型也可能产生凭据托管费用，测试前看当前报价。AgentArts 的运行用量与模型服务商费用另计，见 [AgentArts 计费说明](https://support.huaweicloud.com/price-agentarts/agentarts_08_0003.html)。
2. 运行时的非秘密参数如下。模型 Base URL 填到 API 版本前缀，接口后缀由运行时代码拼接。

   | 运行时变量 | 用途 |
   | --- | --- |
   | `HUOYAN_RUNTIME_MODEL_CREDENTIAL_PROVIDER` | `huoyan-model-v2` |
   | `HUOYAN_RUNTIME_MODEL_BASE_URL` | `https://www.bb-api.com/v1` |
   | `HUOYAN_RUNTIME_MODEL_NAME` | `gpt-6.2-sol` |
   | `HUOYAN_RUNTIME_MODEL_API_TYPE` | `responses` |

3. **火眼调用 AgentArts：** 准备有权调用目标运行时的华为云 IAM AK/SK，优先使用临时、最小权限凭证；临时凭证还需要 Security Token。不是 SSH 的 `.pem`，也不是模型 API Key。当前项目的 `.venv` 已装华为官方 `apig_sdk`；换电脑时按[华为云 IAM 调用文档](https://support.huaweicloud.com/bestpractice-agentarts/agentarts_06_0063.html)下载签名 SDK，将 ZIP 中的 `apig_sdk` 包放入该项目 Python 环境，再运行：

   ```powershell
   .\start-agentarts.ps1 -Questions
   ```

   在本机 PowerShell 的隐藏输入中录入凭证，不写文件。脚本先验证网关和工作流，再在 `http://127.0.0.1:8767` 启动参赛版。初次启动从本机财报库创建副本，参赛版生成的新结果保存到副本，不覆盖旧站的结果或前端资源。可用 `-Port` 换一个空闲端口。只想测试网关时使用 `-CheckOnly`；它不会启动网站或触发模型生成。若网关返回 `401` 或 `403`，先核对凭证是否有效、是否还有时效、是否获准调用该运行时。

### 验收真实分析

1. 打开本机火眼，选一篇公开年报和一篇季报或半年报，各触发一次新分析；已保存旧结果时选「更新 AI 研判」（如可用）或换没有 AgentArts 结果的公开报告。
2. 检查本次任务状态为 `done`，新结果为 `provider=agentarts` 且记录模型名，`/api/status` 返回 `agentarts_connected=true`。确认结果能回到原文页码，且后续财报的核对状态没有被混写成模型推断。
3. 如果分析失败，网页应显示「调用模型功能暂时失效」，而不是生成替代结论。能通过 `verify_filing` 但不能生成时，优先核对工作负载的出站凭据权限及模型服务的访问授权与可用性。

启动时 IAM 配置齐全，年报和定期财报深度研判走 AgentArts；未配置时使用原模型服务。带 `-Questions` 启动时，「问火眼」和「观点验真」的模型问答也走 AgentArts，不再经过旧问答的直连模型分类；独立证据筛选仍使用原模型配置。

### 启用 AgentArts 问火眼和观点验真

运行 `.\start-agentarts.ps1` 默认同时检查网关和问答工作流。手动部署时，设置 `HUOYAN_AGENTARTS_URL` 后默认走 AgentArts；也可以显式设置 `HUOYAN_AGENTARTS_QUESTIONS=1`。缺少凭据、调用失败时不会改走直连。旧版仅研判运行时可显式设置 `HUOYAN_AGENTARTS_QUESTIONS=0`，此时已配置的直连模型可处理问答，但不会产生 AgentArts 问答记录。

「问火眼」输入框上方显示本次 AI 分析将使用的通道。「网关已验证」不是模型调用成功。点击「AI 分析」并确认后，有可用证据才会发起云端请求。回答通过校验后显示实际返回的模型名。按回车或点「查原文」只查本地报告，不产生云端记录。

要在平台日志中逐条核对，请将本仓库的 `agentarts_runtime/` 构建并发布为运行时新版本，确认当前端点指向它，并启用运行时应用日志采集（INFO 级别）。用回答中的「核对编号」在该运行时日志中搜索 `question_id=<编号>`，对应 `Filing workflow: question returned`。这是应用生成的随机关联号，不是华为云计费单号。旧版本未回传编号时网页不展示编号；不要在日志中加入提问、财报正文或密钥。

「观点验真」的「调用模型分析」可使用同一个运行时和现有凭证，支持年报、季报和半年报。火眼查找相关原文并复算指标；得到用户确认后，向 AgentArts 发送输入的整句话、相关指标和少量摘录。AgentArts 根据证据分析提问前提和推论，火眼核对返回的数字、引文和页码。不发送整份文件，不在应用日志记录问题原文。证据不足就说明限制；启用后若云端调用失败，不改走直连。「仅规则核对」不发送数据给模型。

1. 推送 `swr.cn-southwest-2.myhuaweicloud.com/huoyan/huoyan-runtime:1.0.2` 到已有私有 SWR 仓库。已在本机导出 Docker 格式 ARM64 镜像 `outputs/huoyan-runtime-1.0.2-arm64.tar`；换机器时可先 `docker load -i` 导入。使用 SWR 授权的终端推送，不把临时登录指令或密钥发到聊天里。
2. [在同一个运行时保存为新版本](https://support.huaweicloud.com/highcode-agentarts/agentarts_10_033.html)，镜像标签选 `1.0.2`，保留现有网关、身份、委托和模型配置。`Latest` 会自动指向最新版本，升级前可[将已验证的 `v3` 固定到单独的 `Stable` 访问方式](https://support.huaweicloud.com/highcode-agentarts/agentarts_10_048.html)，便于回退。
3. 用 `.\start-agentarts.ps1 -CheckOnly` 可预先验证 IAM 和问答工作流，两项均不调用模型。要启动参赛版，使用 `.\start-agentarts.ps1`，不用停止旧站。默认访问 `Latest`；回退到仅支持研判的旧版本时使用 `-Endpoint Stable -Questions:$false`。旧研判保留实际来源，点击「更新 AI 研判」才会发起新的 AgentArts 研判。
   若本地预览已占用 `8767`，可使用 `.\start-agentarts.ps1 -Questions -Port 8768`。启动成功后访问 `http://127.0.0.1:8768/status`。状态页先显示「网关已验证」，收到实际研判或问答的有效响应后显示「最近调用通过」。

   想在启动后关闭终端，可以运行 `.\start-agentarts.ps1 -Questions -Port 8768 -Background`。按提示录入凭据，看到 `Huoyan is running in the background` 后即可关闭终端。凭据只保存在本次运行的进程环境里，重启电脑后需要重新启动并录入。需要停止时，在任务管理器的「详细信息」页按启动时显示的 `Server PID` 找到火眼的 Python 进程并结束它。
4. 打开一份公开财报，在「问火眼 → AI 分析」或「观点验真 → 调用模型分析」提问，确认有能点回原文的回答，响应标记 `provider=agentarts`，`model` 与实际运行时配置相符。核对网页、运行时日志和费用记录。本地协议测试和启动检查不等于真实云端验收。再验证「仅规则核对」仍能直接出结果。

2026-11-23 云端实测：本机火眼经 AgentArts `v4` 调用 `gpt-6.2-sol` 回答「公司解释应收账款增加的主要原因是什么？」（中际旭创 2026 年第三季度报告）。接口返回 `status=answered`、`provider=agentarts`，原文第 3 页确有该引文，页面预览可访问；「仅规则核对」也有结果。另一次营业收入数字提问虽调用成功，却未返回通过校验的引用。这次记录验证了单个公开季报的端到端链路，不能替代多样本验收。

### 排查「未配置」「无法访问」和「调用模型失效」

2026-12-07 最终验收：本机 `8768` 后台服务经 `Latest → v8` 完成贵州茅台 2025 年报问答和凯龙股份 2026 年第三季度报告深度研判，两条均返回 `provider=agentarts`、`model=gpt-6.2-sol`。年报问答返回两条通过本地引文校验的回答；季报新任务 `done`，返回两条经营判断。网页状态显示「AgentArts 模式」「最近调用通过」；规则核对、原文 PDF、引用页和 328 项本地回归均通过。

1. **打不开本地网站：** 先检查 `http://127.0.0.1:8768/status`。如果端口没有服务，用 `./start-agentarts.ps1 -Questions -Port 8768 -Background` 启动；显示后台运行成功后即可关闭终端，Windows 重启后需要重新启动。离线预览不是 AgentArts 版。
2. **未配置或只显示「网关已验证」：** 看 `/api/status` 的 `agentarts_configured`、`agentarts_gateway_verified` 和 `ask`。配置及入站检查通过不代表能调用模型；用公开财报发一次真实请求，并检查结果 `provider=agentarts`。AgentArts 是执行平台，`gpt-6.2-sol` 是模型。
3. **两个功能都提示模型失效：** 在西南-贵阳一进入 `huoyan-runtime → 基本信息`，核对 `Latest` 所指版本；到「日志」按时间搜索 `Filing workflow`。`credential_lookup_failed status=404` 出现在模型请求之前：对照凭证变量和同区域 API Key 出站身份，检查其托管凭据。2026-12-07 旧 `huoyan-model` 仍在列表，但运行时取凭证返回 404；原地修改未解决，创建 `huoyan-model-v2` 并让 `v6` 引用它后，贵州茅台 2025 年报研判返回 `done` 和 `provider=agentarts`。这不证明旧托管凭据丢失的具体原因，不需要因此扩大 IAM 权限。
4. **只剩问答失败：** `invalid_model_output_json` 表示模型已返回但输出无法解析，不是 IAM 或 SWR 失败。不要仅用短探针判断兼容性：`1.0.4` 的 `text.format.type=json_object` 在短探针上成功，但在真实问答上触发 `upstream_http_error status=502`，直连同一模型服务也复现；不带该参数时同一请求返回 HTTP 200 和有效 JSON。`v8` 保留提示词的 JSON 要求与原文校验，但不发送该格式参数。贵州茅台 2025 年报问答返回 `answered`、`provider=agentarts`、`model=gpt-6.2-sol`，原文第 10、18 页均可访问。若仍报上游错误，按状态码核对服务、额度、请求参数和响应格式，不把直连结果当成 AgentArts 验收。
5. **SWR 上传失败：** SWR 凭据只用于上传镜像，不是模型 API Key 或火眼的 IAM 入站凭据。`Get user token error` 先核对区域、组织及临时登录有效期；也可在同区域用[页面上传](https://support.huaweicloud.com/usermanual-swr/swr_01_0012.html)上传 `docker image save --platform linux/arm64` 导出的镜像包。确认标签出现在 `huoyan/huoyan-runtime` 后，再到 AgentArts 选择镜像并保存新版本。不要截取或发送含有登录指令的截图。

## 上传和查看扫描财报

更新旧环境后运行 `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`，重启火眼。上传图片型 PDF，或同时包含可选文字页和扫描页的 PDF。火眼使用本地 CPU 对最多 16 个无文字页做识别，识别过程在火眼服务器运行。

支持版式的主要指标表会出现「扫描件识别」，显示营业收入、归母净利润、经营现金流等金额候选、两期期间、单位和识别置信度。点页码查看原表。识别置信度反映 OCR 的读字把握，金额状态统一为待核对。经营诊断、同比、环比和上市风险提示使用可核验的文字层数据。没有可比列时仍可搜索识别内容和打开原页。已有扫描件可以重新上传，使用新版 OCR。

本地验证覆盖人工生成的纯图片中文财报、文字与扫描混合页，以及光迅科技 2025 年年报第 8 页转成图片后的实际表格。复杂表头、追溯调整多列和低清扫描的覆盖仍有限。
