# Judge → Critic 双智能体演示

## 展示入口

- 组合 demo：http://127.0.0.1:8768/
- LangSmith Studio 流程图：https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024
- 云端 agent 记录：https://smith.langchain.com/o/1cf73b46-8650-420c-987d-6659e080b0a8/a/ui-review-judge-critic

组合 demo 的模型配置为 **Judge：qwen3.8-max → Critic：qwen3.8-max**。`agent-settings.json` 中 `criticModelSource: "judge"` 使 Critic 自动复用 Judge 的模型 ID、百炼接口和密钥，使用 Chat Completions 流式传输与有限重试。两者提示词和职责保持独立，Critic 仍通过原有评分与证据协议校验。此项配置也应用于同一源码的 Studio 图；历史结果保留原模型标识，不自动重跑。

重新启动组合 demo：双击 `启动Judge-Critic双智能体.command`。重新启动 Studio：双击 `启动LangSmith流程图.command`。两者均使用工作区 `.venv-agent-workflow`。原来 8766 / 8767 的演示服务不被替换。

Studio 当前连接本机服务，不是云端托管。LangSmith API key 尚未配置，云端 tracing 未开启。关闭本机服务后，Studio 无法连接此图。

## 从后端提交，并在 Studio 查看同一次运行

先启动 `启动LangSmith流程图.command`（已运行时不需要重复启动），然后在终端执行：

```sh
cd /Users/muj666/Documents/AI-UI/critic-demo-20261104
../.venv-agent-workflow/bin/python run_studio_review.py \
  --html ../judge-demo-20261118/uiA/claude-opus-5.5.html \
  --prompt-file ../judge-demo-20261118/uiA/S1-D1.md \
  --wait
```

该命令调用本机 Agent Server，新建 Thread，提交完整页面输入。终端会打印这一次运行的 Studio 链接。`--wait` 会在终端等待完成，并把结果保存到 `outputs/studio_backend_runs/<threadId>/`；省略它则提交后退出，任务继续在后端运行。退出终端等待不会取消已提交任务。

也可使用 `--input ../outputs/studio-user-uiA/studio-input.json --wait` 代替 HTML 和需求文件参数。完整 Studio JSON 和仅 payload 的 JSON 均可；加 `--validate-only` 只检查输入，不提交任务或调用模型。这条命令与 Studio 共用同一个运行记录，但目前没有接入组合 Demo 前端的历史列表，也不等于开启 LangSmith 云端 Tracing。

## 当前流程

```text
HTML + 原始需求
    ↓
Judge：自动规划任务 → 浏览器探索 → 验证任务 → 十维 L2 判断
    ↓ 共享首次读图保存的视觉记录、真实操作和验证结果
Critic（文字输入）：检查完整十维 → 核对 Judge 判断与共享证据 → 生成具体评论
    ↓
原有评分与证据协议校验 → 人工复核 → 导出
```

输入单个 HTML。Judge 以用户提供的 demo 为基础，在 `judge_engine/` 中修正取证与评分逻辑；适配位于 `judge_demo_adapter.py`。未修改的原包位于工作区 `judge-demo-20261118/`，保留其网页、双 UI 比较与测试。

2026-11-22 起，Judge 直接导入 Critic 的 `review_contract.TAXONOMY`、`SCORE_TEXT` 与 `RUBRIC_VERSION`，不再维护另一套十维定义或“优秀／良好”分级。4 分表示没有问题、满足该维度；5 分还须说明额外设计亮点。证据不足返回待评估（`applicable=true, score=null`），不等于不适用或功能失败。Judge 返回的十维名称必须准确、完整且不重复。

组合入口暂不做双 UI 的 L1 比较；原 demo 的成对比较代码保留。没有原始需求时，明确按可见用途推断，不把推断标为用户要求。截图输入仍可使用原 Critic 的“仅依据评审”；新 Judge 需要可运行 HTML。

## 现场展示

1. 打开组合 demo，选已有案例或上传 HTML，并填写原始需求。
2. 点击“开始 Judge → Critic 评审”。
3. 运行区显示两个阶段；Judge 完成后可展开其十维判断、查看截图与操作记录。
4. Critic 完成后，下方显示最终十维评分；右侧评论展示具体观察、任务影响和改善建议。
5. Judge 判断与 Critic 最终结果分别保存，便于解释分歧；两者不是设计师的人工结论。

手动操作目标字段在组合模式隐藏，Judge 保持原 demo 从需求自动规划的方式。页面按历史任务轮询，长评审不依赖单次 HTTP 请求等待。停止会终止该评审子进程及其浏览器进程组。

## 证据边界

