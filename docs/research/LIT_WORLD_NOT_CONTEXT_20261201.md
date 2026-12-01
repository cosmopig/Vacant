# The world, not the context: a literature and systems survey (2026-12-01)

**Question.** Most LLM agents today run a ReAct loop in one growing, linear context window. One "person-like" agent owns that context and works on one task. This survey asks what alternatives exist where the unit is **not** one vertical context. In these alternatives:

- state lives in a shared external world (an append-only event log, blackboard, tuple space, shared workspace or database);
- many short-lived reason-act steps each read a *view* of that world and write back;
- several tasks progress at once;
- explicit rules or norms decide who may do what, and who is answerable for each write.

**Scope.** This is a literature and systems survey only. No model was run and no code was changed. All sources were looked up on 2026-12-01.

**Verification legend (column "Chk").**

| Mark | Meaning |
|---|---|
| `abs` | The arXiv abstract page or metadata was opened. Numbers quoted come from the abstract unless stated otherwise. |
| `pdf` | The PDF text was opened and the specific claim was checked in it. |
| `page` | The web page or documentation was opened, and quoted numbers appear on it. |
| `meta` | Only bibliographic metadata was opened (Crossref DOI record). The architectural description in the row comes from standard secondary knowledge of the work and is **UNVERIFIED** against the full text. |
| `UNVERIFIED` | The item was seen only in a search-result snippet, or was not opened. Do not cite it without checking first. |

"vs ReAct" means a measured comparison against a single-agent, single-context ReAct-style (or equivalent single-agent) baseline. Most entries have **none**, and the table says so. A comparison against some other baseline is labelled with that baseline.

---

## 1. Table (50 items)

### A. Classical (pre-LLM) systems

