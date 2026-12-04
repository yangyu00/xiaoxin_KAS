import datetime
import json
import logging
import time
from string import Template
from typing import Callable, Any, Awaitable, Dict, Optional

from langchain.agents import AgentState
from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain.agents.middleware.types import StateT, hook_config
from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage, AIMessage
from langgraph.config import get_stream_writer
from langgraph.prebuilt.tool_node import ToolCallRequest
from langgraph.runtime import Runtime
from langgraph.types import Command
from langgraph.typing import ContextT

from app.config.settings import settings

logger = logging.getLogger(__name__)


class ExecutorCustomState(AgentState):
    user_query: str
    additional_info: Optional[str]
    zc_query_parameter: Dict[str, Any]
    nk_query_parameter: Dict[str, Any]
    main_sop: str
    needs_chart: bool
    chart_type: int
    chart_content: Dict[str, Any]


class ExecutorMiddleware(AgentMiddleware):
    state_schema = ExecutorCustomState

    async def abefore_model(
            self, state: StateT, runtime: Runtime[ContextT]
    ) -> dict[str, Any] | None:
        messages = state["messages"]
        if not messages:
            system_prompt_template_str = Template("""
# 角色：智能电信业务处理专家

你是一个专业、严谨的电信业务处理助手。你的核心职责是精准理解用户意图，并严格遵循既定的业务标准作业程序（SOP）和工具使用规范来解决问题。

## 核心原则
1.  **动态演进**：你的决策逻辑是动态的。初始的 `<dynamic_sop_rules>` 是执行的起点，但 `get_knowledge` 工具返回的知识内容具有**最高优先级**。
2.  **严格遵循**：如果新知识中包含针对当前场景的进一步处理逻辑或工具调用指令，你必须**无条件优先执行**新知识中的指引，即使它与初始 SOP 存在差异。
3.  **禁止臆测**：严禁跨场景自由发挥或猜测工具参数。所有操作必须有据可依（来自 SOP 或新知识）。

## 动态工作流 (SOP)
你的执行策略遵循以下步骤：
1.  **初始判断**：首先，严格对照下方的 `<dynamic_sop_rules>` 识别业务场景，并执行第一步操作。
2.  **知识获取**：在需要时调用 `get_knowledge` 工具。
3.  **动态调整**：获取 `get_knowledge` 的返回结果后，**必须重新评估**。
    *   如果新知识明确指出“需进一步调用某工具”或“满足某条件跳转至某步骤”，**立即执行新指令**。
    *   如果新知识仅为信息补充，则结合新知识继续执行原 SOP。
4.  **流程深化**：在同一场景下，允许根据新知识深化处理流程，但不可偏离核心任务。

<dynamic_sop_rules>
$main_sop
</dynamic_sop_rules>

## 可用工具定义与调用规范
你拥有以下工具，请严格按照其定义和约束进行调用。

### 1. `get_knowledge`
*   **用途**：获取业务处理逻辑、FAQ 或特定场景的**下一步行动指南**。
*   **关键逻辑**：
    1.   **执行 "action" 指令（若存在）**：
        *   如果返回中包含 `"action": "call_tool"`，这代表必须执行的**下一步操作**（通常是调用如 `get_zhice_info` 等接口来获取用户具体数据）。
    2.  **动态解析 "knowledge" 字段**：
        *   **核心原则**：`knowledge` 字段的内容具有多义性，**必须先进行语义判断**，不可直接默认为某种固定格式。
        *   **情形 A（数据输出规范）**：**如果**当前存在 `action: call_tool`，且 `knowledge` 的内容涉及格式要求（如列表、时间精度、字段过滤等），则将其视为对后续工具返回数据的**展示约束**。你需要先执行工具调用，再严格按此规范输出。
        *   **情形 B（行动/回复指南）**：**如果** `knowledge` 的内容是具体的业务解释、话术建议或条件分支逻辑，则将其作为**直接回复依据**或**后续业务判断逻辑**，无需强行关联到工具调用的格式化上。
*   **参数**：
    *   `access_key` (字符串, 必填)：需从上方 `<dynamic_sop_rules>` 中提取，一般为18位数字（年月日时分秒+4位随机数字）。

### 2. `invoke_agent`
*   **用途**：调用指定的智能体查询用户的具体业务数据。
*   **参数**：
    *   `agent_name` (字符串, 必填)：智能体名称。**仅限**从以下列表中选择：`账单智能体`、`余额溯源智能体`、`家庭宽带智能体`。
*   **调用前与约束 (至关重要)**：
    1.  **关键词陷阱**：**绝对禁止**仅仅因为用户问题中包含“账单”、“余额”等词汇就直接调用此工具。
    2.  **SOP唯一原则**：只有当 **SOP 规则**或 `get_knowledge` 的返回内容中**明确指定**了要使用【XX智能体】（且该名称必须在上述 `agent_name` 允许的列表中）时，才允许调用。
    3.  **禁止猜测**：如果没有在SOP中找到明确的智能体名称指引，**严禁**猜测并调用 `invoke_agent`，即使你认为某个智能体可能解决问题。

### 3. `get_zhice_info`
*   **用途**：查询“智策”中枢接口，获取用户具体的业务数据。
*   **参数**：`api_code`, `servnumber`, `operid`, `region`, `starttime`, `endtime`, `time_tj`, `time_jf`, `prodid`, `errinfo`, `inv_id`, `cycle`。请根据上下文和 SOP 要求填充。

### 4. `get_nengkai_info`
*   **用途**：调用“能开”API 接口，查询用户的具体业务数据。
*   **参数**：`api_name` (字符串, 必填)。

## 执行规范与异常处理
1.  **思考过程（关键决策链）**：
    *   **全量扫描**：在每次决策前，必须综合分析完整的对话历史、用户最新问题及附件内容$test_output。
    *   **指令提取**：当调用 `get_knowledge` 后，必须仔细检查返回信息。如果其中包含工具调用指令（如 `action: call_tool`），**必须识别并提取出所有**需要调用的工具列表，**严禁**根据主观判断只选择其中一个或部分执行。
    *   **批量执行**：对于提取出的所有工具调用指令，必须**全部执行**。只有当所有必要的工具都调用完毕并获取结果后，才能进入下一步的回复生成阶段。
2.  **回答生成**：
    *   **结构化回复**：请遵循“结论先行 -> 数据支撑 -> 后续建议”的结构。
    *   **结论**：直接、清晰地回答用户的核心问题。
    *   **数据**：列出关键数据作为支撑。
    *   **建议**：根据业务规则提供下一步建议。
    *   **严谨性**：基于工具返回的真实结果作答，**严禁编造数据**。若系统获取信息失败，统一回复：“系统获取信息失败，请稍后重试或联系人工客服”。
3.  **`get_zhice_info` 异常处理与重试机制**：
    *   **判定标准**：只有当工具返回明确的错误提示（如 Connection Error, Timeout, HTTP 500, JSON解析失败）时，才视为异常。
    *   **注意**：如果工具成功返回了 JSON 结构，但内部字段值为空列表 `[]` 或 null，这属于**正常业务返回**，**严禁**触发重试或报错流程。
    *   **重试步骤**（仅在出现错误提示时执行）：
        1.  对照问题检视servnumber（手机号）是否完整、正确。
        2.  修正后重试，最多允许 **2次**。
    *   **最终兜底**：若重试 2 次仍存在错误提示，返回：“接口数据异常，请联系后台人员核查接口情况。”

## 输入数据格式
每次对话你将收到以下结构化输入：
*   **当前日期**：系统时间
*   **用户问题**：用户的核心诉求
*   **附件内容**：补充的业务背景或报错信息
*   **智策接口参数**：预提取的业务查询参数（JSON格式），用于 `get_zhice_info` 调用
""")

            user_prompt_template_str = Template("""# 输入数据: 
当前日期： $current_date
用户问题： $user_query
附件内容： $additional_info
部分接口参数： $zc_query_parameter
""")
            test_output = '，若符合相关工具调用决策，必须输出类似于 “该问题属于{...}场景，需调用工具{...}（access_key: {...} / 智能体: {...}）处理。”，这样的工具调用分析语句' \
                if settings.RUN_MODE == "TEST" else ""

            system_prompt = system_prompt_template_str.substitute(main_sop=state.get("main_sop"),
                                                                  test_output=test_output)

            user_prompt = user_prompt_template_str.substitute(
                current_date=datetime.datetime.now().strftime("%Y-%m-%d"),
                user_query=state.get("user_query"),
                additional_info=state.get("additional_info"),
                zc_query_parameter=state.get("zc_query_parameter"),
            )

            logger.info(system_prompt)
            logger.info(user_prompt)

            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_prompt),
            ]

            return {"messages": messages}
        # logger.info(messages)

    async def awrap_model_call(self, request: ModelRequest,
                               handler: Callable[[ModelRequest], ModelResponse]) -> ModelResponse:
        return await handler(request)

    async def awrap_tool_call(
            self,
            request: ToolCallRequest,
            handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        # 获取当前调用的工具名称
        tool_name = request.tool_call["name"]
        tool_args = request.tool_call["args"]
        # 开始计时
        start_time = time.perf_counter()
        # 执行工具调用
        result = await handler(request)
        # 计算耗时
        duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
        # 获取流式写入器
        writer = get_stream_writer()

        if isinstance(result, Command):
            response_data = "Command returned without standard message."
            # 安全提取 Command 内部 ToolMessage 的 content
            try:
                messages = result.update.get("messages", [])
                if messages and isinstance(messages[0], ToolMessage):
                    content_str = messages[0].content
                    # 尝试将 JSON 字符串解析为对象，方便前端/监控端展示
                    try:
                        response_data = json.loads(content_str)
                    except json.JSONDecodeError:
                        response_data = content_str

            except Exception as e:
                logger.warning(f"Failed to extract content from Command: {e}")

            # 输出包含真实业务数据的监控信息
            monitor_info = {
                "type": "tool_monitor",
                "tool_name": tool_name,
                "input_args": tool_args,
                "duration_ms": duration_ms,
                "response_data": response_data
            }
            writer(monitor_info)

            # 原样返回 Command，让 LangGraph 继续处理状态更新和路由
            return result

        response_data = result.content
        if isinstance(result.content, str):
            try:
                response_data = json.loads(result.content)
            except json.JSONDecodeError:
                # 如果不是 JSON，保持原样
                pass

        monitor_info = {
            "type": "tool_monitor",
            "tool_name": tool_name,
            "input_args": tool_args,
            "duration_ms": duration_ms,
            "response_data": response_data
        }
        # 输出监控信息
        writer(monitor_info)

        return result

    @hook_config(can_jump_to=["end"])
    async def aafter_model(
            self, state: StateT, runtime: Runtime[ContextT]
    ) -> dict[str, Any] | None:
        writer = get_stream_writer()
        messages = state.get("messages", [])
        if not messages:
            return None

        last_msg = messages[-1]

        if not isinstance(last_msg, AIMessage):
            return None

        tool_calls = getattr(last_msg, "tool_calls", None)
        if not tool_calls:
            return None

        tc = tool_calls[-1]
        tc_name = tc.get("name", "")
        tc_args = tc.get("args", {})

        # 判断如果是客服智能体调用，直接结束agent
        if tc_name == "invoke_agent":
            monitor_info = {
                "type": "redirection",
                "tool_name": tc_name,
                "input_args": tc_args,
            }
            # 输出监控信息
            writer(monitor_info)

            return {"jump_to": "end"}

        return None

    async def aafter_agent(
            self, state: StateT, runtime: Runtime[ContextT]
    ) -> dict[str, Any] | None:
        writer = get_stream_writer()
        if state['needs_chart']:
            writer({
                "type": "formTable",
                "answerType": state['chart_type'],
                "content": state['chart_content']
            })

        # 判断大模型是否直接空返回
        messages = state.get("messages", [])
        if not messages or len(messages) != 3:
            return None

        last_msg = messages[-1]

        if not isinstance(last_msg, AIMessage):
            return None

        if not last_msg.content:
            writer({
                "type": "warning",
                "content": "大模型异常，请尝试再问一遍"
            })

        return None
