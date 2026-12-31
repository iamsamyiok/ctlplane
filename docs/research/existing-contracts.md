# Existing agent-contract landscape — research for ctlplane v0.2

Research date: **2026-12-31**. All sources below were fetched live on that date; where
a source itself shows an older publication date, that date is noted separately from
the access date. Every factual claim about another protocol in this document carries
an inline primary-source link; where no primary source could be found, the text says
so explicitly rather than guessing. No URL, version number, or ecosystem-size figure
in this document is invented — anything not traceable to a cited source is phrased as
"not verified" / "查不到" in §7.

## 1. Why this document exists

ctlplane's SPEC.md governs one narrow thing: the **loopback control plane** between an
agent harness's own daemon and its own clients (submit/poll/cancel a task, stream its
events, survive a crash, exit with a stable code). It does not touch how an LLM calls a
tool, and it does not touch how two independent agents, on two different machines run
by two different vendors, discover and talk to each other. Those are the jobs of other,
already-existing protocols. Before proposing ctlplane as a piece of "the contract
agents need to talk to agents," this document surveys what already covers that ground,
so ctlplane's scope claim — a gap in the *control-plane* layer, not a second MCP or a
second A2A — can be checked against the record rather than asserted.

## 2. Method

Source count (verified 2026-12-31 against this file): 102 inline citations
pointing to 35 unique URLs. Most are primary sources (official spec, official
GitHub org, or official project site); the few secondary sources are flagged
as such where they appear. Earlier summaries quoting "24" or "26" sources
were miscounts and are superseded by this line.

For each protocol: one or more primary sources (official spec, official GitHub org, or
official project site), a research-date-stamped read of what it defines across nine
axes (positioning layer, transport, discovery, identity/auth, task lifecycle,
events/streaming, cancellation, error model, versioning/governance and rough ecosystem
scale), and an explicit note when a claim could not be verified from a primary source
in the time available. Numbers describing "how big" an ecosystem is (member counts,
GitHub stars, adopter counts) are deliberately omitted unless a primary source states
them as of a dated page — this report does not estimate or round such figures.

## 3. Protocol-by-protocol notes

### 3.1 Model Context Protocol (MCP)

- **Positioning layer:** tool/data-access face — "agent ↔ tool/resource," i.e. how one
  LLM-backed client calls out to a server exposing tools, resources and prompts. Not
  agent-to-agent.