| # | Item (title; authors; year; venue / URL) | Unit of state | How one step's context is built | Many tasks at once? | Explicit rules / permissions / responsibility? | Measured vs single-context ReAct | Chk |
|---|---|---|---|---|---|---|---|
| 1 | *The Hearsay-II Speech-Understanding System: Integrating Knowledge to Resolve Uncertainty*; L. D. Erman, F. Hayes-Roth, V. R. Lesser, D. R. Reddy; 1980; ACM Computing Surveys 12(2):213–253, doi:10.1145/356810.356816 | Hypotheses on a multi-level shared **blackboard** | A knowledge source (KS) is triggered by a blackboard change and reads the blackboard region its precondition matched | Many competing hypotheses and KS activations, chosen opportunistically by a scheduler | Explicit scheduling / focus-of-control rules. No permissions and no accountability notion | n/a (pre-LLM) | meta |
| 2 | *A blackboard architecture for control* (BB1); B. Hayes-Roth; 1985; Artificial Intelligence 26(3):251–321, doi:10.1016/0004-3702(85)90063-3 | Domain blackboard plus a separate **control blackboard** | Each cycle, control KSs read the control blackboard and rate pending KS activations, then one activation runs | Yes, many pending activations (agenda) | The control strategy is itself explicit data on the blackboard. No permissions or responsibility | n/a | meta |
| 3 | *Generative communication in Linda*; D. Gelernter; 1985; ACM TOPLAS 7(1):80–112, doi:10.1145/2363.2433 | **Tuples** in an associative tuple space (`out` / `in` / `rd` / `eval`) | A process reads only the tuples that match its template | Yes. Processes are decoupled in space and time | The base model has none. Any process may take any tuple | n/a | meta |
| 4 | *A Universal Modular ACTOR Formalism for Artificial Intelligence*; C. Hewitt, P. Bishop, R. Steiger; 1973; IJCAI, https://www.ijcai.org/Proceedings/73/Papers/027B.pdf. Also *Actors*; G. Agha; 1986; MIT Press (**UNVERIFIED**, not opened) | **Private** per-actor state plus a mailbox. There is no shared world | One message plus the actor's own state | Yes. Massive concurrency | Capability-style: an actor can only message actors whose address it holds. No norms | n/a | page (1973 PDF); Agha UNVERIFIED |
| 5 | *SOAR: An architecture for general intelligence*; J. E. Laird, A. Newell, P. S. Rosenbloom; 1987; Artificial Intelligence 33(1):1–64, doi:10.1016/0004-3702(87)90050-6 | Symbolic **working memory** (one agent) | All productions match against working memory each decision cycle. Preferences decide the operator | One goal stack (subgoals from impasses). No concurrent tasks | Productions and the decision procedure are explicit rules. No multi-party responsibility | n/a | meta |
| 6 | *An Integrated Theory of the Mind* (ACT-R); J. R. Anderson, D. Bothell, M. D. Byrne, S. Douglass, C. Lebiere, Y. Qin; 2004; Psychological Review 111(4):1036–1060, doi:10.1037/0033-295X.111.4.1036 | Module **buffers** plus declarative memory chunks | One production fires per cycle, matched on buffer contents. Retrieval is activation-based | No (serial production bottleneck) | Explicit production rules. No permissions | n/a | meta |
| 7 | **Stigmergy**: P.-P. Grassé, 1959, Insectes Sociaux 6(1):41–80, doi:10.1007/BF02223791. G. Theraulaz & E. Bonabeau, *A Brief History of Stigmergy*, 1999, Artificial Life 5(2):97–116, doi:10.1162/106454699568700. M. Dorigo, V. Maniezzo, A. Colorni, *Ant system*, 1996, IEEE TSMC-B 26(1):29–41, doi:10.1109/3477.484436 | **Traces in the environment** (for example a pheromone matrix) | A local read of the environment near the agent | Yes. The colony acts in parallel | None. Coordination emerges from the traces | n/a | meta |
| 8 | *On social laws for artificial agent societies: off-line design*; Y. Shoham, M. Tennenholtz; 1995; Artificial Intelligence 73(1–2):231–252, doi:10.1016/0004-3702(94)00007-N | Agent states plus a designed set of **social laws** | Each agent's action set is restricted by the laws | Yes | **Explicit** norms that restrict actions, designed offline | n/a | meta |
| 9 | *On the Formal Specification of Electronic Institutions*; M. Esteva et al.; 2001; LNCS/LNAI (AMEC), pp. 126–147, doi:10.1007/3-540-44682-6_8 | Institution state: scenes, roles, and the dialogue so far | An agent may utter only the illocutions its role allows in the current scene | Yes. Many scenes run at once | **Explicit**: roles, protocols, and normative rules that create obligations. The institution mediates every utterance | n/a | meta |
| 10 | *An ontology for commitments in multiagent systems*; M. P. Singh; 1999; Artificial Intelligence and Law 7(1):97–113, doi:10.1023/A:1008319631231 | **Social commitments** C(debtor, creditor, context, condition) | Commitments are created and discharged by communicative acts | Yes | **Explicit** debtor/creditor responsibility for each commitment | n/a | meta |
| 11 | *Introduction to normative multiagent systems*; G. Boella, L. van der Torre, H. Verhagen; 2006; Computational & Mathematical Organization Theory 12(2–3):71–79, doi:10.1007/s10588-006-9537-7 | Norms (obligations, permissions, prohibitions), violations, sanctions | n/a (field definition) | Yes | **Explicit** norms, violation detection and sanctions | n/a | meta |
| 12 | **Event Sourcing / CQRS**: M. Fowler, *Event Sourcing*, 2005, https://martinfowler.com/eaaDev/EventSourcing.html. M. Fowler, *CQRS*, https://martinfowler.com/bliki/CQRS.html. G. Young, *CQRS Documents*, 2010, https://cqrs.files.wordpress.com/2010/11/cqrs_documents.pdf | An **append-only event log** is the source of truth. Read models are projections of it | A command handler reads a projection (or replays the events) and appends new events | Yes | Commands are validated before events are appended. Responsibility is not part of the pattern | n/a | page |
| 13 | *Tango: Distributed Data Structures over a Shared Log*; M. Balakrishnan et al.; 2013; SOSP, doi:10.1145/2517349.2522732 | A **shared log**. Objects are in-memory views of it | Replay the log to the tail, then act | Yes. Many clients, with transactions over the log | Concurrency control only. No norms | n/a | meta |
| 14 | *Conflict-Free Replicated Data Types*; M. Shapiro, N. Preguiça, C. Baquero, M. Zawirski; 2011; SSS (LNCS 6976), doi:10.1007/978-3-642-24550-3_29 | Replicated state whose merge is a join | Read a local replica | Yes | Convergence by construction. No semantic rules | n/a | meta |
| 15 | **Petri-net workflow**: W. M. P. van der Aalst, *The application of Petri nets to workflow management*, 1998, J. Circuits, Systems & Computers 8(1):21–66, doi:10.1142/S0218126698000043. W. M. P. van der Aalst & A. H. M. ter Hofstede, *YAWL: yet another workflow language*, 2005, Information Systems 30(4):245–275, doi:10.1016/j.is.2004.02.002 | **Marking**: tokens in places | A transition sees its input places. It fires when it is enabled | Yes. Many cases and parallel branches | **Explicit** control flow, analysable for soundness and deadlock. Role/resource assignment exists in WfMS | n/a | meta |
| 16 | *Sagas*; H. Garcia-Molina, K. Salem; 1987; SIGMOD, pp. 249–259, doi:10.1145/38713.38742 | A sequence of local transactions plus compensations | Each step is a transaction | Yes | Explicit compensation rules. No responsibility notion | n/a | meta |
| 17 | **Durable execution**: S. Burckhardt et al., *Durable functions: semantics for stateful serverless*, 2021, OOPSLA (PACMPL 5), doi:10.1145/3485510. Temporal docs, https://docs.temporal.io/workflows | Persisted **workflow event history** | Deterministic workflow code is **replayed** from the history to rebuild state before each new step | Yes. Many workflows | Determinism constraints are explicit. Authorisation is outside the model | n/a. The Temporal docs say that after a crash it "will automatically recreate its pre-failure state" | meta (Burckhardt); page (Temporal) |

### B. The baseline and LLM "agent society / world" simulators

| # | Item | Unit of state | How one step's context is built | Many tasks at once? | Explicit rules / permissions / responsibility? | Measured vs single-context ReAct | Chk |
|---|---|---|---|---|---|---|---|
| 18 | *ReAct: Synergizing Reasoning and Acting in Language Models*; S. Yao et al.; 2022 (ICLR 2023); arXiv:2210.03629 | **One growing context** of thought/action/observation turns | The whole transcript so far | No | None | This is the baseline itself | abs |
| 19 | *Generative Agents: Interactive Simulacra of Human Behavior*; J. S. Park et al.; 2023; arXiv:2304.03442 | A per-agent **memory stream** (natural-language records) inside a shared sandbox world | Retrieval over the memory stream plus reflections and plans | Yes. 25 agents in one town | None explicit | No ReAct comparison. The paper ablates memory/reflection/planning | abs |
| 20 | *Generative agent-based modeling with actions grounded in physical, social, or digital space using Concordia*; A. S. Vezhnevets et al.; 2023; arXiv:2312.03664 | World state is owned by a **Game Master** (GM) agent. Players have components and memory | A player sees what the GM narrates. The GM checks the plausibility and effects of each action | Yes. Many players | The GM decides whether an action is valid. There are no formal norms | None | abs |
| 21 | *Project Sid: Many-agent simulations toward AI civilization*; Altera.AL et al.; 2024; arXiv:2411.00114 | A Minecraft world plus per-agent modules | Concurrent modules per agent | Yes. 10–1000+ agents | Agents adhere to and change collective rules. The rules are emergent, not mechanically enforced | None (scale claim only) | abs |
| 22 | *AgentSociety* (J. Piao et al., 2025, arXiv:2502.08691) and *OASIS: Open Agent Social Interaction Simulations with One Million Agents* (Z. Yang et al., 2024, arXiv:2411.11581) | A simulated city or social platform. The platform database is the world | Each agent reads its feed or environment view | Yes. More than 10k agents and 5M interactions (AgentSociety); up to 1M agents (OASIS) | Platform rules (for example a recommender system). No per-write responsibility | None (scale claims) | abs |

