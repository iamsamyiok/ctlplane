# CTL Plane — 面向本地 Agent Harness 的机器优先控制面协议

版本 0.2.0 · 2026-12-31 · 状态：草案 · 取代：0.1.0（纯增量，向后兼容）

> **规范来源说明**：本文档是 [`SPEC.md`](SPEC.md)（英文版）的中文翻译（第 3–15 章保留 0.1 译文，0.2 新增章节已同步），用于方便中文读者
> 理解协议设计。**英文版 `SPEC.md` 是唯一规范性（normative）来源**；中文版属于说明性
> （informative）文本。如果两者在措辞上出现任何分歧，以英文版为准，请以 `SPEC.md` 提交
> issue/PR 的方式修正本文件。本次翻译同步到 0.2.0；章节编号与英文版一一对应。

## 0. 摘要

CTL Plane（ctlplane）是本地 Agent 守护进程（daemon，长驻进程，负责执行 agent 任务）
与其客户端（其他 agent、脚本、GUI）之间的一份极简、机器优先的 HTTP 契约。它把每个
认真的 agent harness 迟早都要做、而今天各家都临时发明一遍的"管道层"标准化：

- 任务提交（队列位置、每任务墙钟预算、沙箱工作目录）
- 显式终态状态机的状态轮询
- 只追加、已脱敏、单调序号的事件流
- 杀整棵进程树的立即取消
- 崩溃安全：重启后遗留任务被终结，绝不静默重跑
- 稳定的 CLI 退出码契约 + stdout 单 JSON 规则

设计公理：**人不读的东西，机器必须能解析。** 面向人类的输出（进度条、散文、ANSI）
属于 UI；控制面只说数字、枚举和 JSON。