- 原始 Judge report 和其 PNG、浏览器 trace、视频保留在任务目录。
- 桌面与手机捕获映射到现有截图证据；真实状态映射到 runtime-N，并保存原始 ID 对照。
- 每个运行态截图都关联真实状态，工具失败仍记录为失败，不变成功能缺陷。
- Critic 复用这些材料，不再启动第二套浏览器。
- Judge 分数只作为参考，不能当作截图或操作证据；Critic 仍独立核对完整 S1–S5、D1–D5。
- Judge 没有提供带时间戳连续帧时，Critic 的 D5 不能仅凭静态图评分。
- Judge 同样检查引用：S3/S5 需要本次实际附图，S4 需要桌面和手机附图，D2/D3/D4 需要实际操作后的状态，D5 当前保留待评估。门槛检查不替代对证据含义的人工复核。
- 桌面与手机使用可读的视口截图；后续状态按任务分散选择，优先传递 Judge 实际看过和引用的图。摘要按完整字段缩短，不截断 JSON 或静默丢弃后续任务。
- 用户包中的人工标注没有输入自动评测模型。

## 数据与恢复

组合 demo 仍使用 `outputs/critic_live_reviews/<任务ID>/`：

| 文件/目录 | 用途 |
| --- | --- |
| context.json、target/index.html | 原始需求、任务标识和 HTML |
| workflow/input.json | 绑定本次输入的图状态 |
| workflow/checkpoints.sqlite | LangGraph 的节点检查点 |
| workflow/judge/ | 原 Judge report、计划、任务截图、trace、视频和阶段检查点 |
| workflow/judge-result.json | 映射后的 Judge 判断 |
| workflow/critic-result.json | 通过原协议校验的 Critic 输出 |
| workflow/events.json | Judge / Critic 的执行顺序与时间 |
| actions.json、desktop.png、mobile.png | 原 demo 页面展示所用的真实证据副本 |
| review.json | 最终报告，包含两个节点的结果 |

Critic 失败后恢复，会复用已完成的 Judge。Judge 中途失败时，原 Judge 自己的阶段检查点继续生效；已完成的计划和取证阶段可复用。进程在模型完成但检查点尚未落盘时被强制关闭，仍可能重做该节点，不能承诺每个模型请求恰好执行一次。

2026-11-19 取证修复：新视图观察会清除旧元素编号；重复操作检测包含完整可见状态及截图；显式等待按秒执行。2026-11-22 检查点升至版本5，绑定共同评分标准、推断需求标识和执行上限。旧版本2/3/4记录保留供复核，不应恢复为修复后的新评测，请新建 Studio Thread 或前端评审任务。旧报告中因隐藏控件编号冲突导致的“详情不可达”判断不能直接视为被测 UI 缺陷。

执行上限：`UI_JUDGE_MAX_TASK_ACTIONS=40`（每任务操作数）、`UI_JUDGE_MAX_UI_ACTIONS=160`（单 UI 总操作数）、`UI_JUDGE_MAX_TASK_SECONDS=1800`（每任务在步骤之间检查的时间预算）、`UI_JUDGE_L2_MAX_IMAGES=8`（L2 附图数）。达到预算的任务记为 UNVERIFIED，不作为 UI 失败；没有预算的后续任务不执行。时间预算不会中断已经发出的模型请求，单次请求仍由传输超时与有限重试约束，因此不是严格的十分钟总运行上限。规划的任务使用唯一规范 ID，每项从新上下文开始，需自行完成前置操作。

网络策略：`UI_JUDGE_NETWORK=auto` 默认直连，在连接失败时可切换至本机已配置的系统 HTTPS 代理；`direct` 固定直连，`system` 固定使用已有系统代理。两种路径都验证 HTTPS 证书和主机名。SDK 重试关闭，每次模型调用统一最多3次应用层尝试（默认参数）；超时或重试耗尽后停止整个 Judge，并向 Studio 上报原因，不继续对未完成的探索进行评分。系统代理端口无需手动写入项目。日志记录 direct/system-proxy 路径标签，不记录密钥或代理凭据。恢复可以复用已完成的计划等阶段，但尚未完整完成的取证阶段需要重新执行。

本地 Studio 请使用 `启动LangSmith流程图.command`。该启动器启用开发环境的 `--allow-blocking`，兼容 Judge 的同步 Playwright 执行器；这仅是当前本地开发配置，不代表已完成生产云端部署。

独立模型报告接口：`POST /api/judge-critic`。旧静态 Critic 专用接口为 `POST /api/critic-only`。工作流状态：`GET /api/agent-workflow`。Studio 输入的 Payload 接收与原 `/api/critic` 相同的请求对象，证据由后端重新构建。

## 本机依赖

