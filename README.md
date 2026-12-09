# xiaoxin KAS — 电信业务知识问答 Agent 服务

基于 **FastAPI + LangChain / LangGraph** 的流式业务问答服务。一次请求先按 `access_key` 从向量知识库取回该场景的 SOP（标准作业程序），再由带工具调用能力的 Executor Agent 按 SOP 执行：查知识、查智策中枢、查能开接口、或转交子智能体，最终以 **SSE（Server-Sent Events）** 逐步推回日志、模型 token、工具监控、图表和重定向事件。

> 本目录是对 `yangyu00/xiaoxin_KAS` 的一次结构性重构。**外部 API 契约（`/multi_api` 路径、请求字段、SSE 事件类型、`[DONE]` 结束标记）保持兼容**，内部按分层、依赖注入、配置集中外置和工程化做了重写。项目根附带填好真实连接参数的 `.env`，可直接启动。

---

## 1. 原仓库分析

### 1.1 它做了什么

| 层 | 原实现 |
| --- | --- |
| 入口 | `app/main.py`：FastAPI，`POST /multi_api` 返回 `text/event-stream`；`lifespan` 里初始化 LLM、Workflow、GBase 连接池 |
| 编排 | `app/core/agent/workflow.py`：LangGraph 两节点图 `integrate_info → executor → END` |
| 节点 1 | 用 `access_key` 调 Milvus 向量服务 `query_by_ids`，取 `metadata.content` 作为 `main_sop` |
| 节点 2 | `create_agent` + `ExecutorMiddleware` + `ToolRetryMiddleware`，流式透传 `messages` / `custom` 事件 |
| 中间件 | 注入 SOP 系统提示词、工具耗时监控、`invoke_agent` 跳转结束、图表 `formTable` 事件 |
| 工具 | `get_knowledge`、`get_zhice_info`、`get_nengkai_info`、`invoke_agent`，靠 `pkgutil` 动态扫描注册 |
| 外部依赖 | Milvus 知识库、智策中枢 HTTP 接口、能开 OAuth + 业务接口、GBase（MySQL 协议）、Redis |

### 1.2 主要问题

**安全（最高优先级）**

- 真实 `.env` 被提交进仓库，含 Redis 密码、LLM API Key 和内网服务地址。
- `app/utils/gbase.py` 硬编码两套数据库账号密码；`get_balance_data.py` / `get_baoyuefei_data.py` 硬编码两组能开 `client_id` / `client_secret`；测试脚本含真实手机号和内网 URL。
- 这些凭据一旦进入 Git 历史，仅删除文件无效，**必须轮换并清理历史**。

**架构**

- `main.py` 用 3 个 `global` 保存运行时对象；`get_baoyuefei_data.py` 反向 `from app.main import gbase_db_pool`，形成对 Web 入口的循环依赖，且未初始化时静默拿到 `None`。
- 配置是类属性 + `os.getenv`，`import` 时即读 `.env`，无类型校验、无多环境隔离；`EXEC_LLM_TEMPERATURE` 标注为 `str`，`RUN_MODE` 是裸字符串。
- 多个模块各建一个模块级 `httpx.AsyncClient` 且从不关闭；`RAGService` 每次调用新建客户端；启动时强制对 LLM 发一次真实 `ainvoke("你好")`，把外部可用性绑进启动链路。
- `app/core/tools/__init__.py` 用 `pkgutil` 动态 import 全部子模块完成注册，隐式、不可预测。

**正确性与可维护性**

- `_node_integrate_info` 直接取 `qa_list[0]`，知识库返回空列表会抛异常后被吞掉；缺少 `access_key` 只打日志不拦截。
- `get_nengkai_info` 遇到未知 `api_name` 隐式返回 `None`；`get_zhice_info` 无条件用 state 覆盖 LLM 传入的 `prodid`。
- 工作流把异常包装成 `HumanMessage` 塞回状态；`StreamingResponse` 已开始后 `build_error_response` 无法回写。
- `get_knowledge.py` 里塞了 120 行条件规则解析；`get_baoyuefei_data.py` 把 HTTP、单位换算、字段改名混在一起；`my_test_unit` 缺 `nk_query_parameter`（必填）且提示端口写错。
- 没有 `pyproject.toml` / 依赖锁定 / `.gitignore` / README / 自动化测试；`.idea/` 入库；`watch.py` 是空文件；`RedisClient` 与 `AsyncGbaseDB` 无任何调用点（死代码）。

### 1.3 重构对照