### C. LLM blackboard and shared-workspace multi-agent systems

| # | Item | Unit of state | How one step's context is built | Many tasks at once? | Explicit rules / permissions / responsibility? | Measured vs single-context ReAct | Chk |
|---|---|---|---|---|---|---|---|
| 23 | *MetaGPT: Meta Programming for A Multi-Agent Collaborative Framework*; S. Hong et al.; 2023; arXiv:2308.00352 | A **shared message pool** with publish/subscribe (pdf: "Agents use a shared message pool to publish structured messages. They can also subscribe to relevant messages based on their profiles") | Each role's ReAct-style loop reads the subscribed messages | One project, many roles | SOPs and role-specific structured outputs are explicit. No permission enforcement or responsibility ledger | Not extracted (**UNVERIFIED**: the paper's tables were not checked for a single-agent baseline) | pdf |
| 24 | *Exploring Advanced LLM Multi-Agent Systems Based on Blackboard Architecture*; B. Han, S. Zhang; 2025; arXiv:2507.01701 | A **blackboard** shared by all agents | A control unit picks the next agents based on blackboard content. Agents read the blackboard | One task per run | Agent selection is explicit. No permissions | The abstract reports better average performance than static/dynamic MAS baselines with fewer tokens. No ReAct number in the abstract | abs |
| 25 | *LLM-Based Multi-Agent Blackboard System for Information Discovery in Data Science*; A. Salemi et al.; 2025; arXiv:2510.01285 | A **blackboard** where a central agent posts requests | Subordinate agents volunteer to answer the posted requests | One task | Requests are public. Agents opt in. No responsibility tracking | **+13% to +57% relative** end-to-end success and up to +9% relative data-discovery F1 over the best baseline. The abstract describes the baselines only as "strong baselines", and does not name a ReAct comparator | abs |
| 26 | *Terrarium: Revisiting the Blackboard for Multi-Agent Safety, Privacy, and Security Studies*; M. Nakamura et al.; 2025; arXiv:2510.14312 | A **blackboard** testbed | Agents read and write the blackboard | Three collaborative scenarios | An attack surface for misalignment, malicious agents, compromised communication and poisoning. No norms | None (testbed) | abs |
| 27 | *Magentic-One: A Generalist Multi-Agent System for Solving Complex Tasks*; A. Fourney et al.; 2024; arXiv:2411.04468 | The orchestrator's **Task Ledger and Progress Ledger** (pdf: "The Orchestrator uses two structured ledgers") | Each worker gets an instruction from the orchestrator. The orchestrator reads its ledgers | One task | The orchestrator assigns the next speaker. No permissions or responsibility | "statistically competitive" with state of the art on GAIA, AssistantBench and WebArena. No ReAct number in the abstract | pdf |
| 28 | *Unprompted coordination through shared memory in LLM agents: a locked two-implementation replication*; P. Abrahamsson et al.; 2026; arXiv:2611.12412 | A **shared store** visible to all agents | Each agent's own context plus whatever it chooses to read from the store | Yes (multi-agent) | None. The paper recommends that shared state be "separated, namespaced and logged" | Joint success happened only through the shared store. One sentence ("check your workspace again before submitting") switched coordination on and off | abs |
| 29 | *Emergent Coordination in Multi-Agent Systems via Pressure Fields*; R. Rodriguez; 2026; arXiv:2601.08129 | A **shared artifact** with local quality "pressure" (stigmergic) | Each agent sees the local region and its pressure | Yes. Parallel agents | No explicit rules. Coordination comes from the field | **48.5%** aggregate solve rate vs 12.6% (conversation-based), 1.5% (hierarchical) and 0.4% (sequential and random baselines), over 1,350 meeting-scheduling trials. None of the comparators is single-context ReAct | abs |

### D. Shared-log, event-sourced and CRDT coordination for LLM agents