```sh
cd /Users/muj666/Documents/AI-UI
uv pip install --python .venv-agent-workflow/bin/python -r critic-demo-20261104/requirements-studio.txt
.venv-agent-workflow/bin/python -m playwright install ffmpeg
```

浏览器优先复用本机 Google Chrome。Judge 的 `DASHSCOPE_API_KEY` / `DASHSCOPE_BASE_URL` 只从现有工作区 `.env` 或后端环境读取；当前组合配置使 Critic 复用 Judge 配置。密钥不会写入页面或分享文件。

```sh
.venv-agent-workflow/bin/python -m unittest discover -s critic-demo-20261104/tests -v
```

离线测试覆盖顺序、失败恢复、证据复用、ID 映射、截图路径边界和原有接口。真实模型联调结果另存，不与离线测试替身混用。当前没有自动训练，也不能据此宣称已验证优于单 Critic；设计师偏好与改稿需后续另行收集。

## 2026-11-23：共享视觉上下文与一次读图

当前新建评测使用 `shared-visual-context/2.0`，工作流版本为 `judge-critic/1.2`、Judge 检查点为7。初版1.0先独立提取每张图的十维观察，再做Judge判断；两例开发对照未显示质量改善，耗时与token增加，因此改为以下联合方式。

```text
新截图 + DOM/需求/实际动作 → 同一次模型调用：Judge当前任务结果 + 精简视觉事实
                                                ↓ 保存
既有截图 → 复用相同事实 → Judge后续判断／Critic（文字，不再附图）
```

新截图首次出现时，操作决策、验证、L1或L2的当前Judge角色直接看图，同时输出自己的结果和独立的视觉记录；多张新图合在同一角色调用，相同原始像素只附一次。视觉记录保留结构、关键原文、元素的外观和归一化位置及不确定性，不再逐维复写十项评价。Judge及Critic的十维评分标准仍由Critic统一定义，没有缩减。操作产生的新状态仍需首次读取。如果交接时出现Judge尚未见过的附图，仅补读该图一次，计入handoffOnlyImages；不能承诺完整交互流程只有两次模型调用。

这是显式共享的结构化观察，不是供应商会话/KV缓存，也不复用不可见思考。记录不是完整像素，可能遗漏细节，后续角色须结合原始需求、DOM和实际动作独立判断，不能把Judge分数当作事实。保存事实与Judge判断处于同次调用也不能保证两者相互独立。速度、token和质量通过开发对照衡量，不预设一定改善。

记录保存在 `workflow/judge/visual-context.json`；每张图按原始RGB像素及尺寸识别，不依赖路径、PNG编码、证据ID或发送时的缩略图大小。`workflow/shared-context.json` 及工作流状态中的shared_context保存相同contextId。`evidence[].visualContext`关联事实与原图；Critic交接核对像素、尺寸、模型和上下文，不符合时停止，不退回重复发图。sharedContext中的jointReadImages记录与Judge合并读取的图数，handoffOnlyImages记录仅交接补读的图数，firstReadCalls记录首次读图的请求数，criticImageCount应为0；实际模型请求及其图片数以model_calls.jsonl为准。

发送前保存pending，图片请求不自动重试，SDK重试关闭。收到无效结构时保存原文，仅用文字修复，不能补造缺失事实或重传图。修复中断可从已保存文字恢复。如果请求中断或响应落盘前退出，无法确认服务端是否已读图，该图保持失败／未决，本轮停止并提示新建任务。已经保存的事实可跨进程恢复，文字调用保留有限重试。去重保证只限定同一运行；新任务使用新上下文。可选highlight=null只规范为空字符串，5分仍须真实亮点；S1已提供需求时必须引用requirement，不允许以推断字段绕过引用校验。

版本6及以前的中途Judge产物不作为新流程续跑，请新建前端任务或Studio Thread。历史报告保留；独立“仅依据评审”入口仍直接看图。本文描述当前协议，不代表已经完成模型训练或证明多agent优于单agent。

本轮开发回放后还补充三项文字约束：元素仍在视口内时不能声称必须滚动才能看见；多元素/多行关系的问题框须覆盖共同范围；独立初始截图和历史动作不能推断状态丢失。框坐标仍是模型估计，需要结合原图人工复核。两例对照与随后的一次文字专项检查分别记录，专项检查不等于重新验证了完整流程或总体质量。

## 2026-11-25：harness 评审形态（当前默认）

Judge 的探索与 Critic 的评论都在同一条 Judge → Critic 链路上运行，形态变化集中在三点。

**看图方式不变，上下文保存方式改变。** 探索阶段每轮仍携带当前页面截图，操作方式与之前相同；不再要求模型把截图写成结构化图像文本（原 `shared-visual-context` 的视觉记录）。取消这一步后，视觉记录超长导致的整轮作废与纯文字修复调用消失：对照运行中修复调用从 19 次降到 0。