- **Primary sources:** official spec site [modelcontextprotocol.io/specification](https://modelcontextprotocol.io/specification/2025-11-25) and the versioned basic-protocol page [modelcontextprotocol.io/specification/2025-11-25/basic](https://modelcontextprotocol.io/specification/2025-11-25/basic); official spec repo [github.com/modelcontextprotocol/modelcontextprotocol](https://github.com/modelcontextprotocol/modelcontextprotocol) ([Model Context Protocol](https://modelcontextprotocol.io/specification/2025-11-25); [Model Context Protocol](https://modelcontextprotocol.io/specification/2025-11-25/basic); [modelcontextprotocol/modelcontextprotocol: Specification and documentation for the Model Context Protocol · GitHub](https://github.com/modelcontextprotocol/modelcontextprotocol)).
- **Transport:** JSON-RPC 2.0 messages (request/response/notification) over a
  pluggable transport; the spec is explicit that "all implementations MUST support the
  base protocol and lifecycle management components," with other components optional ([Model Context Protocol](https://modelcontextprotocol.io/specification/2025-11-25/basic)).
- **Discovery/negotiation:** capability negotiation is part of lifecycle management —
  client and server exchange supported feature sets at connection init (per the
  spec's component breakdown: base protocol, lifecycle management, authorization,
  server features, client features, utilities) ([Model Context Protocol](https://modelcontextprotocol.io/specification/2025-11-25/basic)).
- **Identity/auth:** a dedicated authorization framework for HTTP-based transports;
  stdio transports are told explicitly *not* to follow that framework and to take
  credentials from the environment instead ([Model Context Protocol](https://modelcontextprotocol.io/specification/2025-11-25/basic)).
- **Task lifecycle:** request/response calls to tools/resources/prompts; MCP does not
  define a long-running, pollable "task" object with queueing the way ctlplane or A2A
  do — it is call-oriented, not task-oriented, which is exactly the gap ctlplane and
  A2A each fill in their own layer.
- **Versioning:** dated version strings (e.g. `2025-11-25`, `2026-07-28`) rather than
  semantic MAJOR.MINOR; a 2026-07-28 revision introduced "a stateless protocol core,
  Multi Round-Trip Requests, header-based routing, cacheable list results,
  authorization hardening, [and] a formal extensions framework" per the project's own
  blog post ([modelcontextprotocol/blog/content/posts/2026-07-28-spec-ga/index.md at main · modelcontextprotocol/modelcontextprotocol ](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/blog/content/posts/2026-07-28-spec-ga/index.md)).
- **Governance:** hosted on the `modelcontextprotocol` GitHub org with its own
  specification repo; original steward is Anthropic, now with multi-vendor SDK
  contributions (evidenced by the Tier-1 SDK language of the 2026-07-28 release notes) ([modelcontextprotocol/modelcontextprotocol: Specification and documentation for the Model Context Protocol · GitHub](https://github.com/modelcontextprotocol/modelcontextprotocol); [modelcontextprotocol/blog/content/posts/2026-07-28-spec-ga/index.md at main · modelcontextprotocol/modelcontextprotocol ](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/blog/content/posts/2026-07-28-spec-ga/index.md)).

### 3.2 Agent2Agent Protocol (A2A)

- **Positioning layer:** peer face — "agent ↔ agent," explicitly designed so opaque
  agentic systems built on different frameworks/vendors can delegate tasks to each
  other without sharing internal state. This is the layer most often compared to, and
  most often confused with, ctlplane's control-plane layer; they are adjacent, not
  identical (see §5).
- **Primary source:** official specification [github.com/a2aproject/A2A/blob/main/docs/specification.md](https://github.com/a2aproject/A2A/blob/main/docs/specification.md), accessed 2026-12-31, which at that time stated "Latest Released Version 1.0.0" ([A2A/docs/specification.md at main · a2aproject/A2A · GitHub](https://github.com/a2aproject/A2A/blob/main/docs/specification.md)).
- **Transport:** three first-class bindings over one canonical Protocol-Buffers data
  model — JSON-RPC 2.0 over HTTP(S), gRPC over HTTP/2, and HTTP+JSON/REST — with a
  documented method-mapping table so the three bindings stay semantically equivalent ([A2A/docs/specification.md at main · a2aproject/A2A · GitHub](https://github.com/a2aproject/A2A/blob/main/docs/specification.md)).
- **Discovery:** the **Agent Card**, a JSON document at the well-known URI
  `/.well-known/agent-card.json`, describing identity, capabilities, skills, supported
  interfaces/bindings and security schemes; Agent Cards MAY be signed with JWS (RFC
  7515) over a JCS-canonicalized (RFC 8785) payload ([A2A/docs/specification.md at main · a2aproject/A2A · GitHub](https://github.com/a2aproject/A2A/blob/main/docs/specification.md)).
- **Identity/auth:** treats agents as standard enterprise web applications — TLS is
  required in production, and auth schemes (API key, HTTP auth, OAuth2, OpenID
  Connect, mTLS) are declared per-agent in the Agent Card's `securitySchemes`; a
  dedicated in-task authorization flow (`TASK_STATE_AUTH_REQUIRED`) lets an agent ask
  its *client* to go fetch a credential out-of-band mid-task ([A2A/docs/specification.md at main · a2aproject/A2A · GitHub](https://github.com/a2aproject/A2A/blob/main/docs/specification.md)).
- **Task lifecycle:** `Task` is the core stateful unit, with an explicit terminal-state
  set (`TASK_STATE_COMPLETED/FAILED/CANCELED/REJECTED`) plus interrupted states
  (`TASK_STATE_INPUT_REQUIRED`, `TASK_STATE_AUTH_REQUIRED`); operations include
  SendMessage, SendStreamingMessage, GetTask, ListTasks (cursor-paginated, newest
  first), CancelTask, SubscribeToTask, and a full CRUD set for push-notification
  (webhook) configs ([A2A/docs/specification.md at main · a2aproject/A2A · GitHub](https://github.com/a2aproject/A2A/blob/main/docs/specification.md)).
- **Events/streaming:** three complementary delivery mechanisms by design — polling
  (`GetTask`), SSE streaming (`SendStreamingMessage`/`SubscribeToTask`), and
  server-initiated webhook push notifications, each with its own best-fit scenario
  documented in the spec ([A2A/docs/specification.md at main · a2aproject/A2A · GitHub](https://github.com/a2aproject/A2A/blob/main/docs/specification.md)).
- **Cancellation:** `CancelTask` is explicitly idempotent but success is *not*
  guaranteed — "the server will attempt to cancel the task" — a materially weaker
  guarantee than ctlplane's MUST-idempotent, MUST-kill-the-tree, ≤2s-target
  cancellation contract (see §5 comparison) ([A2A/docs/specification.md at main · a2aproject/A2A · GitHub](https://github.com/a2aproject/A2A/blob/main/docs/specification.md)).
- **Error model:** a fixed set of A2A-specific error types (`TaskNotFoundError`,
  `TaskNotCancelableError`, `UnsupportedOperationError`, `VersionNotSupportedError`,
  etc.) with one canonical mapping table to JSON-RPC codes (`-32001`…`-32009`), gRPC
  status codes, and HTTP status codes per binding ([A2A/docs/specification.md at main · a2aproject/A2A · GitHub](https://github.com/a2aproject/A2A/blob/main/docs/specification.md)).
- **Versioning:** MAJOR.MINOR (patch excluded from compatibility negotiation);
  clients MUST send an `A2A-Version` HTTP header (or request parameter) on every
  request once they rely on anything past the 0.3 baseline, and servers MUST return
  `VersionNotSupportedError` for an unsupported version ([A2A/docs/specification.md at main · a2aproject/A2A · GitHub](https://github.com/a2aproject/A2A/blob/main/docs/specification.md)).
- **Governance:** donated by Google to the Linux Foundation; a 2026-11-17 post from
  the AAIF (an agentic-AI industry forum) states A2A launched in April 2025 "with
  founding organizations like AWS, Cisco, Google, Microsoft, Salesforce, SAP, and
  ServiceNow" ([A2A joins AAIF’s open agentic stack](https://aaif.io/blog/a2a-joins-aaif)).

### 3.3 Agent Communication Protocol (ACP) — IBM Research / BeeAI lineage

> **Naming warning (explicitly requested):** "ACP" is heavily overloaded. This section
> is about IBM Research's REST-based protocol for the BeeAI framework. §3.4 covers a
> *different* "ACP" — the Agntcy Collective's "Agent Connect Protocol." They are
> unrelated projects that happen to share an acronym, and public writing conflates them
> constantly; this report keeps them in separate subsections for exactly that reason.

- **Positioning layer:** was pitched as a peer/discovery face similar to A2A — "an open
  standard for agent-to-agent communication," built to make agents from different
  frameworks (LangGraph, CrewAI, BeeAI) interoperate ([Multi-agent contract management with BeeAI](https://www.ibm.com/think/tutorials/build-multi-agent-contract-management-system-beeai-framework)).
- **Primary source and current status:** the IBM Research project page now opens with
  **"IMPORTANT UPDATE — ACP is now part of A2A under the Linux Foundation!"**
  [research.ibm.com/projects/agent-communication-protocol](https://research.ibm.com/projects/agent-communication-protocol) ([Agent Communication Protocol (ACP)](https://research.ibm.com/projects/agent-communication-protocol)).
  The Linux Foundation AI & Data community blog confirms the mechanism: *"As part of
  this transition, the ACP team will be winding down active development and will
  begin contributing its technology and expertise directly to A2A. Migration paths and
  documentation will be provided to help ACP users seamlessly move to A2A"*
  [lfaidata.foundation, 2025-08-29/2025-09-04 post] ([ACP Joins Forces with A2A – LFAI &amp; Data](https://lfaidata.foundation/communityblog/2025/08/29/acp-joins-forces-with-a2a-under-the-linux-foundations-lf-ai-data/)). IBM's own "What is
  ACP?" explainer page repeats, nearly verbatim, that the ACP team is winding down and
  contributing to A2A ([What is Agent Communication Protocol (ACP)?](https://www.ibm.com/think/topics/agent-communication-protocol)).
- **Implication for this report:** ACP (IBM/BeeAI) is a **historical, now-merged**
  protocol as of the 2025-08-29 announcement — more than a year before this research
  date. It is documented here for completeness and because the user's prompt
  explicitly asked for it, but it is not an independent, currently-maintained
  alternative to compare ctlplane against; its technical content is being absorbed
  into A2A (§3.2).
- **What is not independently verified:** the *exact* scope of what BeeAI/ACP
  technology survives inside A2A (feature-by-feature) was not checked against A2A's
  changelog in this research pass — flagged as 查不到 in §7, not asserted either way.

### 3.4 Agent Connect Protocol (ACP) — AGNTCY Collective

> See the naming warning in §3.3 — this is a **different protocol** that also
> abbreviates to "ACP."

- **Positioning layer:** invocation/config face — "a standard interface to invoke and
  configure remote agents over an API," REST-based, specified directly as an OpenAPI
  document rather than a bespoke schema language ([agntcy/acp-spec: Agent Connect Protocol Specification · GitHub](https://github.com/agntcy/acp-spec)).
- **Primary source:** [github.com/agntcy/acp-spec](https://github.com/agntcy/acp-spec)
  — "This repo contains the specification of Agent Connect Protocol (ACP) proposed by
  the Agntcy Collective... The protocol is specified in OpenAPI, a REST-based schema
  specification" ([agntcy/acp-spec: Agent Connect Protocol Specification · GitHub](https://github.com/agntcy/acp-spec)). License: Apache 2.0, copyright "AGNTCY Contributors" ([agntcy/acp-spec: Agent Connect Protocol Specification · GitHub](https://github.com/agntcy/acp-spec)).
- **Ecosystem:** AGNTCY's own GitHub org describes itself as "an open source framework
  designed to enable standardized discovery, orchestration, and collaboration between
  AI agents across different frameworks and platforms (LangGraph, LlamaIndex, CrewAI,
  etc.)" ([AGNTCY · GitHub](https://github.com/agntcy)); a Cisco Outshift blog (2025-12-23) frames AGNTCY as building
  infrastructure for an "Internet of Agents" ([From concept to code: AGNTCY’S Internet of Agents is now on GitHub](https://outshift.cisco.com/blog/ai-ml/agntcy-internet-of-agents-is-on-github)). A related, separately-named
  AGNTCY component, the Agent Gateway Protocol (AGP), was renamed to **SLIM**
  (Secure Low-Latency Interactive Messaging) per an AGNTCY governance-repo pull
  request dated 2026-11-01 — a good example of why version/name claims in this space
  need a dated primary source rather than being carried over from memory ([rename AGP to SLIM and add sub-project repo links by polaaditya · Pull Request #84 · agntcy/governance · GitHub](https://github.com/agntcy/governance/pull/84/changes)).
- **Status note (verified 2026-12-31):** the `agntcy/acp-spec` GitHub
  repository is archived (read-only); treat ACP (AGNTCY) as a frozen spec,
  not an actively evolving one.
- **What is not independently verified:** whether `acp-spec`'s current OpenAPI
  document has a settled MAJOR.MINOR version number as of 2026-12-31 was not confirmed
  from the fetched page (the GitHub landing page does not surface it without opening
  `openapi.json`) — flagged in §7 rather than guessed.

### 3.5 Agent Network Protocol (ANP)

- **Positioning layer:** network/identity face — explicitly aimed at the open internet
  rather than an enterprise boundary: "a communication protocol stack for agents on
  the open Internet... how agents across different platforms, organizations, and
  technology environments establish identities, discover one another, and communicate
  and collaborate securely" ([&#91;Project Proposal&#93; Agent Network Protocol (ANP) · Issue #46 · aaif/project-proposals · GitHub](https://github.com/aaif/project-proposals/issues/46)).
- **Primary source:** official technical white paper,
  [agent-network-protocol/AgentNetworkProtocol, doc ANP-01, v1.2](https://github.com/agent-network-protocol/AgentNetworkProtocol/blob/main/01-agentnetworkprotocol-technical-white-paper.md) ([AgentNetworkProtocol/01-agentnetworkprotocol-technical-white-paper.md at main · agent-network-protocol/AgentNetworkProto](https://github.com/agent-network-protocol/AgentNetworkProtocol/blob/main/01-agentnetworkprotocol-technical-white-paper.md)). The white
  paper itself flags that it is "informative" and that normative requirements live in
  the numbered sibling specs (ANP-02 authentication, ANP-03 the `did:wba` method,
  ANP-06 still a draft) ([AgentNetworkProtocol/01-agentnetworkprotocol-technical-white-paper.md at main · agent-network-protocol/AgentNetworkProto](https://github.com/agent-network-protocol/AgentNetworkProtocol/blob/main/01-agentnetworkprotocol-technical-white-paper.md)).
- **Three-layer architecture (self-described):** (1) identity & encrypted
  communication layer, built on **W3C Decentralized Identifiers (DID)**, with a new
  `did:wba` ("Web-Based Agent") method layered on `did:web`, plus ECDHE end-to-end
  encryption; (2) a meta-protocol layer where two agents negotiate, in natural
  language, which concrete transport/format/security profile to use for a given
  interaction, optionally caching the negotiated result for reuse; (3) an application
  layer with the Agent Description Protocol (ADP, a JSON-LD "business card" per agent)
  and an Agent Discovery Protocol with both active (`.well-known/agent-descriptions`)
  and passive (search-engine-style registration) discovery ([AgentNetworkProtocol/01-agentnetworkprotocol-technical-white-paper.md at main · agent-network-protocol/AgentNetworkProto](https://github.com/agent-network-protocol/AgentNetworkProtocol/blob/main/01-agentnetworkprotocol-technical-white-paper.md)).
- **Compatibility stance:** the white paper explicitly says ANP is "compatible with
  widely used internet protocol standards such as OpenAPI, JSON-RPC, and audio-video
  protocols (like WebRTC)" rather than replacing them ([AgentNetworkProtocol/01-agentnetworkprotocol-technical-white-paper.md at main · agent-network-protocol/AgentNetworkProto](https://github.com/agent-network-protocol/AgentNetworkProtocol/blob/main/01-agentnetworkprotocol-technical-white-paper.md)).
- **Security model:** least-trust by default; multi-DID strategy (separate primary and
  per-scenario sub-DIDs) for privacy; an explicit separation between *identity*
  authentication and *operation* authorization, with "high-risk operations" gated on
  human authorization per policy layered above the DID layer, not inside it ([AgentNetworkProtocol/01-agentnetworkprotocol-technical-white-paper.md at main · agent-network-protocol/AgentNetworkProto](https://github.com/agent-network-protocol/AgentNetworkProtocol/blob/main/01-agentnetworkprotocol-technical-white-paper.md)).
- **Related repo naming note:** the organization also hosts a separately-named SDK,
  `AgentConnect` (previously at `chgaowei/AgentConnect`, now moved to
  `agent-network-protocol/AgentConnect`), which is the reference implementation of ANP
  — not to be confused with AGNTCY's unrelated "Agent Connect Protocol" (§3.4), despite
  the near-identical name ([chgaowei/AgentConnect: &#91;!! important&#93; The AgentConnect repository has been moved to a new address【仓库已迁移☞】: https://githu](https://github.com/chgaowei/AgentConnect); [agent-network-protocol/anp: Our vision is to provide communication capabilities for intelligent agents, allowing them to](https://github.com/agent-network-protocol/AgentConnect)).
- **What is not independently verified:** adoption/ecosystem scale claims beyond the
  authors' own white paper were not found from an independent source in this pass.

### 3.6 OpenAI Agents SDK — handoffs

- **Positioning layer:** in-process orchestration primitive, not a wire protocol — a
  **framework-internal** contract for transferring the active conversation turn from
  one agent object to another inside the same SDK runtime, not a cross-machine,
  cross-vendor protocol like A2A or ctlplane.
- **Primary sources:** official SDK docs
  [openai.github.io/openai-agents-python/handoffs](https://openai.github.io/openai-agents-python/handoffs/) ([OpenAI Agents SDK](https://openai.github.io/openai-agents-python/handoffs/)) and the
  orchestration guide [developers.openai.com/api/docs/guides/agents/orchestration](https://developers.openai.com/api/docs/guides/agents/orchestration) ([Orchestration and handoffs](https://developers.openai.com/api/docs/guides/agents/orchestration)).
- **Mechanism:** "Handoffs are the clearest fit when a specialist should own the next
  response rather than merely helping behind the scenes" ([Orchestration and handoffs](https://developers.openai.com/api/docs/guides/agents/orchestration)); the handoff is
  exposed to the underlying model *as a tool call* — "the SDK captures the invocation,
  executes optional pre-handoff logic, and switches the active agent context for
  subsequent turns" ([openai/openai-agents-python](https://deepwiki.com/openai/openai-agents-python/5.3-fastapi-integration), secondary source). `handoff()` lets a developer override the target agent
  and attach input filters; advanced use can carry structured metadata or filtered
  history, but the SDK docs note "those exact APIs stay in the SDK docs because the
  wiring differs by language" between the Python and JS/TS SDKs ([OpenAI Agents SDK](https://openai.github.io/openai-agents-python/handoffs/); [Orchestration and handoffs](https://developers.openai.com/api/docs/guides/agents/orchestration?site_variant=chatgpt)).
- **Relevance to ctlplane's gap claim:** this is explicitly single-process,
  single-vendor-SDK orchestration — it has no transport, no discovery document, no
  cancellation contract, and no cross-harness portability goal at all. It sits one
  layer *below* even MCP in the comparison (§5): it is how one codebase routes control
  between in-memory agent objects, not how two independent processes talk.

### 3.7 LangGraph (LangChain) — multi-agent handoffs via `Command`

- **Positioning layer:** in-process graph-orchestration primitive, same category as
  §3.6 — not a wire protocol.
- **Primary sources:** LangChain's official announcement of the `Command` primitive
  [langchain.com/blog/command-a-new-tool-for-multi-agent-architectures-in-langgraph](https://www.langchain.com/blog/command-a-new-tool-for-multi-agent-architectures-in-langgraph) (2026-04-09) ([A new tool for building multi-agent architectures in LangGraph](https://www.langchain.com/blog/command-a-new-tool-for-multi-agent-architectures-in-langgraph))
  and the current multi-agent handoffs doc
  [docs.langchain.com/oss/python/langchain/multi-agent/handoffs](https://docs.langchain.com/oss/python/langchain/multi-agent/handoffs) ([Docs by LangChain](https://docs.langchain.com/oss/python/langchain/multi-agent/handoffs)).
- **Mechanism:** "a special type that, when returned from a node, specifies not only
  the update to the state (as usual) but also which node to go to next... allows nodes
  to more directly control which nodes are executed after-the-fact" ([A new tool for building multi-agent architectures in LangGraph](https://www.langchain.com/blog/command-a-new-tool-for-multi-agent-architectures-in-langgraph)). The
  current docs frame handoffs generically as "tools [that] update a state variable
  (e.g., `current_step` or `active_agent`) that persists across turns" so the graph can
  route to a different agent configuration on the next step ([Docs by LangChain](https://docs.langchain.com/oss/python/langchain/multi-agent/handoffs)).
- **Relevance:** again a single-process graph-execution concern — valuable prior art
  for *how* to express control transfer, but orthogonal to ctlplane's loopback
  daemon/client boundary and to A2A's cross-process boundary alike.

### 3.8 CrewAI — collaboration / delegation

- **Positioning layer:** in-process multi-agent framework, same category as §3.6–3.7,
  **plus** a notable bridge outward: CrewAI documents treating the A2A protocol (§3.2)
  as "a first-class delegation primitive" for talking to agents *outside* the CrewAI
  process.
- **Primary sources:** [docs.crewai.com/en/concepts/collaboration](https://docs.crewai.com/en/concepts/collaboration) ([Collaboration](https://docs.crewai.com/en/concepts/collaboration)),
  [docs.crewai.com/concepts/processes](https://docs.crewai.com/concepts/processes) ([Processes](https://docs.crewai.com/concepts/processes)), and
  [docs.crewai.com/en/learn/a2a-agent-delegation](https://docs.crewai.com/en/learn/a2a-agent-delegation) ([Agent-to-Agent (A2A) Protocol](https://docs.crewai.com/en/learn/a2a-agent-delegation)).
- **Mechanism:** "Collaboration in CrewAI enables agents to work together as a team by
  delegating tasks and asking questions to leverage each other's expertise. When
  `allow_delegation=True`, agents automatically gain access to powerful collaboration
  tools" ([Collaboration](https://docs.crewai.com/en/concepts/collaboration)); a `Process` (e.g. sequential, hierarchical) governs execution order
  across a `Crew`'s agents ([Processes](https://docs.crewai.com/concepts/processes)). For cross-process delegation, CrewAI's A2A
  integration lets a crew "delegate tasks, request information, and collaborate with
  remote agents, as well as act as A2A-compliant server agents" ([Agent-to-Agent (A2A) Protocol](https://docs.crewai.com/en/learn/a2a-agent-delegation)) — i.e. CrewAI
  does not invent its own cross-process protocol; it adopts A2A for that boundary,
  which is independent evidence for the layer split this report proposes in §5.

### 3.9 FIPA ACL — historical agent communication language

- **Positioning layer:** historical peer/semantic-content face — predates the current
  wave by roughly two decades; included because the user explicitly asked for it as
  historical context for "agent contracts."
- **Primary sources:** FIPA's own published specifications —
  [FIPA ACL Message Structure Specification, SC00061G](https://www.fipa.org/specs/fipa00061/SC00061G.html) (dated 2005-02-05 on the FIPA
  site) ([FIPA ACL Message Structure Specification](https://www.fipa.org/specs/fipa00061/SC00061G.html)) and the original 1997 FIPA 97 Agent Communication Language
  specification, part 2 ([OC00018.PDF](http://www.fipa.org/specs/fipa00018/OC00018.pdf)).
- **Mechanism:** message-based, built on **speech-act theory** — every ACL message
  carries a *performative* (e.g. `inform`, `request`, `propose`, `agree`, `refuse`) as
  its one mandatory parameter, with `sender`, `receiver` and `content` expected in
  practice though not strictly mandated by the spec text itself: "the only parameter
  that is mandatory in all ACL messages is the performative, although it is expected
  that most ACL messages will also contain sender, receiver and content parameters" ([FIPA ACL Message Structure Specification](https://www.fipa.org/specs/fipa00061/SC00061G.html)).
- **Governance/standing:** FIPA became, by one secondary source, "the eleventh
  standards committee of the IEEE Computer Society" on 2005-06-08 — noted here as a
  secondary-source claim (an Italian-language glossary site), not independently
  re-verified against an IEEE primary source in this pass, so it is reported with
  attribution rather than asserted as this report's own fact ([Cos&#x27;è FIPA-ACL (Agent Communication Language)?](https://www.coalesce.coach/glossary/fipa-acl)).
  FIPA's specification documents are explicit that the specs may be superseded and
  that no IP license is granted by the spec's existence — i.e. FIPA ACL was always a
  *content/semantics* standard, not a transport or task-lifecycle standard, which is
  why ctlplane's task-lifecycle and events concerns have no FIPA-ACL precedent to
  compare against directly.

### 3.10 Transport/description substrates: JSON-RPC 2.0, OpenAPI, AsyncAPI

These three are not agent protocols; they are the substrates several agent protocols
above are *built on top of*, and the choice among them is itself a design axis worth
naming for ctlplane.

- **JSON-RPC 2.0** — primary source [jsonrpc.org/specification](https://www.jsonrpc.org/specification) ([JSON-RPC 2.0 Specification](http://jsonrpc.org/spec.html)).
  "Transport agnostic... can be used within the same process, over sockets, over
  http, or in many various message passing environments... uses JSON... as data
  format" ([JSON-RPC 2.0 Specification](http://jsonrpc.org/spec.html)). Per a secondary technical summary (Grokipedia, citing the spec),
  "JSON-RPC 2.0... originated on March 26, 2010 (based on a May 24, 2009 draft) and was
  last updated on January 4, 2013" ([JSON-RPC — Grokipedia](https://grokipedia.com/page/JSON-RPC)) — flagged as a secondary-source date claim,
  consistent with the jsonrpc.org page itself showing a 2013-01-04 date ([JSON-RPC 2.0 Specification](http://jsonrpc.org/spec.html)).
  Both MCP (§3.1) and A2A's JSON-RPC binding (§3.2) build directly on it; ctlplane
  instead uses plain HTTP verbs + JSON bodies (REST-shaped), trading JSON-RPC's
  built-in batch/notification semantics for a simpler mental model closer to a
  conventional REST daemon API — a deliberate, documented tradeoff, not an oversight.
- **OpenAPI** — AGNTCY's Agent Connect Protocol (§3.4) is specified directly as an
  OpenAPI document rather than hand-written prose + JSON Schema the way ctlplane and
  MCP are ([agntcy/acp-spec: Agent Connect Protocol Specification · GitHub](https://github.com/agntcy/acp-spec)). This buys automatic client/server code generation and a large
  existing tooling ecosystem, at the cost of OpenAPI's request/response-only shape
  being a weaker fit for long-lived streaming/event semantics (which is why AGNTCY's
  own broader stack adds separate messaging layers like SLIM alongside it, per the
  renaming PR in §3.4 ([rename AGP to SLIM and add sub-project repo links by polaaditya · Pull Request #84 · agntcy/governance · GitHub](https://github.com/agntcy/governance/pull/84/changes))).
- **AsyncAPI** — primary source [asyncapi.com/docs](https://www.asyncapi.com/docs) ([AsyncAPI Initiative for event-driven APIs](https://www.asyncapi.com/docs)); "AsyncAPI is an
  open source initiative that seeks to improve the current state of Event-Driven
  Architectures (EDA)... from documentation to code generation, from discovery to
  event management" ([AsyncAPI Initiative for event-driven APIs](https://www.asyncapi.com/docs)), now "an Apache License 2.0 library under the Linux
  Foundation" ([AsyncAPI Initiative for event-driven APIs](https://www.asyncapi.com/about)). No agent protocol surveyed above is specified in AsyncAPI as
  of this research pass, but it is the closest existing *description-format* fit for
  ctlplane's own JSONL event stream (§7 of SPEC.md) if the project ever wants a
  machine-readable description of its event types beyond the current prose table —
  listed in `docs/ROADMAP.md` as a candidate, not adopted in 0.2.

## 4. Comparison matrix

| Protocol | Positioning layer | Transport | Discovery | Identity/auth | Task lifecycle | Events/streaming | Cancellation | Error model | Versioning | Governance / scale (as sourced) |
|---|---|---|---|---|---|---|---|---|---|---|
| **MCP** | tool/resource face (agent↔tool) | JSON-RPC 2.0 over pluggable transport | capability negotiation at session init | dedicated HTTP authorization framework; stdio uses env creds | call-oriented (no native long-running task object) | server/client features incl. sampling, notifications | n/a (call-oriented) | JSON-RPC error objects | dated versions (e.g. `2025-11-25`, `2026-07-28`) | modelcontextprotocol org; multi-vendor Tier-1 SDKs per 2026-07-28 post ([modelcontextprotocol/blog/content/posts/2026-07-28-spec-ga/index.md at main · modelcontextprotocol/modelcontextprotocol ](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/blog/content/posts/2026-07-28-spec-ga/index.md)) |
| **A2A** | peer face (agent↔agent) | JSON-RPC 2.0 / gRPC / HTTP+JSON (3 bindings, 1 canonical proto model) | Agent Card at `.well-known/agent-card.json`, optionally JWS-signed | securitySchemes in Agent Card (API key/HTTP/OAuth2/OIDC/mTLS); in-task `AUTH_REQUIRED` state | stateful `Task` w/ terminal + interrupted states; full CRUD incl. ListTasks pagination | polling, SSE streaming, webhook push — all 3 | idempotent `CancelTask`, success **not guaranteed** | fixed A2A error types, mapped per-binding w/ a table | MAJOR.MINOR via `A2A-Version` header, `VersionNotSupportedError` | Linux Foundation; "latest released version 1.0.0" as of 2026-12-31 ([A2A/docs/specification.md at main · a2aproject/A2A · GitHub](https://github.com/a2aproject/A2A/blob/main/docs/specification.md)) |
| **ACP (IBM/BeeAI)** | was peer face | REST | was agent registry/discovery | was framework-level | was task/run based | — | — | — | — | **merged into A2A, Aug 2025**; team wound down ([Agent Communication Protocol (ACP)](https://research.ibm.com/projects/agent-communication-protocol); [ACP Joins Forces with A2A – LFAI &amp; Data](https://lfaidata.foundation/communityblog/2025/08/29/acp-joins-forces-with-a2a-under-the-linux-foundations-lf-ai-data/)) |
| **ACP (AGNTCY "Agent Connect Protocol")** | invocation/config face (agent↔remote agent config+invoke) | REST, spec = OpenAPI document | not specified in the fetched landing page (查不到 version/ecosystem numbers) | not independently verified in this pass | remote-agent invoke/config | not independently verified in this pass | not independently verified in this pass | OpenAPI-native (HTTP status codes) | not confirmed from fetched page | AGNTCY Collective (Apache 2.0) ([agntcy/acp-spec: Agent Connect Protocol Specification · GitHub](https://github.com/agntcy/acp-spec); [AGNTCY · GitHub](https://github.com/agntcy)) |
| **ANP** | network/identity face (open-internet agent↔agent) | HTTP + natural-language meta-protocol negotiation (JSON-RPC/OpenAPI/WebRTC as negotiated payloads) | `.well-known/agent-descriptions` (active) + registration-based (passive) | W3C DID, `did:wba` method, ECDHE E2E encryption | not a REST task-poll model — per-interaction negotiated protocol | negotiated per interaction; no single fixed event envelope | not specified as a fixed cross-cutting rule | not a single fixed error table (negotiated per protocol) | spec-numbered docs (ANP-01..08), v1.2 white paper, ANP-06 still draft | agent-network-protocol org; no independent scale figure found ([AgentNetworkProtocol/01-agentnetworkprotocol-technical-white-paper.md at main · agent-network-protocol/AgentNetworkProto](https://github.com/agent-network-protocol/AgentNetworkProtocol/blob/main/01-agentnetworkprotocol-technical-white-paper.md)) |
| **OpenAI Agents SDK handoffs** | in-process orchestration | n/a (in-memory) | n/a | n/a (inherits host app's auth) | one active agent at a time, swapped via tool-call | n/a | n/a | n/a | SDK release versioning (not a protocol version) | OpenAI; Python + JS/TS SDKs ([OpenAI Agents SDK](https://openai.github.io/openai-agents-python/handoffs/); [Orchestration and handoffs](https://developers.openai.com/api/docs/guides/agents/orchestration?site_variant=chatgpt)) |
| **LangGraph handoffs (`Command`)** | in-process orchestration | n/a | n/a | n/a | graph-node state transitions | n/a | n/a | n/a | LangChain library versioning | LangChain ([A new tool for building multi-agent architectures in LangGraph](https://www.langchain.com/blog/command-a-new-tool-for-multi-agent-architectures-in-langgraph); [Docs by LangChain](https://docs.langchain.com/oss/python/langchain/multi-agent/handoffs)) |
| **CrewAI collaboration** | in-process orchestration (+ A2A as its cross-process bridge) | n/a internally; A2A externally | n/a internally; A2A Agent Card externally | n/a internally; A2A schemes externally | `Task`/`Crew`/`Process` object model | n/a internally | n/a internally | n/a internally | CrewAI library versioning | CrewAI Inc. ([Collaboration](https://docs.crewai.com/en/concepts/collaboration); [Agent-to-Agent (A2A) Protocol](https://docs.crewai.com/en/learn/a2a-agent-delegation)) |
| **FIPA ACL** | historical peer/semantic-content face | unspecified by ACL itself (paired historically with transports like IIOP/HTTP) | FIPA Agent Management specs (not covered in depth here) | not a core ACL concern | not a task-lifecycle standard | not a streaming standard | not covered | not covered | FIPA spec numbering (SC/XC/OC prefixes), 1997-2005 era | FIPA, later folded into IEEE per secondary source ([Cos&#x27;è FIPA-ACL (Agent Communication Language)?](https://www.coalesce.coach/glossary/fipa-acl)) |
| **ctlplane 0.1/0.2** | **control-plane face (agent↔harness daemon)** | plain HTTP + JSON (REST-shaped, no JSON-RPC envelope) | discovery document (local file) + heartbeat | bearer token from discovery doc; scopes optional in 0.2 | explicit 4-terminal-state machine, queue position, budgets | JSONL polling (`since=N`) baseline; SSE optional in 0.2 | MUST idempotent, MUST kill-tree, ≤2s target | `{"error":...}` + stable `code` taxonomy in 0.2 | MAJOR.MINOR, additive-only MINORs | single-repo project, MIT, v0.1 stabilized against one impl (freehand-rs) [repo README] |

## 5. Where ctlplane sits: a three-layer picture, and why it is not competing with MCP or A2A

```
                               HUMAN / OTHER AGENTS
                                       |
                                       v
                      +-----------------------------------+
   PEER FACE          |     A2A  (agent  <-->  agent)      |   negotiate, delegate,
   (cross-agent,      |  discover via Agent Card, exchange |   exchange tasks/artifacts
   cross-vendor)      |  Task/Message objects, stream SSE  |   between independent
                       |  or poll, webhook push             |   agent systems
                       +-----------------+-------------------+
                                         |
                                         |  an A2A server agent is itself
                                         |  often *implemented* as a thin
                                         |  wrapper around a local harness
                                         v
                       +-----------------------------------+
   CONTROL-PLANE FACE  |   ctlplane  (agent  <-->  harness)  |   submit/poll/cancel a
   (same machine,      |  discovery doc + token, task state  |   task on *your own*
   loopback only)      |  machine, JSONL events, kill-tree   |   daemon; crash-safe,
                       |  cancel, exit codes, interrupted      |   boring, testable
                       +-----------------+-------------------+
                                         |
                                         |  the harness, in turn, calls out
                                         |  to tools/models through
                                         v
                       +-----------------------------------+
   TOOL/RESOURCE FACE  |    MCP  (agent  <-->  tool/data)    |   call a tool, read a
   (within one agent's |  JSON-RPC 2.0, capability           |   resource, use a prompt
   own reasoning loop) |  negotiation, sampling               |   template — no task
                       +-----------------------------------+   object, no queueing
```

Mermaid version of the same picture (for renderers that support it):

```mermaid
graph TD
    A["A2A — peer face<br/>agent ↔ agent<br/>(Agent Card discovery, Task lifecycle,<br/>SSE/poll/webhook, cross-vendor)"]
    C["ctlplane — control-plane face<br/>agent ↔ harness daemon<br/>(loopback only, discovery doc + token,<br/>submit/poll/cancel, kill-tree, exit codes)"]
    M["MCP — tool/resource face<br/>agent ↔ tool/data<br/>(JSON-RPC 2.0, capability negotiation,<br/>tools/resources/prompts, no task object)"]
    A -->|"an A2A server agent is often a thin<br/>wrapper around a local harness"| C
    C -->|"the harness, in turn, calls tools<br/>and models through MCP"| M
```

**The argument for a gap, stated plainly:** A2A standardizes how two *already-running,
already-addressable* agents negotiate and exchange tasks across a network boundary.
MCP standardizes how *one* agent's reasoning loop calls a tool. Neither standardizes
how the *process that is actually running the agent loop* — the daemon that owns the
task queue, the sandboxed working directory, the kill-tree on cancel, the
crash-recovery semantics, the single-JSON-on-stdout CLI contract — exposes *itself* to
other local processes (another agent, a GUI, a test harness, a supervisor script) on
the same machine. That is a different problem from either: A2A's Agent Card and task
model assume the agent is already reachable as a network peer; MCP assumes the agent
already has a reasoning loop that wants to call tools. ctlplane's problem is "how do I
reliably start, watch, and stop *this one local process*, regardless of what agent
framework or model it is wrapping" — the same problem every harness author listed in
§3.6-3.8 (OpenAI Agents SDK, LangGraph, CrewAI) solves *inside their own process* with
bespoke, non-portable code, and the same problem an A2A server implementation still has
to solve *underneath* its A2A-facing surface, because A2A does not specify how a server
agent manages its own local execution, sandboxing, or crash recovery — only how it talks
to the network once it is up. CrewAI's own choice to adopt A2A for its outward-facing
delegation (§3.8), rather than invent a new peer protocol, is itself evidence that the
peer layer is considered solved; nothing in this survey found an equivalent
"convergence toward one existing standard" for the control-plane layer ctlplane targets.

**This is complementary, not competitive, with both MCP and A2A — concretely:**
- A harness that already speaks ctlplane to its own CLI could add a thin A2A server
  adapter in front of it (translate `SendMessage` → `POST /api/task`, `GetTask` →
  `GET /api/task/{id}`, `CancelTask` → `DELETE /api/task/{id}`) without changing its
  control-plane internals — the two state machines are different in detail (A2A has
  `AUTH_REQUIRED`/`INPUT_REQUIRED` interrupts; ctlplane's are purely a local-execution
  state machine) but compatible in spirit.
- The same harness's own *internal* tool-calling, if it uses an LLM, is free to speak
  MCP to its tool servers — ctlplane says nothing about that layer and does not need
  to.

## 6. Risk: could a larger protocol simply absorb this gap?

This is a real risk, and the ACP(IBM)→A2A merger (§3.3) is a concrete, dated precedent
for exactly this happening to a protocol that misjudged its layer. Two ways it could
happen to ctlplane, and the corresponding mitigation this proposal takes:

1. **A2A grows a "local harness management" extension or companion spec.** A2A's own
   extension mechanism (§4.6 of the A2A spec, URI-identified, versioned,
   capability-declared in the Agent Card ([A2A/docs/specification.md at main · a2aproject/A2A · GitHub](https://github.com/a2aproject/A2A/blob/main/docs/specification.md))) is explicitly designed to let the
   community add exactly this kind of thing without a core spec change. If an A2A
   extension for local-process lifecycle emerged and gained traction, it would be the
   same kind of event as the ACP(IBM) merger — and the right response, consistent with
   ctlplane's own additive-only versioning discipline, would be to *converge toward it*
   (e.g. make ctlplane's state machine a documented, lossless mapping to that
   extension's shape) rather than maintain a competing spec for its own sake. Mitigation
   in this proposal: ctlplane's task state machine, error model and capability list are
   kept deliberately small and mostly orthogonal to A2A's richer `Task` object (no
   `AUTH_REQUIRED`-equivalent, no Artifact-as-a-streamed-Part model) specifically so a
   future mapping stays simple either direction.
2. **MCP grows a task/job primitive that subsumes the "pollable long-running call"
   need.** MCP's own spec explicitly separates "base protocol" (MUST) from optional
   components (MAY) and has shown willingness to add new mechanisms across dated
   revisions (§3.1) ([Model Context Protocol](https://modelcontextprotocol.io/specification/2025-11-25/basic); [modelcontextprotocol/blog/content/posts/2026-07-28-spec-ga/index.md at main · modelcontextprotocol/modelcontextprotocol ](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/blog/content/posts/2026-07-28-spec-ga/index.md)). If a future MCP revision added a first-class,
   pollable, cancellable task object at the tool-call layer, it would narrow but not
   eliminate ctlplane's niche, because ctlplane's scope also covers *process-level*
   concerns MCP does not touch today: crash-safe restart reconciliation, the
   discovery-document/heartbeat liveness model, and the CLI exit-code/stdout contract.
   Mitigation: ctlplane documents its non-goals (§0 of SPEC.md) explicitly enough that,
   if this happens, it is easy to see which ctlplane sections become redundant and
   should be deprecated per the §2 deprecation policy, rather than quietly duplicating
   a now-standard mechanism.

**Bottom line, stated conservatively:** the strongest evidence this report found for "the
control-plane layer is still open" is negative evidence — no survived, maintained
protocol among MCP, A2A, ACP(IBM, now merged), AGNTCY's ACP, or ANP defines a
loopback daemon/task/crash-recovery/exit-code contract the way ctlplane does; three
different in-process frameworks (OpenAI Agents SDK, LangGraph, CrewAI) each solved an
adjacent problem with incompatible, non-portable internal code; and the one framework
that *did* reach for a cross-process standard (CrewAI → A2A) reached for the peer
layer, not the control-plane layer. Absence of a competitor is evidence of opportunity,
not proof of durability — hence §6's explicit convergence plan rather than a claim of
permanent uniqueness.

## 7. Honest "not verified" list (this document only)

- The precise current MAJOR.MINOR version number of AGNTCY's `acp-spec` OpenAPI
  document as of 2026-12-31 (the fetched GitHub landing page did not surface it
  without opening `openapi.json`, which this pass did not do).
- Any ecosystem-size figure (number of adopters, implementations, GitHub stars, or
  member organizations) for AGNTCY's Agent Connect Protocol specifically (as opposed
  to the AGNTCY Collective generally) — not found from a primary source.
- Whether FIPA's 2005 accession as "the eleventh standards committee of the IEEE
  Computer Society" is independently confirmable from an IEEE primary source — this
  report found it only in a secondary (glossary) source and flags it as such rather
  than re-asserting it as fact ([Cos&#x27;è FIPA-ACL (Agent Communication Language)?](https://www.coalesce.coach/glossary/fipa-acl)).
- The exact feature-by-feature scope of what IBM/BeeAI ACP technology was actually
  carried into A2A after the August 2025 merger (the announcement states intent and
  migration-path support, not a feature checklist) ([ACP Joins Forces with A2A – LFAI &amp; Data](https://lfaidata.foundation/communityblog/2025/08/29/acp-joins-forces-with-a2a-under-the-linux-foundations-lf-ai-data/)).
- Any live interoperability test between ctlplane's reference implementation
  (freehand-rs) and a second, independent harness — `docs/ROADMAP.md` proposes this as
  future work; it has not happened as of this document.

---
*All citation markers (e.g. `[@d47c6c]`) in this document correspond to live web
sources fetched on 2026-12-31 during this research pass; see the chat citations for
direct links.*