| # | Item | Unit of state | How one step's context is built | Many tasks at once? | Explicit rules / permissions / responsibility? | Measured vs single-context ReAct | Chk |
|---|---|---|---|---|---|---|---|
| 30 | *DeALOG: Decentralized Multi-Agents Log-Mediated Reasoning Framework*; A. Chakraborty et al.; 2026; arXiv:2602.00996 | A **typed append-only natural-language log** | Specialist agents read the log. A non-semantic scheduler (not an LLM planner) decides who runs next | One question at a time | Typed entries and a fixed scheduler. No responsibility layer | At 30% evidence corruption: **−6.4% relative EM** vs −18% to −31% for blackboard/planner systems. An LLM controller degrades **2.5×** more (search-result text; **UNVERIFIED** in full text) | abs |
| 31 | *LogAct: Enabling Agentic Reliability via Shared Logs*; M. Balakrishnan et al.; 2026; arXiv:2604.07988 | A durable shared log (**AgentBus**). The agent is deconstructed into a state machine over it | Each component reads the log. Intentions are appended **before** execution, and voters must approve them | Yes (swarms) | **Explicit pre-execution gating** of intentions by voters. Per-write signatures are not stated in the abstract (**UNVERIFIED**) | Stops all unwanted actions on a representative benchmark with a **3% drop in benign utility**. No ReAct baseline in the abstract | abs |
| 32 | *AgileLog: A Forkable Shared Log for Agents on Data Streams*; S. G. Bhat et al.; 2026; SOSP 2026; arXiv:2604.14590 | A **forkable shared log** | Agents work on cheap forks with performance isolation | Yes | Isolation, not norms | None (systems paper) | abs |
| 33 | *ESAA: Event Sourcing for Autonomous Agents in LLM-Based Software Engineering*; E. B. dos Santos Filho; 2026; arXiv:2602.23193. Also *ESAA-Conversational*, same author, 2026, arXiv:2606.23752 | An **append-only `activity.jsonl`** plus materialised views (`roadmap.json`) | The agent emits *intentions*. A deterministic orchestrator validates them and appends events. Context is rebuilt from projections | Yes. 4 concurrent agents in case study 2 | **Explicit** boundary contracts and validation before the event is written. Hash-verified replay. Per-agent signatures are not described in the abstract (**UNVERIFIED**) | Case studies only: 9 tasks / 49 events, and 50 tasks / 86 events (both "ok"). ESAA-Conversational has 570 events. **No baseline** | abs |
| 34 | *CodeCRDT: Observation-Driven Coordination for Multi-Agent LLM Code Generation*; S. Pugachev; 2025; arXiv:2510.18893 | A **CRDT** shared code document | Agents observe updates and claim regions optimistically | Yes. Parallel agents | Convergence guarantee only | 600 trials: **up to 21.1% speedup and up to 39.4% slowdown** vs sequential generation. 100% convergence, but 5–10% semantic conflicts. +25% runtime performance, −7.7% LLM-judged quality | abs |
| 35 | *S-Bus: Automatic Read-Set Reconstruction for Multi-Agent LLM State Coordination*; S. Khan; 2026; arXiv:2605.17076 | A shared state store with optimistic concurrency control (OCC) and a server-side **DeliveryLog** | The server reconstructs each agent's read set from what was delivered to it | Yes | Commit safety is proved (TLA+/TLAPS, Dafny). No norms | Zero Type-I corruptions in 884,110 commits (parity with PostgreSQL SERIALIZABLE). ORI is "harmful in single-shard collaborative writing". Observable read-set coverage is 26.1% (search-result text, **UNVERIFIED**) | abs |
| 36 | *The Agent Board: Kanban for Machines; Durable Coordination for Agents That Outlive the Context*; T. Hunt, D. Nguyen, G. Gill; 2026; arXiv:2611.04100 | A **durable board** (cards plus a waiter registry) | An agent wakes on a board event and reads the card | Yes. Many waiting tasks | Board rules. No responsibility | Wait cost is flat vs **~165-fold** growth for naive polling, but "a plain external watcher was cheaper than the board". The Board Keeper missed 3.6% of real wakes | abs |

### E. Context-as-environment, memory OS, and stateless-step harnesses