**角色按需取证据。** 探索角色通过工具读取页面与源码：`dom` 读当前文字与控件，`read_code` 按关键词检索 HTML 源码片段（不再每次塞入固定摘要），操作类工具与之前一致。一轮响应可以包含多个调用，避免往返次数随观察次数增长；`UI_JUDGE_HARNESS_MAX_CALLS` 控制单任务调用预算，`UI_JUDGE_MAX_TASK_SECONDS` 控制时间预算。

**Critic 复用真实截图与完整 HTML**，并默认加载 `designer-ui-critic-v2` 经验包（`agent-settings.json` 的 `criticSkill`）。经验包提供检查方向与成立条件，当前界面证据决定评价；输出在原 `scores`/`issues` 之外增加 `designerCritiques`，包含正向与负向评价、引用经验 ID 与适用性说明。前端 Critic 视图新增「设计师评价」面板显示这些条目。

采样按角色设置：探索 0.2（保留路径多样性，避免固定漏检），评分与 Critic 0（保证可比与可复现）。对应 `UI_JUDGE_EXPLORE_TEMPERATURE`、`UI_JUDGE_JUDGE_TEMPERATURE`、`UI_JUDGE_CRITIC_TEMPERATURE`。温度为 0 仍可能因供应商侧因素产生差异，不能据此声称完全可复现。

关闭 harness：`UI_JUDGE_HARNESS=0`，回到原固定步骤循环。旧版 v1/v2 逻辑开关仍保留，但 harness 开启时强制使用直接看图，不生成视觉记录。

对照数据（同一页面、同一份六任务计划）：v1 直接看图 59 次调用/70 张图/31.8 分钟；v2 共享记录 55 次/30 张/77.8 分钟/19 次修复；harness 43 次/54 张/30.2 分钟/0 次修复。Critic 评论条数在单次运行间存在波动，判断质量需多次采样，不能以单轮条数作结论。

## 2026-11-27：Critic 改为工具循环（当前默认）

Critic 原先是一次扁平调用：把 54 条证据、完整 HTML、12 张截图和经验包一次性塞进一个请求，
要求一次返回完整评审 JSON。大页面上这份请求约 5 万输入 token、最多 1 万输出 token，
实测反复超时，其中一个交付对照案例连续三次（12 张图 600 秒、6 张图 600 秒、3 张图 900 秒）都跑不完。

现在 Critic 与 Judge 使用同一套机制。模型拿到一份紧凑索引，用工具按需取证：

| 工具 | 作用 |
| --- | --- |
| `index` | 列出全部证据（状态、布局图、需求、HTML 篇幅） |
| `look` | 查看某张截图；同一张图只传一次，图片按需从任务目录读取 |
| `read` | 读取某状态的页面文字与控件，或原始需求 |
| `code` | 在 HTML 中按关键词检索，返回带行号的片段 |
| `skill` | 读取设计师经验全文与成立条件 |
| `record` | 发现一条问题就记录一条，不等到最后一次性生成 |
| `finish` | 提交十维分数并结束 |

三条约束在循环内强制执行，不满足会把错误回给模型让它自己改：
1. 给了分数的维度，必须真正读过它引用的证据（`look` 或 `read` 触及过）；
2. 评为 1–3 分的维度，必须先 `record` 同维度的问题；
3. 组装结果后立即跑一遍 `review_contract.validate_generated_review`，例如 S4 只引用桌面
   截图会被拒，模型可以补看手机截图再提交。

实测（同一份已保存证据，真实模型）：

| 案例 | 固定路径 | 工具循环 |
| --- | --- | --- |
| 附近外卖 · 交付对照 | 三次超时，未产出 | 7 轮 / 37 次工具调用 / 22.7 分钟 / 5 条问题，4 条带框 |
| 大学选课 | 1 次调用约 6 分钟 / 3 条问题 | 7 轮 / 29 次工具调用 / 12 分钟 / 2 条问题 |

结论是明确的取舍：**大页面上从"跑不完"变成"能跑完"，小页面上更慢、问题数可能略少**。
逐次调用仍需等待模型返回，工具循环把一次大请求拆成多次小请求，往返次数变多。

关闭：`UI_JUDGE_CRITIC_HARNESS=0`。相关预算：`UI_JUDGE_CRITIC_HARNESS_TURNS`（默认 14 轮）、
`UI_JUDGE_CRITIC_HARNESS_CALLS`（默认 40 次）、`UI_JUDGE_CRITIC_HARNESS_TURN_DEADLINE`（单轮 420 秒）。

共享视觉上下文（v2 逻辑）与 Critic 工具循环互斥：工具循环不生成视觉记录，检测到共享上下文时回退到原路径。