| 主题 | 重构后 |
| --- | --- |
| 凭据 | 全部从项目根 `.env` / 环境变量读取，源码零明文口令，字段用 `SecretStr`；`.env` 按交付要求随项目附带 |
| 配置 | `pydantic-settings` 单一 `Settings`，`lru_cache` 单例，`RunMode` 字面量约束，缺必填项启动即报错 |
| 依赖注入 | `AppResources` 在 `lifespan` 创建并挂到 `app.state`；工具经 `InjectedState` 拿资源，**彻底移除反向 import `app.main`** |
| 资源生命周期 | 共享 `httpx.AsyncClient`、单一 GBase 连接池，退出时统一关闭；LLM 真实健康检查改为可配置开关，默认关闭 |
| 分层 | `api / domain / core(agent,tools) / services / infra / config / utils`，提示词、规则解析、参数归一化各自独立 |
| 工具 | 显式注册（替代动态扫描）、按工具命名入参 Schema、统一 `tool_command` 构造 `Command`/`ToolMessage`、未知分支返回明确错误 |
| 外部契约 | `POST /multi_api` 与 SSE 事件不变；新增 `GET /health`；错误改为流内 `{"type":"error"}` 事件 |
| 工程化 | `pyproject.toml`、`.gitignore`、`.env` + `.env.example`、冒烟脚本、`unittest` 架构守护测试、README |

**有意的行为变更（请留意）**

1. `additional_info` / `zc_query_parameter` / `nk_query_parameter` 现在有合理默认值，旧测试脚本缺字段不再 422。
2. `prodid`：LLM 传参优先，`state.zc_query_parameter.prodid` 仅作兜底（原实现无条件覆盖）。
3. 查询知识库时带上 `region_num`（原实现丢弃了该参数）。
4. 缺少 `access_key`、知识为空、节点异常会产出 `warning` / `error` 事件并正常结束流，不再静默继续。
5. 能开余额接口重试从「14 次静默」改为可配置的默认 3 次、带日志与退避；失败抛错而非返回 `False`。
6. 删除未使用的 Redis 客户端、第一套 GBase 连接配置、`watch.py`、`.idea/`。若后续要做会话缓存，建议按 `AppResources` 的注入方式重新引入。

---

## 2. 快速开始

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

## 3. API 契约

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
| `messages` | 模型 token / TEST 模式提示 | `content` |
| `tool_monitor` | 工具调用监控 | `tool_name`, `input_args`, `duration_ms`, `response_data` |
| `redirection` | 命中 `invoke_agent`，转交子智能体 | `tool_name`, `input_args` |
| `formTable` | 图表数据 | `answerType`, `content` |
| `warning` | 可恢复的异常提示 | `content` |
| `error` | **新增**：节点/工具失败 | `content` |

`invoke_agent` 仅允许 `账单智能体` / `余额溯源智能体` / `家庭宽带智能体`，且必须由 SOP 或 `get_knowledge` 返回内容明确指定。

---

## 4. 工作流

```mermaid
flowchart LR
    A[POST /multi_api] --> B[integrate_info]
    B -->|access_key 命中 SOP| C[executor Agent]
    B -->|缺失 / 空知识 / 异常| E[END]
    C --> D[SSE: messages / tool_monitor / formTable / redirection]
    C --> E
    E --> F[data: DONE]
```

`executor` 的输入除 `main_sop` 外还包含 `resources`（`AppResources`），工具通过 `InjectedState` 取共享客户端，不再依赖任何模块级全局对象。

可用工具：

| 工具 | 作用 | 关键入参 |
| --- | --- | --- |
| `get_knowledge` | 按知识 ID 取动态 SOP / 下一步指令，支持 `/*正则*/`、`(...)` AND 组、逗号/顿号 OR 规则 | `access_key` |
| `get_zhice_info` | 智策中枢查询，内建三类接口的时间参数归一化与余额趋势图转换 | `api_code` 等 |
| `get_nengkai_info` | 能开：`balance` 余额、`baoyuefei` 包月费（含单位换算与字段汉化） | `api_name` |
| `invoke_agent` | 命中后由中间件 `jump_to: end`，直接转交子智能体 | `agent_name` |

---

## 5. 目录结构

```
.
├── app/
│   ├── main.py                  # app factory、lifespan、资源装配
│   ├── api/routes.py            # /multi_api、/health
│   ├── config/settings.py       # pydantic-settings 单一配置源
│   ├── domain/                  # DTO、Graph/Agent State、智策参数纯函数
│   ├── infra/resources.py       # AppResources：共享 HTTP 客户端 / 连接池 / 各 service
│   ├── core/
│   │   ├── agent/               # LLM 工厂、提示词、中间件、LangGraph 工作流
│   │   ├── tools/               # 工具 + 注册表 + 统一结果构造
│   │   └── knowledge_rules.py   # 条件规则解析（零第三方依赖，可单测）
│   ├── services/                # rag / zhice / nengkai / gbase 外部集成
│   └── utils/response_builder.py
├── scripts/sse_smoke_test.py    # 手工 SSE 冒烟脚本
├── tests/                       # unittest（纯逻辑 + 架构守护）
├── .env.example
├── pyproject.toml
└── README.md
```