非目标（与 0.1 一致）：CTL Plane 不流式传输 LLM token，不定义工具调用层（那是
[MCP](https://modelcontextprotocol.io) 的职责——完整的协议版图对比见
[`docs/research/existing-contracts.md`](docs/research/existing-contracts.md)），
也不是远程/公网 API——它严格是一个回环（loopback）控制面。

**0.2 改了什么。** 0.1 把"单个 harness 与它自己的客户端"之间的回环控制面标准化了。
0.2 保留 0.1 的每一条 MUST 不变（没有字段被删除、没有语义被翻转、没有状态码被挪用），
并新增了一个 daemon 要成为*其他 agent*（而不仅是自己的 CLI）可靠对手方所需要的面：
能力协商、幂等、任务组、artifacts 契约、墙钟之外的预算、心跳租约、事件订阅/断线续传、
稳定的错误码分类、版本协商与弃用政策，以及具名的一致性等级（`core` / `standard` /
`full`）。新增内容全部是可加字段、可选端点或新能力字符串——详见 §21（扩展性与兼容性审计）。

## 1. 术语

| 术语 | 含义 |
|---|---|
| 守护进程 Daemon | 接收并执行任务的长驻进程（默认串行，见 §6.1） |
| 客户端 Client | 驱动守护进程的任意进程（CLI `ctl`、其他 agent、Web GUI 适配器）|
| 任务 Task | 一个工作单元：prompt + 可选执行约束 |
| 会话 Session | （可选）多个任务可共享的具名对话上下文 |
| 终态 | `done`、`failed`、`cancelled`、`timeout`（自 0.1 起不变；0.2 不引入第五个终态，
          任务结束原因的新信息通过可加字段携带，绝不新造一个枚举值）|
| 发现文档 Discovery document | 守护进程写出的、供客户端定位自己的小型 JSON 文件 |
| 幂等键 Idempotency key | *(0.2)* 客户端提供的、用于给任务提交去重的不透明字符串 |
| 任务组 Task group | *(0.2)* 由客户端赋给 N 个独立提交任务的共享标识 |
| Artifact | *(0.2)* 任务声明或产出的一个具名输出文件 |
| 租约 Lease | *(0.2)* 对守护进程存活性（或某任务）的一个限时声明，客户端应通过轮询续约 |
| Profile | *(0.2)* 本规范 MUST 规则的一个具名、可测试子集——`core`、`standard` 或 `full`（§20）|

关键词 MUST、MUST NOT、SHOULD、SHOULD NOT、MAY 按
[RFC 2119](https://www.rfc-editor.org/rfc/rfc2119) 解释。

## 2. 符合性与版本

- 协议版本是 MAJOR.MINOR 字符串（本文档：`0.2`）。
- MINOR 递增只做加法：新增可选字段、新增端点、新增事件类型、新增能力字符串。
  客户端 MUST 容忍未知字段、端点、事件类型与能力。**0.2 相对 0.1 是一次 MINOR
  递增**：任何只认识 0.1 的客户端，和任何只实现 0.1 的守护进程，在与一个从不声明
  或从不触发 0.2 专属能力的 0.2 对端通信时，仍然是正确的。
- MAJOR 递增可以打破语义，且 MUST 同步提升守护进程声明的版本号。
- 实现在心跳与发现文档中声明 `"protocol_version": "0.2"`，并 MAY 声明能力（§13）。
- **（0.2，可加）版本协商。** 客户端 MAY 在任意请求上发送头部
  `X-Ctlplane-Protocol-Version: <MAJOR.MINOR>`（或查询参数
  `?protocol_version=<MAJOR.MINOR>`），声明自己理解的最高协议版本。
  - 若该头部缺失，守护进程 MUST 表现得与面对 0.1 客户端完全一致（完全向后兼容；
    符合性检查 **V01**）。
  - 若该头部声明的 MAJOR 版本守护进程未实现，守护进程 MUST 回复
    `400 {"error": "...", "code": "E_VERSION_UNSUPPORTED"}`（符合性检查 **V02**）。
  - 若该头部声明的 MINOR 版本低于守护进程自身，守护进程 SHOULD 尽力省略本应附带
    的 0.2 专属字段（SHOULD 而非 MUST——具体降级行为由实现定义；标记为**待测**，
    离线 mock 无法观测真实守护进程的降级保真度）。
- **（0.2）弃用政策。** 字段或端点 MUST NOT 在同一 MAJOR 版本内被删除。被弃用的
  字段 MUST 在引入替代品之后至少再持续一个 MINOR 版本原样发出，且 CHANGELOG
  MUST 明确说明。截至 0.2.0，没有任何字段被弃用。

> 注：第 3–15 章为 0.1 中文规范文本原文保留（0.2 对这些章节的增补见英文版
> `SPEC.md` 对应小节，如 §4.1、§7.3、§9、§12.1）；如有分歧以英文版为准。

## 3. 传输与发现

- 守护进程**必须**只监听 `127.0.0.1`（或 Unix socket），**禁止**绑定外部接口。
- 请求/响应为 HTTP/1.1 + UTF-8 JSON（特别注明除外）。
- 守护进程**必须**在启动时写**发现文档**，并随心跳刷新其新鲜度。路径由实现自定
  （参考实现：`~/.freehand/daemon.json`）。必需键：

```json
{
  "pid": 12345,
  "port": 8412,
  "token": "hex-or-random-string",
  "version": "0.6.5",
  "protocol_version": "0.1",
  "started_ms": 1798350387907,
  "last_beat_ms": 1798350990000
}
```

- 客户端**应当**把 `now_ms - last_beat_ms` 超过心跳周期 3 倍以上的发现文档视为过期
  （守护进程推定死亡）。

## 4. 认证

- 每个请求**必须**携带发现文档中的 `token`。
- （0.2.2）标准 token 头名为 `X-Ctlplane-Token`，0.2.2 守护进程**必须**
  接受该头（一致性检查 **P07**）；发现文档**必须**声明
  `"token_header"` 写明实际接受的头名（检查 **P08**），客户端**必须**
  按声明发送。此前版本头名由实现自定且无处可查，导致一家客户端连不上
  另一家守护进程（2027-01-01 实测 401）。兼容期：守护进程**可以**同时
  接受旧自定头名（参考实现 `X-Freehand-Token`）；发现文档无
  `token_header` 时，客户端**应当**双发标准头与已知旧头。
- 无效/缺失 token **必须**返回 `401 {"error": "…"}`。
- token **应当**每次启动重新生成，熵 ≥ 96 bit。
- （0.2 可选，能力 `auth.scopes`）三档 token：`read` 只读
  （`task.read`/`events.read`）、`submit` 派活+取消自己任务、
  `admin` 全部含 `shutdown`；每启动各自再生，发现文档
  `tokens:{read,submit,admin}` 发布（旧 `token` 字段=admin 档），
  文件权限收紧（0600）；越权返回 `403 E_FORBIDDEN`。

## 5. 端点

核心（除注明外全部必需）：

| 方法 | 路径 | 用途 |
|---|---|---|
| `POST` | `/api/task` | 提交任务 |
| `GET` | `/api/task/{id}` | 轮询状态 |
| `DELETE` | `/api/task/{id}` | 取消（§8） |
| `GET` | `/api/tasks` | 任务列表 |
| `GET` | `/api/events/{id}?since=N` | 取 `seq >= N` 的事件 |
| `GET` | `/api/heartbeat` | 存活与元数据 |
| `POST` | `/api/shutdown` | 优雅关停（§10） |

可选（`config.api` 能力）：`GET /api/config`（脱敏）、`POST /api/config`。

## 6. 任务模型

### 6.1 提交

`POST /api/task` 请求体：

| 字段 | 类型 | 必需 | 规则 |
|---|---|---|---|
| `prompt` | string | ✓ | 非空 |
| `workdir` | string | – | 绝对路径且必须已存在，否则可 `400` |
| `max_seconds` | uint | – | 墙钟预算秒数；`0`=不限；默认值由实现定义并文档化 |
| `session_id` | string | – | `[A-Za-z0-9_-]{1,80}`；复用即续接该会话上下文 |

响应 `200`：

```json
{"task_id":"t-1a2b-001","state":"queued","queue_pos":1,
 "workdir":"~/.impl/work/t-1a2b-001","max_seconds":1800,"session_id":"chat-x1"}
```

- `task_id` 在一次守护进程运行内必须唯一。
- 校验失败（空 prompt、workdir 不存在、session_id 非法）**必须** `400`。
- 默认**串行**执行（同一时刻至多一个 `running`，v0.1 语义）。
  （0.2 additive 修订）守护进程可并行执行至配置上限，此时**必须**
  广告能力 `tasks.parallel` 并在心跳报 `max_concurrency>=2`
  （及 `running_count`/`current_tasks`）；`queue_pos` 为提交时
  非终态任务中的 FIFO 序位，非等待估计；取消/预算/事件 seq
  语义不变。一致性检查 C01（并行）/S01（权限档）。

### 6.2 状态机

```
queued → running → done | failed | timeout
   │         │
   │         └── DELETE（任意非终态）→ cancelled
   └── 守护进程关停/崩溃 → 终结为 failed(interrupted:true)，绝不重跑
```

`GET /api/task/{id}` 响应（✓ = 必需）：

```json
{"task_id":"t-1a2b-001","state":"running","terminal":false,
 "phase":"llm_call","turn":2,"provider":"ark","workdir":"…",
 "max_seconds":1800,"deadline_ms":1798352187000,"event_age_ms":812,
 "cancel_requested":false,"session_id":"chat-x1"}
```

- ✓ `task_id`、`state`、`terminal`
- 应当提供：`phase`、`turn`、`provider`、`workdir`、`max_seconds`、`deadline_ms`、
  `event_age_ms`、`cancel_requested`、`exit`、`interrupted`、`error`、`session_id`
- 终态成功时 `exit` 应描述结果，如
  `{"status":"done","reply_short":"…","turns":2,"calls":1,"attempts":2,"providers":["ark"]}`。
- `interrupted: true` 表示该任务由对账终结，从未重跑（§10）。

### 6.3 列表

`GET /api/tasks` → `{"count":N,"tasks":[…状态对象…]}`。顺序由实现定义，客户端不得依赖。

## 7. 事件

`GET /api/events/{id}?since=N` →

```json
{"task_id":"t-1a2b-001","state":"running","count":3,
 "events":"{\"seq\":0,\"ts\":1798350393148,\"type\":\"turn_start\",\"data\":{\"turn\":1}}\n…"}
```

- `events` 是**换行分隔的 JSONL 字符串**（流式友好；每行一个 JSON 对象，行尾无换行）。
  `count` 为返回行数。
- `since` 语义：返回 `seq >= since` 的事件；`since=0` 返回全部。
- 每行信封：`{"seq": int, "ts": epoch_ms, "type": string, "data": object}`。
- `seq` 每任务从 `0` 起单调递增。
- 客户端必须忽略未知 `type`。

### 7.1 核心事件类型

| `type` | `data`（典型键） | 含义 |
|---|---|---|
| `turn_start` | `turn` | 一轮 agent 回合开始 |
| `llm_try` | `attempt`, `provider`, `rank`, `timeout_s` | 模型调用开始 |
| `llm_done` | `attempts`, `cached`, `in_tok`, `out_tok`, `provider`, `turn` | 模型调用成功 |
| `llm_error` | `class`, `provider` | 调用失败；`class` ∈ `retry`, `retry-exhausted`, `switch` |
| `route_switch` | `from`, `to` | 供应商池故障切换 |
| `route_skip` | `provider` | 供应商被跳过（如限流） |
| `tool_call` | `call_id`, `tool`, `summary` | 工具调用开始 |
| `tools_done` | `count` | 工具批次结束 |
| `tool_abort` | `tool` | 工具被中止（取消/超时） |
| `gate_blocked` | `tool`, `summary` | 审批门禁拦截危险调用 |
| `task_stop` | `reason` | 取消/超时/预算触发的停止 |
| `task_end` | `final_state` | 进入终态 |

允许出现额外字段。除注明外 `data` 键均为提示性质。

### 7.2 脱敏

`tool_call.summary`（及 `llm_error` 文本）**必须**脱敏：bearer token、API key 形态、
`key=value` 秘密必须打码；摘要**应当** ≤ 200 字符。

## 8. 取消

- `DELETE /api/task/{id}` **必须**立即返回（≤ 1 秒）——典型为 `200` + 当前状态——
  并**必须**使运行中任务到达 `cancelled`。
- 守护进程**必须**杀掉任务 shell 与工具的整棵进程树。
- 取消**必须**幂等；取消已终态任务返回其状态。
- 端到端停止延迟**应当** ≤ 2 秒（即使 LLM 调用或 shell 命令正在执行中）。

## 9. 预算

- `max_seconds` 是整任务的墙钟预算；超时**必须**使任务进入 `timeout`。
- `max_seconds: 0` 表示不限。默认预算由实现定义并**应当**文档化。

## 10. 重启对账与关停

- 启动时，守护进程**必须**把上一实例遗留的 `queued`/`running` 任务终结为
  `failed`（`interrupted: true`），**禁止**重跑。
- `POST /api/shutdown` **必须**先答 `200`，随后：杀运行中的进程树、中断当前任务、
  终结排队任务（`cancelled`、`interrupted: true`）、删除发现文档、退出。

## 11. 客户端契约（ctl 式 CLI）

参考客户端（守护进程配套 CLI）**必须**实现：

| 退出码 | 含义 |
|---|---|
| `0` | 成功 |
| `1` | 任务失败 / 取消 / 超预算 |
| `2` | 守护进程不可达 |
| `3` | 等待超时（任务可能仍在跑） |
| `4` | 用法错误 / 任务不存在 |

- 机器可读子命令的 **stdout 必须是恰好一个 JSON 文档**；人类向内容一律走 stderr。
- `submit --wait` 把终态 JSON 打到 stdout，提交回执打到 stderr。

## 12. 错误模型

错误统一为 `{"error": "…"}`：`400` 校验 · `401` 认证 · `404` 任务不存在 ·
`503` 关停中/不可用。客户端必须把非 JSON 错误体视为不透明。

## 13. 能力协商

`GET /api/heartbeat` 返回：

```json
{"alive":true,"pid":12345,"port":8412,"version":"0.6.5","protocol_version":"0.1",
 "queue_len":0,"current_task":null,
 "reconciled_at_startup":{"queued":0,"running":0},
 "capabilities":["events.since","events.jsonl","cancel.immediate","cancel.tree-kill",
                 "sandbox.workdir","sessions","config.api","reconciliation"]}
```

- `capabilities` 是开放字符串集合。v0.1 定义：`events.since`、`events.jsonl`、
  `cancel.immediate`、`cancel.tree-kill`、`sandbox.workdir`、`sessions`、
  `config.api`、`reconciliation`。
- 客户端必须容忍未知能力与缺失 `capabilities`。

## 14. 扩展规则

1. 任意位置的可加 JSON 字段：允许；客户端必须忽略未知字段。
2. 新端点：**应当**置于 `/api/` 下；未知路径**必须** `404`，不得 500。
3. 新事件类型：允许；扩展类型**应当**用 `x-<vendor>.` 前缀。
4. 破坏性变更：升 MAJOR 并同步发现文档的 `protocol_version`。

## 15. 安全注记（建议级）

- 仅回环绑定是威胁模型的根基；本协议不保护暴露到网络的守护进程。
- 控制面前的 Web GUI 适配器**应当**：用不可猜的 URL token 保护页面、API 调用要求
  token 头、放行缺失 `Origin` 的同源 `GET`（浏览器 fetch 语义）、拒绝跨源 `Origin`。
- 发现文档含 bearer token；实现**应当**存放在用户私有数据目录并在关停时删除。

## 16. 幂等（0.2，可选 —— 能力 `idempotency.key`）

客户端 MAY 在提交任务时附带 `idempotency_key`。声明了 `idempotency.key` 能力的
守护进程 MUST 在收到与此前某次提交相同、尚未过期的 `idempotency_key` 时，返回该
**既有**任务的当前状态（同一 `task_id`，当前 `state`），HTTP 200，而不是创建新
任务。未声明该能力的守护进程 MUST 接受该字段（按可加字段的通用规则）但 MAY 忽略
它，每次都创建新任务。详见 `SPEC.md` §16。

## 17. 任务组（0.2，可选 —— 能力 `tasks.groups`）

客户端 MAY 给任意数量的独立提交任务打上相同的 `task_group_id`。声明了
`tasks.groups` 能力的守护进程 MUST 暴露 `GET /api/task-groups/{group_id}`，
返回该组的聚合状态（计数、按状态分类、任务 ID 列表）。0.2 中任务组只是扁平的聚合
标签，不含依赖/DAG 语义——详见 `SPEC.md` §17 与 `docs/ROADMAP.md`。

## 18. Artifacts（0.2，可选 —— 能力 `artifacts.declare`）

客户端 MAY 在提交时声明 `expected_artifacts`（相对路径）。声明了
`artifacts.declare` 能力的守护进程 MUST 在任务到达终态时，把实际存在的每个
artifact 的 `name`/`path`/`size`/`sha256`/`produced_ms` 填入状态对象的
`artifacts` 数组。这是一份"声明与报告"契约，不是字节传输协议——详见 `SPEC.md` §18。

## 19. 心跳租约（0.2，可选 —— 能力 `heartbeat.lease`）

声明了 `heartbeat.lease` 能力的守护进程 MUST 在每次心跳与发现文档中包含
`"lease_seconds": N`。这只是对*客户端*存活性假设的建议，不是带防护令牌的分布式
租约，也不授予任何独占访问权——详见 `SPEC.md` §19。

## 20. 一致性等级（Profile，0.2）

| Profile | 要求 |
|---|---|
| `core` | 全部 0.1 MUST 检查：P01–P06、L01–L06、L10 |
| `standard` | `core` + 版本协商（V01–V02）+ §12.1 错误码表（在声明任一 0.2 能力时出现）+ L11（纯 0.1 形态提交仍被接受） |
| `full` | `standard` + 守护进程所声明的每一项 0.2 能力对应的检查：I01/I02、G01、A01、B01、E01、S01 |

详见 `SPEC.md` §20 与 `conformance/README.md`。

## 21. 扩展性与兼容性审计（0.2）

0.1 的终态集合、核心端点形状、认证基线、退出码、错误体形状、取消语义、重启对账、
能力协商机制——全部未变；0.2 的新增内容全部是可加字段、可选端点或能力字符串的新
成员。完整的逐条审计表见 `SPEC.md` §21。

## 附录 A — 示例流程

见 `SPEC.md` 附录 A（命令行示例在中英文版本中完全一致，此处不重复给出以避免复制
漂移）。

## 附录 B — 符合性测试套件

`conformance/agentctl_conformance.py`（仅标准库）对一个运行中的守护进程执行
MUST 级检查：0.1 的全部检查（心跳 schema、token 拒绝、提交/轮询形状、`since`
语义、取消延迟、预算→超时），加上 0.2 新增检查（幂等、任务组、artifacts、预算、
SSE、版本协商）。需要可用模型后端的检查会优雅降级为 SKIP 并给出原因。纯标准库
的 mock 参考服务端（`conformance/mock_server.py`）实现了全部 0.1 与 0.2 能力，
使整套测试可以完全离线运行——见 `conformance/README.md` 获取确切命令与最近一次
真实运行记录。

## 附录 C — 参考实现

freehand-rs（Rust，单一二进制）端到端实现了 ctlplane 0.1：守护进程、`ctl`
客户端、按任务的沙箱、立即杀树取消与对账。其 GUI 适配器演示了 §15 的 Web 建议。
截至本文档，freehand-rs 尚未实现 §16–§19 的 0.2 能力；`docs/ROADMAP.md` 提议
在把 0.2 任何部分提升出"草案"状态之前，由 freehand-rs 与第二个独立 harness
（`learning-harness`）共同验证互操作性。

## 附录 D — 0.2 JSON Schemas

`schemas/` 目录为任务提交、任务状态、事件信封、错误体、心跳/能力文档、artifact
对象提供了机器可校验的 JSON Schema（draft 2020-12）文档，作为本规范性文字的说明
性配套——如有分歧，以本文档（及其英文版 `SPEC.md`）的正文为准。

---
许可证：MIT。本规范以 git 版本化管理；如需修改请提交 Pull Request。
