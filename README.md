# xiaoxin KAS — 电信业务知识问答 Agent 服务

基于 **FastAPI + LangChain / LangGraph** 的流式业务问答服务。一次请求先按 `access_key` 从向量知识库取回该场景的 SOP（标准作业程序），再由带工具调用能力的 Executor Agent 按 SOP 执行：查知识、查智策中枢、查能开接口，或转交子智能体，最终以 **SSE（Server-Sent Events）** 逐步推回日志、模型 token、工具监控、图表和重定向事件。

本目录是对 `yangyu00/xiaoxin_KAS` 的结构性重构与精简版。**外部 API 契约保持兼容**：`POST /multi_api` 路径、请求字段、SSE 事件类型、`[DONE]` 结束标记均未改变，另新增 `GET /health`。取数依据、两轮精简与修复的完整记录、行为差异和验证结果统一记在 [§7 重构与精简记录](#7-重构与精简记录)。

---

## 1. 快速开始

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# .env 已随项目附带并填好真实连接参数，键名按 Settings 字段，无需再复制
# 如需换成自己的值，按 .env.example 的字段名覆盖即可
python -m app.main          # 或： uvicorn app.main:app --host 0.0.0.0 --port 23335

# 另开终端做流式连通性冒烟
python scripts/sse_smoke_test.py --url http://127.0.0.1:23335/multi_api
```

健康检查：`GET /health` → `{"status":"ok"}`。

> 服务依赖内网 Milvus / 智策 / 能开 / GBase，本地若无网络可达，启动会在创建连接池或首次请求时失败，这是预期行为。`LLM_HEALTH_CHECK_ON_STARTUP=false`（默认）可让服务在 LLM 暂不可用时仍能启动。

---

## 2. API 契约

### `POST /multi_api`

```json
{
  "access_key": "202607131443301513",
  "user_query": "这个手机号为什么欠费不停机",
  "additional_info": "只能在180天内回退业务",
  "zc_query_parameter": {"servnumber": "150xxxxxxxx", "region": "999"},
  "nk_query_parameter": {"TELNUM": "150xxxxxxxx"},
  "session_id": "sess-001",
  "region_num": "999"
}
```

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `access_key` | str | 是 | 主 SOP 对应的知识 ID |
| `user_query` | str | 是 | 用户问题 |
| `additional_info` | str \| null | 否 | 补充业务背景 |
| `zc_query_parameter` | object | 否 | 智策接口预提取参数 |
| `nk_query_parameter` | object | 否 | 能开接口预提取参数，常用 `TELNUM` / `CYCLE` |
| `session_id` | str | 否 | 会话标识，默认 `""` |
| `region_num` | str | 否 | 区域编码，空值时路由层补 `999` |

响应为 `text/event-stream`，每行 `data: <JSON>\n\n`，最后一行 `data: [DONE]\n\n`。

| `type` | 含义 | 典型字段 |
| --- | --- | --- |
| `logs` | 节点进度日志 | `content` |
| `messages` | 模型 token | `content` |
| `tool_monitor` | 工具调用监控 | `tool_name`, `input_args`, `duration_ms`, `response_data` |
| `redirection` | 命中 `invoke_agent`，转交子智能体 | `tool_name`, `input_args` |
| `formTable` | 图表数据 | `answerType`, `content` |
| `warning` | 可恢复的异常提示 | `content` |
| `error` | 节点 / 工具 / 知识库接口失败 | `content` |

`invoke_agent` 仅允许 `账单智能体` / `余额溯源智能体` / `家庭宽带智能体`，且必须由 SOP 或 `get_knowledge` 返回内容明确指定。

服务未就绪时返回 HTTP 503，响应体为 `{"code":500,"message":"Workflow 未初始化，服务尚未就绪","data":{"session_id":...}}`。

---

## 3. 工作流

```mermaid
flowchart LR
    A[POST /multi_api] --> B[integrate_info]
    B -->|access_key 命中 SOP| C[executor Agent]
    B -->|缺失 / 空知识 / 异常| E[END]
    C --> D[SSE: messages / tool_monitor / formTable / redirection]
    C --> E
    E --> F[data: DONE]
```

`integrate_info` 按 `access_key` 取回主 SOP 并存入 `sop_cache`；`executor` 的输入除 `main_sop` 外还包含 `resources`（`AppResources`），工具通过 `InjectedState` 取共享客户端，不依赖任何模块级全局对象。`get_knowledge` 查同一个 `access_key` 时直接复用缓存，不再重复请求知识库。

| 工具 | 作用 | 关键入参 |
| --- | --- | --- |
| `get_knowledge` | 按知识 ID 取动态 SOP / 下一步指令，支持 `/*正则*/`、`(...)` AND 组、逗号/顿号 OR 规则 | `access_key` |
| `get_zhice_info` | 智策中枢查询，内建三类接口的时间参数归一化与余额趋势图转换 | `api_code` 等 |
| `get_nengkai_info` | 能开：`balance` 余额、`baoyuefei` 包月费（含单位换算与字段汉化） | `api_name` |
| `invoke_agent` | 命中后由中间件 `jump_to: end`，直接转交子智能体 | `agent_name` |

四个工具的 `args_schema` 字段与函数签名由 `tests/test_tool_schema.py` 静态守护，加字段漏改一处即测试失败。

---

## 4. 目录结构

```
.
├── app/
│   ├── main.py                  # app factory、lifespan、资源装配
│   ├── api/routes.py            # /multi_api、/health
│   ├── config/settings.py       # pydantic-settings 单一配置源
│   ├── domain/                  # DTO、Graph/Agent State、智策参数纯函数
│   ├── infra/resources.py       # AppResources：共享 HTTP 客户端 / 连接池 / 各 service
│   ├── core/
│   │   ├── agent/               # 提示词、中间件、LangGraph 工作流
│   │   ├── tools/               # 工具 + 显式 TOOLS 清单 + _json.dumps
│   │   └── knowledge_rules.py   # 条件规则解析（零第三方依赖，可单测）
│   └── services/                # rag / zhice / nengkai / gbase 外部集成
├── scripts/sse_smoke_test.py    # 手工 SSE 冒烟脚本
├── tests/                       # unittest（纯逻辑 + 工具入参一致性守护）
├── .env
├── .env.example
├── pyproject.toml
└── README.md
```

---

## 5. 配置

所有配置从环境变量（或项目根 `.env`）读取，**字段缺失时启动即报错**，源码不再内置任何内网地址作为默认值。键名只以 `Settings` 字段为准，不做旧命名兼容；`.env` 中拼错或遗留的键会在启动时显式告警。本次交付已附带填好真实值的 `.env`（22 个键）。

| 分组 | 变量 |
| --- | --- |
| 应用 | `RUN_MODE`(DEV/TEST/PROD)、`API_HOST`、`API_PORT`、`LLM_HEALTH_CHECK_ON_STARTUP` |
| LLM | `EXEC_LLM_API_KEY`、`EXEC_LLM_BASE_URL`、`EXEC_LLM_MODEL_NAME`、`EXEC_LLM_TEMPERATURE`、`LLM_MAX_RETRIES`、`HTTP_REQUEST_TIMEOUT` |
| 知识/智策 | `QUERY_KNOWLEDGE_BY_IDS_URL`、`USER_INFO_API_URL`、`ZHICE_STAFF_NO` |
| GBase | `GBASE_HOST`、`GBASE_USER`、`GBASE_PASSWORD` |
| 能开-余额 | `NK_BALANCE_BASE_URL`、`NK_BALANCE_CLIENT_ID`、`NK_BALANCE_CLIENT_SECRET` |
| 能开-包月费 | `NK_BAOYUEFEI_BASE_URL`、`NK_BAOYUEFEI_CLIENT_ID`、`NK_BAOYUEFEI_CLIENT_SECRET` |

- **协议常量收回代码**：GBase 端口/库名、能开 token 与查询路径、接口重试次数不随环境变化，不再是配置键，见 `app/services/gbase.py` 与 `app/services/nengkai/client.py`。
- **键名一致性**：`.env` = `.env.example` = `Settings` 字段 = 22 个键，不含旧仓库命名，也不含代码读不到的键。`get_settings()` 启动时对 `.env` 里的未识别键发 `WARNING`；保留 `extra="ignore"` 是为了不误判部署机 `os.environ` 里的系统变量。
- **运行模式**：`RUN_MODE=TEST` 时系统提示会加入「输出工具调用分析语句」的调试要求；编排层不再额外追加调试 `messages` 事件。
- **重试分层**：ChatOpenAI 的 `LLM_MAX_RETRIES` 是 SDK 网络层；提示词里的 ≤2 次是模型层业务重试；能开客户端的 `MAX_ATTEMPTS` 是上游接口层。三层互不覆盖，不要在工具层再加一层。
- 换环境时直接改 `.env`；同名环境变量优先级高于文件。

---

## 6. 测试与质量

```bash
python -m compileall -q app scripts tests     # 全量语法检查
python -m unittest discover -s tests -v       # 纯逻辑 + 工具入参一致性（无需安装业务依赖）
ruff check .                                  # 需 pip install -e ".[dev]"
pytest                                       # 可选，能收集 unittest 用例
```

共 19 个用例：`test_knowledge_rules.py` 覆盖条件规则解析（9）、`test_zhice_params.py` 覆盖智策入参归一化（9）、`test_tool_schema.py` 用 AST 守护工具入参对齐（1）。

> 本环境不含 `fastapi / langchain>=1 / langgraph>=1 / aiomysql / pydantic-settings` 及内网服务，故只做了语法编译、零依赖单测与静态检查；完整启动、Agent 流式链路与内网接口连通性需在部署环境回归。

---

## 7. 重构与精简记录

### 7.1 取数与校验

按顺序请求 codeload 包体，**第一条即命中并停止**：

| 项 | 结果 |
| --- | --- |
| URL | `https://codeload.github.com/yangyu00/xiaoxin_KAS/tar.gz/refs/heads/master` |
| HTTP | 200 |
| gzip | `gzip -t` 通过，解压为合法 tar（pax header） |
| 解压后文件 | 54 个 |

校验只看 HTTP 状态、gzip 合法性与解压后文件数；未使用 HEAD、未用文件体积判断、未使用网页快照或记忆补全仓库内容，第二条 URL 未参与取数。（首次 `tar` 因沙盒禁止 `utime` 返回非零，文件其实已解出；按判据重新解压确认 54 个文件后判定命中。）

原仓库为单提交 `init`，主要问题集中在：凭据硬编码并随 `.env` 入库、模块级全局与反向 import、`pkgutil` 动态扫描注册工具、配置无类型校验、HTTP 客户端不关闭、异常被吞成业务空结果、`.idea/` 入库。重构保留了外部契约，按 `api / domain / core / services / infra / config` 分层，用 `AppResources` + `lifespan` 管理资源，`pydantic-settings` 统一配置。

### 7.2 第一轮：过度设计清理

共同特征：**为想象中的扩展点造一层间接 / 注册 / 通用工厂，而全项目只有一个真实用法**。起点是 `@tool_registry.register("executor_tools")`。

| 位置 | 为什么是过度设计 | 处理 |
| --- | --- | --- |
| `core/tools/base/registry.py` | `ToolRegistry` 支持命名空间、去重、`clear()`、`get_namespaces()`；实际只有 `executor_tools` 一个命名空间、4 个工具，后两个方法零调用，`main.py` 只用它打一条日志 | 删 `core/tools/base/`，改为 `core/tools/__init__.py` 中 `TOOLS = [...]` 显式列表；去掉 `import app.core.tools  # 触发注册` |
| `core/tools/base/result.py` | `tool_command` 带 `_UNSET` 哨兵、8 个关键字参数、`payload`/`data` 双形态；只被 2 个工具调用，另 2 个自己 `_dump` / 直接返回字符串，"统一返回"从未统一 | 删文件；工具直接返回 `str`（LangGraph 自动包 `ToolMessage`），连带删掉 `InjectedToolCallId` 与 `Command` 样板 |
| `needs_chart` / `chart_type` / `chart_content` | 三个 state 字段贯穿 state → workflow → result → middleware，只为发一个 `formTable` 事件；而 `awrap_tool_call` 本来就在同一流写入点发 `tool_monitor` | 工具直接 `get_stream_writer()` 发事件，删 3 个 state 字段与 `aafter_agent` 图表分支 |
| `awrap_model_call` / `ToolRetryMiddleware` | 前者纯透传空壳；后者永不触发——4 个工具全 `except Exception` 返回错误串，能开客户端内部已有重试 | 全删 |
| `llm_clients.py` / `QueryByIdsRequest` / `NengkaiError` / `ZhiceError` | 单调用点的 4 行工厂、只用于生成 3 字段 dict 的 pydantic model、两个无专门捕获的自定义异常 | 分别内联进 `lifespan`、改直接构造 dict、改用 `RuntimeError` |
| `next_action` 三态状态机 | 图只有两个节点；`"EXTRACT"` 只作初始值、`"FINISH"` 写完无人读；`_node_execute` 还塞一条假的 `HumanMessage`，而 `GraphState.messages` 无消费者 | 用 `main_sop is None` 作条件边判据，节点返回 `{}` |
| `app/utils/` + `AiAlgoResponseDTO` | `build_success_response` 零调用，`build_error_response` 仅服务一个 503 分支，却撑起一个 DTO、两个 builder、一个包 | 内联 503 响应（字段不变），删整包 |
| `routes._workflow()` / `test_project_contract.py` | 前者只 `raise` 再被自己 `except`；后者用 AST 强制 `.env` 键名一一对应、禁止只出现在注释里的 `pkgutil` 字面量，守护的是上一次重构而非业务契约 | 删；改为直接判空，配置缺项由 `BaseSettings` 报错 |
| `_emit_test_hint` / `len(messages) != 3` / `max_tool_call_rounds` / `.idea/` | 编排层混入调试分支、依赖"恰好三条消息"的魔术数字、代码从未读取却被配置测试供奉的死字段、IDE 工程文件入库 | 删除或改为按末条消息状态判断；`.env` 31→30 键 |

**明确保留**（不是过度设计）：`AppResources` + `lifespan` 资源生命周期、`Settings` 必填校验、`InjectedState` 注入；四个 `args_schema` BaseModel（LangChain 入参契约，含 `Literal` 约束）；`core/knowledge_rules.py` 与两个零依赖单测；`ZhiceResult.chart_type`（业务数据，与已删 state 字段同名但无关）；全部外部契约。

### 7.3 第二轮：修复

| 主题 | 修复 |
| --- | --- |
| 配置静默吞键 | `get_settings()` 启动时解析 `.env` 并比对 `Settings.model_fields`，未识别键发 `WARNING`。未改成 `extra="forbid"`：无法实测该版本对部署机 `os.environ` 系统变量的行为，误判会导致生产启动失败 |
| 死配置 / 对称配置 | 包月费补齐与余额对称的重试（原先 `max_attempts` 对它无效）；删冗余 `prodid_fallback`（兜底只在 `get_zhice_info` 一处）；删零引用的 `AppResources.settings`；**8 个协议常量收回代码**，`.env` 30→22 键；两组能开配置用模块常量 + 4 行 `Endpoint` 构造去重 |
| RAG 吞异常 | 上游正常 `data=[]` 仍为空列表（业务空）；HTTP 错误 / 超时 / 解析失败抛 `RuntimeError`，由节点发 `error` 事件，不再伪装成「未找到 SOP」 |
| 重复查询 | 新增 `sop_cache`，`get_knowledge` 命中同一 `access_key` 直接复用首次结果；查其他 ID 仍走真实请求 |
| token 缓存 | `NengkaiClient._tokens` 按 `client_id` 缓存：有 `expires_in` 时提前 60 秒过期，无则 600 秒保守 TTL，重试耗尽后清缓存 |
| 边界与判断 | 空回复兜底补上「末条是 `ToolMessage`」；`ZhiceService` 的图表判断由子串改等值；两处模板改用 `safe_substitute` 作零成本防御；提示词把重试措辞明确为「模型层、不要叠加」，**不改动任何重试次数** |
| 一致性 | `rag_service.py` 从 `loguru` 切到标准库日志并移除该依赖；新增 `test_tool_schema.py` 用 AST 守护四个工具入参对齐；13 处重复 `json.dumps` 收敛到 `core/tools/_json.py` 一个函数（无包、无类、无注册表）；为 `time_tj` 不进 `businessInfo` 补上游契约注释 |

### 7.4 复核判定与未改动项

- **两条复核后判定为误报**：`string.Template.substitute` 不会递归解析替换值，`main_sop` 含 `$xxx` 并不会抛错；提示词里的「最多 2 次」是模型层业务重试，工具确实返回错误串供模型判断，并未与实现脱节。两处只做防御性加固与文档化，不计为修复真实缺陷。
- **按交付约定未改动**：仓库仍附带含真实凭据的 `.env`（未轮换、未清 Git 历史），`run_mode` 默认值仍为 `"TEST"`。详见 [§8 已知限制](#8-已知限制与后续建议)。
- README §8 中无依赖锁文件、`/multi_api` 无鉴权无限流、`session_id` 仅透传、SSE 中途失败无法改 HTTP 状态码等属于产品/运维决策，不在代码修复范围。

### 7.5 行为差异（部署前需回归）

1. `formTable` 从「agent 结束后」提前到「工具命中时」发出；事件类型与字段不变。
2. `RUN_MODE=TEST` 不再额外追加两条调试 `messages`；提示词中的工具调用分析语句要求保留。
3. 工具返回由 `Command` 改为 `str`；`tool_monitor.response_data` 仍由中间件解析 JSON 后展示，结构不变。
4. 知识库接口故障从 `warning: 未找到 SOP` 变为 `error` 事件，调用方需能识别。
5. 包月费查询失败会重试至 `MAX_ATTEMPTS` 次才报错；原先一次失败即抛错。
6. 提示词里关于 2 次重试的措辞有微调，模型行为可能略有变化。
7. `.env` 删除 8 个非凭据常量键后，若部署侧曾依赖这些键覆盖常量，需改用代码常量——这是唯一需要运维确认的配置变更。
8. `/multi_api`、SSE 事件类型、`[DONE]`、`/health`、工具返回结构、503 响应体均不变。

### 7.6 数字与验证记录

| 指标 | 原仓库 | 第一轮后 | 当前 |
| --- | --- | --- | --- |
| Python 文件 | 41 | 34 | 36（+`_json.py`、+`test_tool_schema.py`） |
| Python 代码行数 | 1993 | 1654 | 1779 |
| `.env` 键数 | 31 | 30 | 22 |
| 运行时依赖 | — | 10 | 9（−`loguru`） |
| 单测用例 | — | 18 | 19 |

| 检查 | 结果 |
| --- | --- |
| `python -m compileall -q app scripts tests` | 通过 |
| `python -m unittest discover -s tests -v` | 19 个用例全部通过（规则解析 9 + 智策入参 9 + 工具入参一致性 1） |
| 依赖替身行为验证 | 5 项全过：token 缓存（两次查询仅取一次 token）、包月费两败一胜（POST 4 次）、全败抛错且清缓存、RAG HTTP 500 抛错而 `data=[]` 仍空、未知配置键只告警拼错键 |
| 残留静态检查 | `tool_registry` / `ToolRegistry` / `tool_command` / `response_builder` / `ToolRetryMiddleware` / `next_action` / `needs_chart` / `loguru` / `prodid_fallback` / `resources.settings` / 8 个已删配置键 引用均为 0 |
| 一致性 | `.env`(22) == `.env.example`(22) == `Settings` 字段(22)；本地 `from app...` import 目标全部存在 |
| 完整启动 / Agent 流式链路 / 内网接口 | 未验证，需部署环境回归（原因见 §6） |

删除的模块与目录：`core/tools/base/`、`core/agent/llm_clients.py`、`app/utils/`、`tests/test_project_contract.py`、`.idea/`。

---

## 8. 已知限制与后续建议

- **凭据风险（按交付约定未处理）**：仓库仍附带含真实连接参数的 `.env`。这些凭据一旦进入 Git 历史，仅删除文件无效，需轮换并清理历史；生产部署应改用环境变量注入，仓库只保留占位值的 `.env.example`。`RUN_MODE` 默认值仍为 `TEST`，生产漏配会让系统提示带上调试用的工具调用分析语句要求。
- 依赖版本敏感：`create_agent`、`AgentMiddleware` 属于 LangChain 1.x API，已在 `pyproject.toml` 限定大版本，建议进一步用锁文件固定小版本。
- `/multi_api` 无鉴权、无限流、无会话持久化；`session_id` 目前仅透传。
- SSE 流中途失败只能以 `error` 事件告知，无法再改 HTTP 状态码；调用方需解析事件。
- `get_knowledge` 返回的 `action: call_tool` 靠提示词约束模型执行，建议后续改成确定性的图节点路由，减少模型自由度。
- 上游异常目前统一转成中文错误文案并结束流程，建议补充结构化错误码与可观测性（trace_id、指标、重试统计）。
