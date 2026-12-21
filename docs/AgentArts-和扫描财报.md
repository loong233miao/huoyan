# 在本机用 AgentArts 读财报

要问「公司怎么解释应收增加」，开 AgentArts 版，用「观点验真」。只想识别扫描页，直接用本地版，跳到[扫描财报](#扫描财报)。

## 先把本机服务跑起来

第一次在这台电脑上运行，先用 `.\start.ps1` 建好环境。按[华为云 IAM 调用文档](https://support.huaweicloud.com/bestpractice-agentarts/agentarts_06_0063.html)下载签名 SDK，把压缩包里的 `apig_sdk` 放进这套虚拟环境的 `.venv\Lib\site-packages`。下面的命令假设云端已有可用的火眼运行时，配置见[云端部署](#云端部署)。

```powershell
.\start-agentarts.ps1
```

在终端的隐藏输入里填有权访问运行时的 IAM AK 和 SK。临时凭据还要填 Security Token。凭据只保存在进程里，电脑重启后需要重输。

脚本先检查网关和观点验真工作流，再启动后台服务。看到 `You can close this terminal` 就可以关掉窗口。打开 <http://127.0.0.1:8764/status> 看状态，回到 <http://127.0.0.1:8764> 选报告。

这个端口第一次启动会从本机资料库复制一份到 `data/runtime/agentarts-preview-8764/`。两边后来上传的报告和分析结果各存各的。在别的端口用过火眼，想接着看旧结果，就用原端口启动，比如 `.\start-agentarts.ps1 -Port 8768`。

- 只查 IAM 和工作流，用 `.\start-agentarts.ps1 -CheckOnly`。它会访问网关，跳过网站启动和模型生成。
- 想在前台看输出，用 `.\start-agentarts.ps1 -Background:$false`。停止后台服务时，在任务管理器的「详细信息」里找启动时打印的 `Server PID`，核对后结束对应进程。
- 旧服务还在前台跑，另开 PowerShell 运行 `.\start-agentarts.ps1 -WaitForPort`。看到 `Verified. In the OLD Huoyan window` 后，核对旧端口和 PID。等分析结束，在 10 分钟内回旧窗口按 `Ctrl+C`。新窗口会等端口释放。检查失败或超时，旧服务还会继续跑。

## 怎么看这次调用走了哪条路

「网关已验证」说明入站检查通过。触发一次新请求，收到有效结果后，状态页才会显示「最近调用通过」。运行时调用的模型和 AgentArts 分开计费。点确认前先看页面上要发送的内容。[AgentArts 计费](https://support.huaweicloud.com/price-agentarts/agentarts_08_0003.html)

「观点验真」只走 AgentArts。打开一份公开年报，输入完整问题，点「调用 AgentArts 验真」。有可用证据时，火眼会把问题、相关指标、方法摘要和选中的原文片段交给运行时。收到回答后，本机会核对数字、引文和页码。调用失败时看本次状态，改直连配置解决不了这个问题。

想核对某一次请求，用网页上的「核对编号」在运行时的 INFO 应用日志里搜 `question_id=<编号>`，找 `Filing workflow: question returned`。这个编号由火眼生成，计费记录要另查。旧运行时可能没有回传编号。日志里只留核对所需的状态和编号，别写入问题原文、财报正文或凭据。

「AI 深度研判」在配置了 AgentArts 时由运行时先请求本机复算、补查公开披露，再调用配置的模型。后续财报能核对经营变化是否延续，不能倒推当期原因。年报里单独的「AI 筛选证据」读[直连配置](Responses模型接入说明.md)。

要验收新版本，拿一份公开年报和一份季报或半年报，各发起一次新研判。旧结果要点「更新 AI 研判」才会重算。检查任务 `done`、结果 `provider=agentarts`、实际模型名和 `/api/status` 里的 `agentarts_connected`，再点回 PDF 核对引文。问答还得单独试一次，任务结束也可能没有通过校验的引用。

## 云端部署

下面是 2026-12-07 的部署记录。重新部署前先在控制台查别名指向。网页和财报库都在本机，云端只跑 [agentarts_runtime](../agentarts_runtime/)。

| 当时的配置 | 值 |
| --- | --- |
| 区域和运行时 | 西南-贵阳一 `cn-southwest-2`，`huoyan-runtime` |
| 版本 | `Latest` 指向 `v8`，`Stable` 指向 `v3`（`1.0.1`），新凭据下未复测旧版 |
| 私有 ARM64 镜像 | `swr.cn-southwest-2.myhuaweicloud.com/huoyan/huoyan-runtime:1.0.3-diagnostics` |
| 入站 | `defaultgw`，IAM 认证，HTTP `8080`，前缀匹配 |
| 出站 | 允许访问模型服务的公网 API，工作负载身份 `agent-huoyan-runtime`，委托 `DefaultAgentArtsRuntimeAgency` |
| `HUOYAN_RUNTIME_MODEL_CREDENTIAL_PROVIDER` | `huoyan-model-v2` |
| `HUOYAN_RUNTIME_MODEL_BASE_URL` | `https://www.bb-api.com/v1` |
| `HUOYAN_RUNTIME_MODEL_NAME` | `gpt-6.2-sol` |
| `HUOYAN_RUNTIME_MODEL_API_TYPE` | `responses` |

本机用 IAM 凭据访问 AgentArts，运行时用另一份凭据访问模型。在同区域的「智能体身份 → 出站身份」添加 API Key 类型的身份，把模型密钥填到专用字段，只给运行时工作负载必要的读取权限。CSMS 托管凭据本身也可能收费。[出站身份配置](https://support.huaweicloud.com/usermanual-agentidentity/agentidentity_03_0013.html) · [CSMS 计费](https://support.huaweicloud.com/price-dew/dew_03_0006.html)

更新代码后重新构建 ARM64 镜像，推到私有 SWR 仓库，在原运行时保存新版本。`Latest` 会跟随新版本，可以先用单独别名固定可回退的版本。早期说明里的 `1.0.2` 是问答初版。切回只支持研判的旧版时用 `-Endpoint Stable -Questions:$false`，前提是核对过别名。[构建镜像](https://support.huaweicloud.com/highcode-agentarts/agentarts_10_056.html) · [保存新版本](https://support.huaweicloud.com/highcode-agentarts/agentarts_10_033.html) · [配置访问方式](https://support.huaweicloud.com/highcode-agentarts/agentarts_10_048.html)

## 出错时从哪查

- 网关返回 `401` 或 `403`，先查 IAM 凭据有效期和调用权限。页面显示未配置时，核对端口和 `/api/status` 里的 `agentarts_configured`、`agentarts_gateway_verified`、`agentarts_connected`。
- 网关通过，问答和研判却都失败，在运行时日志里按时间查 `Filing workflow`。`credential_lookup_failed status=404` 表示调用模型前取凭据就失败了。12 月 7 日排查时，旧身份 `huoyan-model` 仍在列表，原地修改也没用。新建 `huoyan-model-v2` 并让 `v6` 引用后，贵州茅台年报研判成功。旧凭据为何取不到还没查清。
- `invalid_model_output_json` 表示已经收到模型输出，但解析失败。曾在 `1.0.4` 上试过 `text.format.type=json_object`，短请求能过，真实问答却返回 `502`，直连同一服务也能复现。去掉参数后返回 `200` 和有效 JSON。`v8` 只在提示词里要求 JSON，仍校验引文。再遇到上游错误时核对请求参数、额度和返回格式。
- SWR 上传报 `Get user token error`，查区域、组织和 SWR 临时登录有效期。也可以用 `docker image save --platform linux/arm64` 导出后从控制台上传，确认标签出现在 `huoyan/huoyan-runtime` 下。[SWR 页面上传](https://support.huaweicloud.com/usermanual-swr/swr_01_0012.html)

## 过去跑过的样本

2026-11-23，`v4` 调用 `gpt-6.2-sol` 回答中际旭创 2026 年三季报的应收账款问题，返回 `answered`，引文在第 3 页。另一次问营业收入，模型返回了内容，引用没通过校验。

2026-12-07，本机 `8768` 经 `Latest → v8` 调用 `gpt-6.2-sol`。贵州茅台 2025 年报问答有两条引文通过校验，第 10、18 页可打开。凯龙股份 2026 年三季报研判返回两条经营判断。两次结果都标记 `provider=agentarts`。当天另跑过 328 项本地回归和原文预览检查。

写比赛材料时按实际运行版本记录平台、模型和样本。外部模型的使用要求以当轮通知为准。[当届赛题 2](https://e.huawei.com/cn/talent/#/ict/innovation-details?zoneCode=027425&zoneId=98269700&compId=85132021&divisionName=%E4%B8%AD%E5%9B%BD%E5%8C%BA&type=C002&isCollectGender=N&enrollmentDeadline=2026-11-30%2023%3A59%3A59)

## 扫描财报

旧环境先跑 `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`，重启火眼后上传 PDF。无文字层的页面由火眼服务所在电脑的 CPU 做 OCR，每份最多自动识别 16 页。以前传过的扫描件可以重新上传。

能认出主要指标表时，「扫描件识别」里会列出候选金额、两期期间、单位和置信度。置信度只说明字看得清不清，金额仍要点回原图核对。经营诊断、同比、环比和上市风险提示只采用可核验的文字层数据。缺比较列时仍能搜识别出的文字、查看原页。

本地测试用过合成的中文图片财报、文字与扫描混合页，以及光迅科技 2025 年报第 8 页转成的图片。多行表头、追溯调整列和低清扫描仍可能识别错列。