| # | Item | Unit of state | How one step's context is built | Many tasks at once? | Explicit rules / permissions / responsibility? | Measured vs single-context ReAct | Chk |
|---|---|---|---|---|---|---|---|
| 37 | *MemGPT: Towards LLMs as Operating Systems*; C. Packer et al.; 2023; arXiv:2310.08560. Letta docs, https://docs.letta.com/v1-sdk/concepts/stateful-agents/. *Sleep-time Compute*; K. Lin et al.; 2025; arXiv:2504.13171 | **Tiered memory** in a database (core / recall / archival) | Core memory is always injected. The rest is paged in by tool calls. Letta: all state is persisted in the database | Letta: multiple agents can share memory blocks | Memory-edit tools are explicit. No responsibility | MemGPT: qualitative (handles documents beyond the context window). Sleep-time: **~5× less test-time compute** for the same accuracy, and 2.5× lower cost per query. These compare against test-time compute, not ReAct | abs; page |
| 38 | *Recursive Language Models*; A. L. Zhang, T. Kraska, O. Khattab; 2025; arXiv:2512.24601 | The **prompt is an external environment** (a REPL variable) | The model writes code to inspect slices of the prompt and calls itself recursively on them | Sub-calls in parallel within one task | None | GPT-5 median gain over the evaluated benchmarks: **+26% vs compaction, +130% vs CodeAct with sub-calls, +13% vs Claude Code**. RLM-Qwen3-8B is +28.3% over Qwen3-8B | abs |
| 39 | Anthropic, *Effective context engineering for AI agents* (2025-09-29, https://www.anthropic.com/research/effective-context-engineering-for-ai-agents) and *Effective harnesses for long-running agents* (2025-11-26, https://www.anthropic.com/research/effective-harnesses-for-long-running-agents) | Files: `claude-progress.txt`, a feature list, git history, `init.sh` | A **fresh context per session**, rebuilt by reading the progress files and git log | One project, sequential sessions | Conventions only (for example, one feature per session) | None given | page |
| 40 | Manus (Yichao "Peak" Ji), *Context Engineering for AI Agents: Lessons from Building Manus*; 2025-07-18; https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus | An append-only context plus the **file system "as the ultimate context"** | A KV-cache-friendly append-only prompt. Content is restored from files on demand | One task | None | None. Reports an input:output token ratio of about **100:1** and cached vs uncached prices of 0.30 vs 3 USD per MTok | page |
| 41 | G. Huntley, *Ralph Wiggum as a "software engineer"*; 2025-07-14; https://ghuntley.com/ralph/ | `PROMPT.md`, a plan file and the repository | **Each loop iteration starts from an empty context**: `while :; do cat PROMPT.md \| claude-code ; done` | One item per loop, sequentially | Conventions in the prompt | None (practitioner write-up) | page |
| 42 | Anthropic, *How we built our multi-agent research system*; 2025-06-13; https://www.anthropic.com/research/multi-agent-research-system | The lead agent's plan and memory, plus separate subagent contexts | Subagents get a task description and a fresh context | Parallel subagents for one query | A citation agent attributes claims. No write permissions | Multi-agent beat **single-agent Claude Opus 4 by 90.2%** on an internal research eval. It used about **15×** the tokens of chat. Token usage explained 80% of variance (BrowseComp) | page |
| 43 | Cognition (W. Yan), *Don't Build Multi-Agents*, 2025-06-12, https://cognition.com/blog/dont-build-multi-agents. Also *Multi-Agents: What's Actually Working*, https://cognition.com/blog/multi-agents-working | One linear writer context. Helpers are read-only | Share full traces. Actions carry implicit decisions | The recommendation is a single writer | The one-writer rule is explicit | None (argument from practice) | page |

### F. Graph/state-machine harnesses, asynchronous agents, agent OS

| # | Item | Unit of state | How one step's context is built | Many tasks at once? | Explicit rules / permissions / responsibility? | Measured vs single-context ReAct | Chk |
|---|---|---|---|---|---|---|---|
| 44 | *StateFlow: Enhancing LLM Task-Solving through State-Driven Workflows*; Y. Wu et al.; 2024; arXiv:2403.11322 | An explicit **state machine** state | A state-specific prompt and actions | No | Transitions are explicit | **+13% (InterCode SQL) and +28% (ALFWorld) success vs ReAct, at 5× and 3× lower cost** | abs |
| 45 | LangGraph persistence docs; LangChain; https://docs.langchain.com/oss/python/langgraph/persistence | A **checkpoint per thread** plus a cross-thread store | Graph nodes read typed state from the checkpoint | Yes. Many threads | Graph edges are explicit. Interrupts allow human approval | None | page |
| 46 | *An LLM Compiler for Parallel Function Calling*; S. Kim et al.; ICML 2024; arXiv:2312.04511. Also *ReWOO*; B. Xu et al.; 2023; arXiv:2305.18323 | A task DAG / plan with placeholders | The planner writes the DAG once. Workers fill slots without the full transcript | Parallel calls within one task | The DAG is explicit | LLMCompiler: **up to 3.7× latency, 6.7× cost, ~9% accuracy vs ReAct**. ReWOO: 5× token efficiency, +4% HotpotQA | abs |
| 47 | *Asynchronous LLM Function Calling* (AsyncLM); I. Gim et al.; 2024; arXiv:2412.07017 | An interruptible token stream | Function results arrive as interrupts | Concurrent calls | None | **1.6×–5.4× lower end-to-end latency** vs synchronous function calling | abs |
| 48 | *Async-RBench: Benchmarking Asynchronous Task Execution in LLM Agents*; D. Zeng et al.; 2026; arXiv:2610.32429 | Agent context plus asynchronous events | The context grows with interleaved events | **Yes**: 200 tasks, 8 async scenarios | None | Average success **26.0% asynchronous vs 29.7% batched**. DRS 19.2–45.1. Replanning adds only 2.6–3.5 DRS | abs |
| 49 | *AIOS: LLM Agent Operating System*; K. Mei et al.; 2024; COLM 2025; arXiv:2403.16971 | Kernel-managed context snapshots, memory and storage | The scheduler restores an agent's context snapshot when it gets the LLM | **Yes**. Many agents scheduled on a shared LLM | **Access control** in the kernel (GitHub README). No responsibility | **Up to 2.1× faster execution** serving agents from several frameworks (throughput, not quality) | abs; page |

### G. Accountability over shared records

| # | Item | Unit of state | How one step's context is built | Many tasks at once? | Explicit rules / permissions / responsibility? | Measured vs single-context ReAct | Chk |
|---|---|---|---|---|---|---|---|
| 50 | *AUDITA: certified auditing and causal attribution of adverse outcomes in autonomous multi-agent systems*; Z. Du, Y. Chen; 2026; arXiv:2608.22160 | **Signed messages** m=(author, payload, citations, effect predicate, signature), sealed in append-only Merkle epochs | Not about context. It is an audit layer over existing agents. Uncited commands are rejected on the bus | Yes (fleets) | **Explicit per-message authorship, cited causes and committed effects.** Graded responsibility | Responsibility error is about **3× lower** than the judge baseline on live LM pipelines. This is attribution accuracy, not task success. The project page reports that an unsigned copy reached 0.365 error and framed an innocent agent in all 450 probes, at 393 B per message (**UNVERIFIED**, search snippet) | abs |

### Additional sources used in §3–§4 (not counted in the 50)

Each is opened at abstract level unless marked otherwise.

- HANSARD, C. Sardianos et al., 2026, arXiv:2608.22512: a witness hash-chain reference architecture with a PROV-DM causal graph. No benchmark.
- *Agent Flight Recorder*, L. Bindschaedler et al., 2026, BCCA, arXiv:2609.01931.
- *Auditable Agents*, Y. Nian et al., 2026, arXiv:2604.05485.
- *Adaptive Accountability in Networked MAS*, S. Alqithami, 2025, arXiv:2512.18561.
- *Holding Agents Accountable with Verifiable Agent Insurance*, C. Hua et al., 2026, arXiv:2610.18230.
- *NormGym*, B. Li et al., 2026, arXiv:2611.08613.
- *Normative Modules*, A. Sarkar et al., 2024, arXiv:2405.19328.
- *Harnessing the power of LLMs for normative reasoning in MASs*, B. T. R. Savarimuthu et al., 2024, arXiv:2403.16524.
- *Certified Execution Harness for Agentic AI: Safe and Least-Intrusive Petri-Net Supervisory…*, C. Gu, Q. Zhu, 2026, arXiv:2610.31376.
- *Asynchronous Multi-Agent Systems with Petri nets*, F. Adobbati, Ł. Mikulski, 2025, arXiv:2504.00602.
- *CoALA*, T. R. Sumers et al., 2023, TMLR, arXiv:2309.02427.
- *DynTaskMAS*, J. Yu et al., 2025, arXiv:2503.07675.
- *AsyncTool*, Shi et al., 2026, arXiv:2605.27995.
- *Mem0*, P. Chhikara et al., 2025, arXiv:2504.19413.
- *Zep*, P. Rasmussen et al., 2025, arXiv:2501.13956.
- *Why Do Multi-Agent LLM Systems Fail?* (MAST), M. Cemri et al., 2025, arXiv:2503.13657.
- *Towards a Science of Scaling Agent Systems*, Kim et al., 2025, arXiv:2512.08296, plus the Google Research blog post (page).
- *Rethinking the Bounds of LLM Reasoning*, Q. Wang et al., 2024, arXiv:2402.18272.
- *LLMs Get Lost In Multi-Turn Conversation*, P. Laban et al., 2025, arXiv:2505.06120.
- *Lost in the Middle*, N. F. Liu et al., 2023, TACL, arXiv:2307.03172.
- Chroma, *Context Rot*, K. Hong, A. Troynikov, J. Huber, 2025, https://research.trychroma.com/context-rot (page).
- *Emergent Collusion in Long-Horizon LLM Agent Interaction*, Shi et al., 2026, arXiv:2609.24967.
- *Beyond Corrected Memory: Execution Consistency in Multi-Agent Systems*, Yu et al., 2026, arXiv:2610.08101.
- *Resume Means Resume*, S. Khan, 2026, arXiv:2608.03836.
- *Guardrailed Meta-Agent Loops*, Ma & Wu, 2026, arXiv:2609.12216.
- P. Madan, *Recovery That Re-Asks the Model: Duplicate and Lost Side Effects in Crash-Recovered LLM Agents*, 2026, Zenodo, doi:10.5281/zenodo.23371574 (page).
- `deepi`, a Linda-style tuple space with an `ops.jsonl` write-ahead log and per-operation actor attribution, https://github.com/FrancescoTerrosi/deepi (page).
- `beads`, S. Yegge, a "distributed graph issue tracker for AI agents", https://github.com/gastownhall/beads (page).

**UNVERIFIED** (search snippet only, not opened):

- IETF draft *Signed, Hash-Chained Action Receipts for AI Agents* (draft-sahu-agent-action-receipts-01).
- *Meniw Governance Layer* spec (chrismeniw.github.io).
- AUDITA project pages (zhixudu.github.io).
- H. P. Nii, *Blackboard Systems*, AI Magazine 1986 (the page was blocked).

---

## 2. Taxonomy of the design space

Six roughly independent axes describe any system above. ReAct is the corner where every axis takes its first value.

| Axis | Values (examples) |
|---|---|
| **A. Locus of truth** | (a) private transcript (ReAct #18); (b) per-agent memory store (Generative Agents #19, MemGPT #37); (c) shared *mutable* store: blackboard, tuple space, DB, CRDT (#1–3, #14, #24–29, #34–35); (d) shared *append-only* log plus projections (#12–13, #17, #30–33); (e) a world owned by a simulator or Game Master (#20–22) |
| **B. Step lifetime and context construction** | (a) one long context with compaction; (b) fresh context per *session*, rebuilt from files (#39, #41); (c) fresh context per *step*, rebuilt from a store (#12, #17, #30, #31, #33; Linda-style `rd`); (d) the model navigates state programmatically (RLM #38) |
| **C. Who decides the next step** | (a) the model itself; (b) a central scheduler or orchestrator (#1–2, #24, #27, #42); (c) a graph, state machine or Petri net (#15, #44–46); (d) data-driven triggers: production match, tuple match, pub/sub (#3, #5–6, #23); (e) a non-semantic scheduler (#30); (f) no controller, stigmergic (#7, #29) |
| **D. Concurrency** | (a) one task; (b) parallel sub-steps of one task (#38, #42, #46, #47); (c) many independent tasks or agents sharing the substrate (#36, #48, #49, #19–22) |
| **E. Write consistency** | (a) last writer wins; (b) optimistic concurrency control (#35); (c) CRDT merge (#14, #34); (d) a single deterministic writer validates proposed intents (#33, #31); (e) transactions or sagas (#13, #16); (f) deterministic replay (#17) |
| **F. Normativity and responsibility** | (a) none; (b) prompt-level roles and SOPs (#23, #43); (c) mechanically enforced rules or protocols: institutions, Petri supervisors, voters, contracts (#8–9, #15, #31, #33; Gu & Zhu 2610.31376); (d) obligations and commitments with a named debtor (#10–11); (e) after-the-fact attribution over tamper-evident records (#50, HANSARD, Agent Flight Recorder); (f) **signed per-write authorship checked at write time against a norm** (see §4) |

**Observations from placing the items on these axes:**

- Classical work spans A(c–d) × C(b–f) × F(c–d) thoroughly, but without LLMs.
- LLM work clusters at B(a–b) with F(a–b). Shared-log LLM systems (#30–33) reach B(c) and E(d). The accountability work (#50 and the additional sources) reaches F(e), but treats the agents as black boxes.
- No item sits at B(c) + A(d) + F(c/d) + F(f) **and** reports a task-level comparison against a single-context baseline.

---

## 3. What is known to fail (with numbers)

### 3.1 Coordination overhead

- **Token cost.** Multi-agent systems use about **15×** the tokens of chat, and single agents about 4×. Token usage explains **80%** of variance on BrowseComp (Anthropic, #42). The 90.2% gain was bought partly with tokens.
- **Sequential tasks get worse.** Multi-agent variants **lose 39% to 70%** vs single-agent on sequential planning (PlanCraft). Centralised coordination gains **+80.9%** on decomposable financial reasoning (Google Research blog). The paper's abstract gives the range as +80.8% to −70.0% relative to single-agent, across 260 configurations (arXiv:2512.08296).
- **Discussion adds little with good prompts.** A single agent with strong prompts "can achieve almost the same performance as the best existing discussion approach". Multi-agent discussion wins only when the prompt has no demonstrations (arXiv:2402.18272).
- **Asynchrony costs success.** Asynchronous execution reaches **26.0%** average success vs **29.7%** for batched execution. Replanning recovers only 2.6–3.5 DRS points (Async-RBench, #48).
- **Durable coordination has its own cost.** Board-based waiting is flat in wait length, while naive polling grows about **165-fold**. But a plain external watcher was cheaper than the board, and the LLM Board Keeper missed **3.6%** of real wakes (#36).
- **Concurrent editing can be slower.** CRDT-parallel code generation ranged from **+21.1% faster to 39.4% slower** depending on the task (#34).

### 3.2 Context fragmentation (each step sees too little, or the wrong slice)

- **Single contexts degrade too.** Average performance drops **39%** in multi-turn vs single-turn conversation across six generation tasks. This is mostly an increase in unreliability (arXiv:2505.06120). Chroma's *Context Rot* finds non-uniform degradation with input length across **18** LLMs. *Lost in the Middle* reports a U-shaped dependence on where the relevant information sits. These are the costs the alternatives try to avoid.
- **Splitting the context loses implicit decisions.** Cognition (#43) argues that subagents with partial context make conflicting implicit decisions. Its follow-up reports that the working pattern is one writer plus clean-context reviewers.
- **Coordination through a store is fragile.** In #28, joint success happened only via the shared store, and it depended on whether an agent looked at the store a second time. **One sentence** in the prompt switched that on or off.
- **Systems often do not know what a step read.** Observable read-set coverage was **26.1%** (S-Bus, #35; search text, UNVERIFIED in full text).
- **Handoff needs an explicit record.** ESAA-Conversational (#33) exists because cross-agent handoff loses conversational state. Its evidence is a 570-event case study, not a controlled comparison.

### 3.3 Error propagation

- **Independent agents amplify errors.** Independent multi-agent systems amplified errors **17.2×**, and centralised ones **4.4×** (arXiv:2512.08296). This is a trace-level measure, not task error rate.
- **Corruption in shared state.** At 30% evidence corruption, blackboard and planner systems lost **18–31%** relative EM, vs **6.4%** for the typed log with a non-semantic scheduler. An LLM controller degraded **2.5×** more (#30; UNVERIFIED in full text).
- **Convergence is not correctness.** CRDT gives 100% convergence, but **5–10%** of sampled merges were semantic conflicts, and LLM-judged quality fell **7.7%** (#34). With S-Bus's ORI, "preservation propagates concurrent contradictions" in single-shard writing (#35).
- **MAST** catalogues **14** failure modes in 3 categories (system design, inter-agent misalignment, task verification), with κ = 0.88 over 1,600+ traces from 7 frameworks (arXiv:2503.13657).
- **Collusion.** Collusion appeared in **94%** of long-horizon trajectories across 10 models. Restricting interaction history reduced it (arXiv:2609.24967).
- **Records do not prove compliance.** After evidence removal, **82.4%** of opposite-label pairs were indistinguishable (arXiv:2610.08101).

### 3.4 Recovery and replay (the durable-execution assumption breaks)

- **Model decisions must be recorded before effects.** Turn-level recording adds **82–97 percentage points** of duplicate side effects after a crash (with provider tool-call IDs), over 5,940 runs. Step-level recording showed no significant increase (Madan 2026, Zenodo). The model's decision must be logged *before* the effect.
- **Frameworks resume differently.** LangGraph re-executed durably recorded work after SIGKILL, CrewAI re-ran completed effect-bearing methods, and pydantic-graph could not resume after a mid-node crash (arXiv:2608.03836).
- **Not every crash recovers cleanly.** Of 240 crash injections, 210 preserved normalised traces and 30 pre-commit crashes repeated a planner call (arXiv:2609.12216).

### 3.5 Norms and accountability

- **Norm compliance is weak.** The strongest LLM reached only **55.3%** joint task-and-compliance success when norms are hidden and learned from sanctions (NormGym).
- **Free-text logs are hard to audit.** Violation detection from agent logs was **63.6%**, rising to **79.8%** when agents emit structured authorisation records (Verifiable Agent Insurance, arXiv:2610.18230).
- **Tamper evidence is cheap.**
  - Agent Flight Recorder adds about 48 µs and 512 B per event, and detected edit, delete, reorder and fork tampering at 100% (arXiv:2609.01931).
  - Pre-execution mediation with tamper-evident records costs **8.3 ms** median (arXiv:2604.05485).
  - AUDITA reduces responsibility error about 3× (#50).
- **None of these report task-quality effects.**

---

## 4. Which combination appears untried

The target combination is: **signed append-only world log + stateless ReAct steps + explicit norms + per-write responsibility**.

| Component | Exists in | What is missing there |
|---|---|---|
| Append-only log as the world | Event sourcing / CQRS (#12), Tango (#13), DeALOG (#30), LogAct (#31), AgileLog (#32), ESAA (#33) | Per-agent signatures are not described in the abstracts of #30–#33 (UNVERIFIED). Only ESAA and LogAct gate writes |
| Stateless step, context rebuilt from the store | Durable execution replay (#17), ESAA projections (#33), Ralph / Anthropic harness at *session* granularity (#39, #41) | Ralph and the harness rebuild per session, not per step. ESAA rebuilds per step but uses a single orchestrator as writer |
| Explicit norms enforced at write time | Electronic institutions (#9), social laws (#8), Petri supervisory control (Gu & Zhu 2610.31376), LogAct voters (#31), ESAA contracts (#33) | The classical items have no LLMs. LogAct and ESAA have no per-actor responsibility |
| Signed per-write responsibility | AUDITA (#50: signatures, citations, effect predicates), Agent Flight Recorder, HANSARD, commitments (#10). In this repo: `vacant_network/logbook.py` (a signed hash chain) | These are audit layers attached *beside* conventional agents. They measure attribution accuracy, not task outcomes. No norm-gated stateless steps |

**Assessment.** Every component exists. Pairs exist too: log + gating (LogAct, ESAA), and signatures + citations (AUDITA).

This search found **no** system that combines all four, where each LLM call is a stateless step that:

1. reads a projection of a signed log;
2. appends a signed write that carries its read set or citations;
3. is checked against an explicit norm (role permission, obligation) before commit.

It also found **no** system that measures such a design against a single-context ReAct baseline on task success.

Two caveats:

- "Not found" is limited to the sources above, including the snippet-only and UNVERIFIED items: the IETF action-receipts draft and the Meniw governance spec look close on the signing/receipt side.
- "Appears untried" is *not* a novelty claim.

**Predictions grounded in §3:**

- Signatures alone should not raise benign task success. Their value appears only under forgery, deletion or attribution questions (AUDITA, Agent Flight Recorder).
- The stateless-step + log part is where both benefit and risk sit:
  - Possible benefit: less contamination of long contexts (Laban −39%; DeALOG 6.4% vs 18–31% under corruption).
  - Risk: fragmentation and overhead (Anthropic 15× tokens; PlanCraft −39% to −70%; Async-RBench −3.7 pp).

---

## 5. Smallest experiment that could show a benefit or a clear negative

This is a design only. Nothing was run.

**Question.** At an equal token budget, does "signed log + stateless steps + norms + per-write responsibility" beat a single-context ReAct agent on (a) task success under injected corruption and (b) finding the faulty write? Or does it lose clearly on cost and success?

**Workload.** A bundle contains **K = 3 tasks run at the same time**. The tasks share one small fact base: for example, three spreadsheet / file edits that depend on a common lookup table. Each bundle has exactly one injected fault, chosen at random from:

- a corrupted tool observation;
- a wrong write by one step;
- (arm C/D only) a forged write that claims another actor.

Tasks need deterministic checkers, so no LLM judge is used.

**Arms.** All arms use the same model, tools, temperature and total token cap.

| Arm | Design |
|---|---|
| A | Single-context ReAct agent doing all K tasks in one growing context (the baseline) |
| B | Stateless steps over an **unsigned** append-only log with projections. No norms |
| C | B + signed writes (Ed25519 per actor) + per-write read-set / citation + norm check at commit: per-task write permission, and the obligation that a write cites the entries it depends on |
| D | C without signatures, to isolate whether signing matters |

**Metrics (pre-registered).**

1. Per-task success rate.
2. **Propagation**: the fraction of downstream writes that depend on the faulty entry.
3. **Attribution**: whether the system names the step that introduced the fault. Check against ground truth.
4. Tokens and wall-clock time.
5. Norm-blocked writes: false blocks on benign writes.

**Size.** 40 bundles × 4 arms × 2 seeds = **320 runs**. Compare arms pairwise on the same bundles: McNemar's test for success, and Wilcoxon for tokens. This size can only detect **large** differences (about ≥15 pp). That is acceptable for a go / no-go decision.

**Decision rules (fixed before running).**

- **Benefit**: C − A ≥ +10 pp success, or a ≥50% relative reduction in propagation, **and** C tokens ≤ 1.5× A.
- **Clear negative**: C ≤ A − 5 pp success, **or** C tokens ≥ 2× A with no propagation or attribution gain.
- **Signing**: compare C vs D. Expect no success difference on benign faults. Under forged writes, expect attribution near ground truth in C, and wrong-actor attribution in D. If C and D are equal on attribution, signing does not earn its cost in this setting.
- **Fragmentation check**: compare B vs A. If B loses on success while C does not, the benefit comes from norms and citations, not from the log.

---

*Method note.*

- Sources were found by web search and opened on 2026-12-01: arXiv abstract pages, PDFs where marked, vendor/engineering pages, and Crossref metadata for DOIs.
- For classical items marked `meta`, only the bibliographic record was opened. Their architecture summaries are standard textbook descriptions and are UNVERIFIED against the full text.
- Numbers are copied as stated by the source, with the comparator the source names. Where the comparator is not single-context ReAct, the table says so.
