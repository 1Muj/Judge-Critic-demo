# 模型接入：Critic Review 1.0

## 最快接入

1. 配置 `CRITIC_API_KEY`、`CRITIC_BASE_URL`（通常以 `/v1` 结尾）、`CRITIC_MODEL`。
2. 在项目目录执行 `python3 server.py`，打开 http://127.0.0.1:8766 。只有 Python 标准库，无需安装 SDK。
3. 填入原始生成需求，按需要附桌面/手机截图、人工操作记录或运行态 JSON。
4. 点击“生成模型初稿”，确认发送。界面会显示模型名称、评分和严重度；接口未配置时返回 503，绝不以规则或预设结果代替模型。

默认 `server.py:call_model(payload, evidence)` 调用 OpenAI 兼容 `/chat/completions`。不支持该协议的模型，只需替换此函数，返回下文 JSON；前端无需修改。截图需要支持图像的模型。可选 `CRITIC_TEMPERATURE`，不设置时不发送该参数。

密钥只放在后端环境变量中。代码不读取本项目外的 .env、不预装任何模型密钥、不在前端存储密钥。适配器不自动重试，不会暗中多次扣费。

## 前端调用边界

`dist/review.js:requestModelReview()` -> `POST /api/critic`。

点击“模型接口”可以改成你自己的后端 URL；或在加载 review.js 之前设置 `window.CRITIC_REVIEW_ENDPOINT`。请求采用 JSON，浏览器不携带供应商密钥，也不发送跨域 cookie。外部后端需要自行配置 CORS。不要把供应商 API URL直接填入前端。

在线静态站点与单文件 HTML 不运行 Python。实际模型调用应通过本地服务打开，或连接支持 CORS 的后端。单文件也可导入外部模型响应 JSON，界面会标注来源未经验证。

## 请求

```json
{
  "schemaVersion": "critic-review/1.0",
  "inputId": "当前UI的随机标识",
  "type": "html",
  "html": "完整HTML，最多120000字符",
  "generationPrompt": "原始生成需求",
  "operationNotes": "人工记录：步骤、预期、实际结果，不能假称自动执行",
  "runtimeEvidence": {"checks": []},
  "screenshots": [
    {"view": "desktop", "dataUrl": "data:image/jpeg;base64,..."},
    {"view": "mobile", "dataUrl": "data:image/jpeg;base64,..."}
  ]
}
```

`type=image` 时至少有一张截图；当前预览截图的 view 为 `primary`。每种 view 只能出现一次。前端会将图像长边压至1600像素内、转成JPEG；不自动为HTML拍截图或执行任务。总请求限制12MB；原始需求和人工操作记录各限12000字符，单条运行态记录限6000字符，超限报错而不自动截断。

`inputId` 随输入变化，用于拒绝过期响应；等待期间改动需求、记录或截图也会拒绝旧响应；可以点击“导出输入标识”获取当前值。自定义后端必须原样回传，不能自行生成。

后端将素材转换为证据目录，给模型引用：

| 证据 id | 内容 |
|---|---|
| html | HTML源码 |
| requirement | 原始需求（提供时） |
| operation-notes | 人工操作记录（提供时） |
| runtime-1、runtime-2… | 运行态 JSON 中逐条 checks |
| screenshot-desktop | 桌面截图 |
| screenshot-mobile | 手机截图 |
| screenshot-primary | 当前上传截图 |

## 模型响应正文

结构定义见 `model-response.schema.json`。空白模板见 `model-response-template.json`；模板不是样例评分，不会自动载入页面。

模型必须返回十维 scores 各一次，score 为1–5整数或 null。每项要有 rationale 与 evidenceIds；5分还必须有 highlight。issues 每条需：

- id、dimensionId、title、evidence、impact、fix。
- impactSeverity：轻微／中等／严重。
- severityRationale：根据任务影响解释严重度。
- selector：可查询的准确CSS选择器；不可靠时为空，按页面级问题处理。
- evidenceIds：引用本次证据目录中的 id。

分数标准与严重度说明在 `dist/assets/scoring-criteria.json`，十维定义在 `dist/assets/l2-taxonomy.json`。

`review_contract.py:validate_review()` 会拒绝：缺维度、重复维度、非法分数、无理由、无证据引用、未知严重度、5分无亮点、1–3分无同维度评论。另检查：

- S1 的分数必须引用原始需求；没有需求则待评估。
- S3/S5 的分数必须引用视觉证据。
- S4 必须引用桌面和手机截图。
- D2–D5 必须引用操作记录或运行态证据；即使提供记录，模型也须确认其具体内容足以支持该维度。

这些是输入及格式约束，不能证明模型判断准确；仍需人工复核。

## 后端响应封装

Python 后端会给模型响应增加：

```json
{
  "schemaVersion": "critic-review/1.0",
  "inputId": "原样回传请求inputId",
  "reviewId": "本次评审唯一标识",
  "model": "实际模型ID",
  "reviewedAt": "ISO时间",
  "evidenceCatalog": [{"id":"html","kind":"html"}],
  "scores": [],
  "issues": []
}
```

这里的空数组仅示意封装字段；实际 scores 须满足十维约束。前端或外部JSON导入读取此完整封装，原始模型文本仅由适配器解析，不直接拼接进HTML。

## 人工复核与留档

模型返回后才能调整评分。原稿保存在 JSON 报告 `modelReview.modelDraft`，复核后的分数在 `currentScores`，修改历史在 `humanReview.audit`。当前具体评论在顶层 issues。再次生成时旧初稿与人工记录进入 `modelReview.history`，不会冒充新模型结果。

规则发现是独立来源，不直接计作评分所需的L3评论；须人工确认现象、任务影响、严重度及建议后才算完整评论。人工补充评论与画框标注也注明来源。没有评论的低分维度会提示未完成，可导出未完成草稿，不冒称通过验收。

切换输入会清除当前评审上下文，刷新也会丢失内存记录；请及时导出。当前不包含跨设备存储、自动多端截图、自动任务执行与模型调用实际效果验证。

## 生成阶段的Critic完整性规则（2026-11-11）
`review_contract.py` 的 `GENERATION_RULES` 在提示词最前，`FINAL_CHECKLIST` 在最后一轮再次强调。模型先形成有证据的Critic，再汇总维度分数；任一1–3分维度须有同维度具体问题；无证据时说明待评估，不编造问题或抬分凑结果。每条问题的观察、影响、建议、分数及理由、影响程度及理由、引用和范围均在生成规则中明示。严重度无数量配额，只对实际阻碍任务的证据判严重。
`browser_action.criticCandidates` 可在执行过程中提交候选问题，执行器校验其证据引用已存在后保存到 `critic_candidates.json`。候选仍需最终模型复核去重。最终校验是兜底；失败时自动尝试基于保存证据整理结果，不能跳过检查直接发布。旧历史报告仍用兼容规则载入。
模型请求等待上限240秒，并对瞬时网络错误重试当前模型请求一次（不重放已经执行的动作）。该设置不能保证供应商网络始终可用。
