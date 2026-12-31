# CTL Plane — 面向本地 Agent Harness 的机器优先控制面协议

版本 0.1.0 · 2026-12-30 · 状态：草案

## 0. 摘要

CTL Plane（`ctlplane`）是一份极简、机器优先的 HTTP 契约，约束两个角色：**本地 Agent
守护进程**（长驻进程，串行执行任务）与它的**客户端**（其他 agent、脚本、GUI）。它把每
个认真的 agent harness 迟早要做、而今天各家都临时发明一遍的"管道层"标准化：

- 任务提交（队列位置、每任务墙钟预算、沙箱工作目录）
- 状态轮询（显式的终态状态机）
- 只追加、已脱敏、单调序号的事件流
- 即时取消（杀整棵进程树）
- 崩溃安全：重启后遗留任务被终结，绝不静默重跑
- 稳定的 CLI 退出码契约 + stdout 单 JSON 规则

**设计公理**：*人不会读的东西，机器必须能解析。* 人类向的输出（进度条、散文、ANSI）
属于 UI；控制面只说数字、枚举和 JSON。

**非目标**：CTL Plane 不流式传输 LLM token，不定义工具调用层（那是
[MCP](https://modelcontextprotocol.io) 的活），也不是远程/公网 API——它是严格的回环
控制面。

## 1. 术语

| 术语 | 含义 |
|---|---|
| **守护进程 Daemon** | 接收任务并串行执行的长驻进程 |
| **客户端 Client** | 驱动守护进程的任何进程（`ctl` CLI、其他 agent、Web GUI 适配器） |
| **任务 Task** | 一条工作单元：prompt 加可选执行约束 |
| **会话 Session** | （可选）多个任务共享的具名对话上下文 |
| **终态** | `done`、`failed`、`cancelled`、`timeout` |
| **发现文档** | 守护进程写下的、供客户端定位自己的小型 JSON 文件 |

**MUST / MUST NOT / SHOULD / MAY** 按 [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119)
解释。

## 2. 符合性与版本

- 协议版本为 `MAJOR.MINOR` 字符串（本文：`0.1`）。
- `MINOR` 递增**只做加法**：新增可选字段、端点、事件类型。客户端必须容忍未知字段、
  端点与事件类型。
- `MAJOR` 递增允许破坏语义，且必须同步更新守护进程声明的版本。
- 实现必须在心跳与发现文档中声明 `"protocol_version": "0.1"`，并可声明能力
  （§13）。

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
- 头名由实现自定（参考实现：`X-Freehand-Token`）。
- 无效/缺失 token **必须**返回 `401 {"error": "…"}`。
- token **应当**每次启动重新生成，熵 ≥ 96 bit。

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
- v0.1 任务**串行**执行（同一时刻至多一个 `running`）。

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

## 附录 A — 示例流程

```bash
TOKEN=$(python -c "import json;print(json.load(open('$HOME/.freehand/daemon.json'))['token'])")
H="X-Freehand-Token: $TOKEN"
BASE=http://127.0.0.1:8412

curl -s -H "$H" "$BASE/api/heartbeat"
curl -s -X POST -H "$H" -H "Content-Type: application/json" \
  -d '{"prompt":"summarize README.md in 3 bullets","max_seconds":600}' \
  "$BASE/api/task"
# → {"task_id":"t-9c21-003","state":"queued","queue_pos":1,…}

curl -s -H "$H" "$BASE/api/task/t-9c21-003"           # 轮询
curl -s -H "$H" "$BASE/api/events/t-9c21-003?since=0" # JSONL 事件
curl -s -X DELETE -H "$H" "$BASE/api/task/t-9c21-003" # 取消
```

## 附录 B — 符合性测试

`conformance/agentctl_conformance.py`（仅标准库）对运行中的守护进程执行 MUST 级检查：
心跳模式、token 拒绝、提交/轮询形态、`since` 语义、取消延迟、预算→`timeout`，以及
（可选开启的）关停终结检查。需要模型后端的检查会自动降级为 `SKIP` 并说明原因。
用法见 `conformance/README.md`。

## 附录 C — 参考实现

[freehand-rs](https://github.com/iamsamyiok/freehand-rs)（Rust，单二进制）端到端实现了
ctlplane 0.1：守护进程、ctl 客户端、每任务沙箱、即时杀树取消与重启对账。其 GUI 适配器
演示了 §15 的 Web 建议。

---

*许可证：MIT。本规范以 git 版本化；修改请走 Pull Request。*