---

## 6. 配置

所有配置从环境变量（或项目根 `.env`）读取，**字段缺失时启动即报错**，源码不再内置任何内网地址作为默认值。键名只以 `Settings` 字段为准，不做旧命名兼容。本次交付已附带填好真实值的 `.env`（31 个键），`pip install` 后直接 `python -m app.main` 即可启动。

| 分组 | 变量 |
| --- | --- |
| 应用 | `RUN_MODE`(DEV/TEST/PROD)、`API_HOST`、`API_PORT`、`LLM_HEALTH_CHECK_ON_STARTUP` |
| LLM | `EXEC_LLM_API_KEY`、`EXEC_LLM_BASE_URL`、`EXEC_LLM_MODEL_NAME`、`EXEC_LLM_TEMPERATURE`、`LLM_MAX_RETRIES`、`HTTP_REQUEST_TIMEOUT`、`MAX_TOOL_CALL_ROUNDS` |
| 知识/智策 | `QUERY_KNOWLEDGE_BY_IDS_URL`、`USER_INFO_API_URL`、`ZHICE_STAFF_NO` |
| GBase | `GBASE_HOST`、`GBASE_PORT`、`GBASE_USER`、`GBASE_PASSWORD`、`GBASE_DB` |
| 能开-余额 | `NK_BALANCE_BASE_URL`、`NK_BALANCE_CLIENT_ID`、`NK_BALANCE_CLIENT_SECRET`、`NK_BALANCE_TOKEN_PATH`、`NK_BALANCE_QUERY_PATH`、`NK_BALANCE_MAX_ATTEMPTS` |
| 能开-包月费 | `NK_BAOYUEFEI_*`（同上） |

> `RUN_MODE=TEST` 时中间件会在系统提示中加入「输出工具调用分析语句」的调试要求，并在工具命中知识/智策时追加 `messages` 提示——与原行为一致。

### 配置命名与来源

- **键名只以重构版 `app/config/settings.py` 的 `Settings` 字段为准**（字段大写即环境变量名）。`.env` 与 `.env.example` 均为 31 个键，与字段一一对应；不含 `REDIS_*` 等旧仓库命名，也不含任何当前代码读不到的键。架构守护测试会强制三者保持一致。
- 取值仍来自原仓库：应用 / LLM / 知识库 / 智策条目取自原 `.env`；`GBASE_*` 取自原 `app/utils/gbase.py` 中 `get_asyncDB2("opera")` 的连接池参数；两组 `NK_*` 取自原 `get_balance_data.py` / `get_baoyuefei_data.py` 的 OAuth 与接口地址。这些原本散落在源码里的硬编码值，现在按重构后的字段命名统一收进配置。
- 换环境时直接改 `.env`；同名环境变量优先级高于文件。

---

## 7. 测试与质量

```bash
python -m compileall -q app scripts tests     # 全量语法检查
python -m unittest discover -s tests -v       # 纯逻辑 + 架构守护（无需安装业务依赖）
ruff check .                                  # 需 pip install -e ".[dev]"
pytest                                       # 可选，能收集 unittest 用例
```

`tests/test_project_contract.py` 是架构守护测试：校验 `.env` 存在、键名与 `Settings` 字段（及 `.env.example`）一一对应且必填项齐全、禁止 `.idea/`、禁止源码里出现明文口令赋值、禁止再出现 `from app.main import ...` 反向依赖与 `pkgutil` 动态扫描。

**未在本环境验证的部分**：本仓库依赖 `fastapi / langchain>=1 / langgraph>=1 / aiomysql / pydantic-settings` 及内网服务，交付环境未提供这些依赖和网络，因此只做了语法编译与零依赖单测；完整启动、Agent 流式链路与内网接口连通性需在部署环境回归。

---

## 8. 已知限制与后续建议

- 依赖版本敏感：`create_agent`、`AgentMiddleware`、`ToolRetryMiddleware` 属于 LangChain 1.x API，已在 `pyproject.toml` 限定大版本，建议进一步用锁文件固定小版本。
- `/multi_api` 无鉴权、无限流、无会话持久化；`session_id` 目前仅透传。
- SSE 流中途失败只能以 `error` 事件告知，无法再改 HTTP 状态码；调用方需解析事件。
- `get_knowledge` 返回的 `action: call_tool` 靠提示词约束模型执行，建议后续改成确定性的图节点路由，减少模型自由度。
- 上游异常目前统一转成中文错误文案并结束流程，建议补充结构化错误码与可观测性（trace_id、指标、重试统计）。
