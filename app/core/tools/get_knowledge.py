import json
import logging
import re
from typing import Annotated, List, Union, Dict

import httpx
from langchain.tools import tool
from langgraph.prebuilt import InjectedState
from pydantic import BaseModel, Field

from app.core.tools.base.registry import tool_registry
from app.services.rag_service import RAGService

logger = logging.getLogger(__name__)
api_client = httpx.AsyncClient(timeout=300)


def _parse_condition(condition_str):
    """
    解析规则字符串，优先识别 /*...*/ 标记的正则表达式
    """
    if not condition_str:
        return []

    result = []
    i = 0
    length = len(condition_str)

    # 缓冲区：用于累积普通文本字符
    current_text_buffer = ""

    def flush_text_buffer():
        """将缓冲区中的文本保存为 text 节点"""
        nonlocal current_text_buffer
        text = current_text_buffer.strip()
        if text:
            result.append({'type': 'text', 'value': text})
        current_text_buffer = ""

    while i < length:
        char = condition_str[i]
        # 预读下一个字符，防止越界
        next_char = condition_str[i + 1] if i + 1 < length else ""

        # ==========================================
        # 1. 优先处理正则表达式标记 /* ... */
        # ==========================================
        if char == '/' and next_char == '*':
            # 遇到 /*，先把前面累积的普通文本存起来
            flush_text_buffer()

            # 寻找结束标记 */
            end_idx = condition_str.find('*/', i + 2)
            if end_idx != -1:
                # 提取 /* 和 */ 中间的内容
                regex_content = condition_str[i + 2: end_idx]
                result.append({
                    'type': 'regex',
                    'value': regex_content
                })
                # 指针直接跳过整个 /*...*/ 结构
                i = end_idx + 2
                continue
            else:
                # 如果没有闭合的 */，视为普通文本处理（防止死循环）
                current_text_buffer += char
                i += 1
                continue

        # ==========================================
        # 2. 处理组合逻辑 (...) -> 对应 type: 'and'
        # ==========================================
        if char == '(':
            flush_text_buffer()
            # 寻找对应的右括号，注意处理嵌套括号的情况
            depth = 1
            start_content = i + 1
            j = start_content
            while j < length and depth > 0:
                if condition_str[j] == '(':
                    depth += 1
                if condition_str[j] == ')':
                    depth -= 1
                j += 1

            # 提取括号内的子字符串
            inner_content = condition_str[start_content:j - 1]
            # 递归调用自身解析括号内的内容
            and_group = _parse_condition(inner_content)

            # 包装成 and 类型
            if and_group:
                result.append({'type': 'and', 'keywords': and_group})

            i = j  # 指针跳过整个括号部分
            continue

        # ==========================================
        # 3. 处理分隔符 (逗号、顿号)
        # ==========================================
        if char in [',', '，', '、']:
            flush_text_buffer()
            i += 1
            continue

        # ==========================================
        # 4. 处理普通文本
        # ==========================================
        # 忽略右括号，因为它应该被上面的逻辑处理了
        if char != ')':
            current_text_buffer += char

        i += 1

    # 循环结束后，检查缓冲区是否还有剩余文本
    flush_text_buffer()

    return result


def _clean_and_transform_text(text: str) -> str:
    """只处理普通文本：保留中英文数字并转大写"""
    if not text:
        return ""
    # 移除非中文、非字母、非数字的字符，保留 \s
    cleaned_text = re.sub(r'[^\u4e00-\u9fa5a-zA-Z0-9\s]', '', text)
    # 转大写（仅针对普通文本，正则不应该走这里）
    return cleaned_text.upper()


def _match_single_item(item: Dict, text: str) -> bool:
    """匹配单个项"""
    if item['type'] == 'text':
        # 清洗用户输入文本进行匹配
        cleaned_text = _clean_and_transform_text(text)
        return item['value'] in cleaned_text
    elif item['type'] == 'regex':
        # 直接使用原始正则匹配原始文本（或者根据需求决定是否清洗）
        # 这里假设 text 是原始用户查询
        return bool(re.search(item['value'], text))
    return False


def _check_match(text: str, rules: List[Union[Dict, None]]) -> bool:
    """
    核心匹配引擎。
    rules 现在是 [RuleGroup, MatchItem, MatchItem, ...] 的混合列表。
    """
    # 注意：这里假设只要匹配到列表中的任意一个规则（隐式的 OR）就算通过
    for rule in rules:
        if not rule:
            continue

        if rule['type'] == 'and':
            # AND 组：所有子项都必须匹配
            if all(_match_single_item(kw, text) for kw in rule['keywords']):
                return True
        elif rule.get('type') in ['text', 'regex']:
            # 这里直接匹配独立的项（相当于 OR 组里的一个元素）
            if _match_single_item(rule, text):
                return True
    return False


# 1. 定义输入 Schema (BusinessInfo)
class BusinessInfo(BaseModel):
    """
    Input schema for calling get_knowledge.
    """
    access_key: str = Field("", description="知识id")


# 2. 使用 @tool 装饰器定义工具
@tool_registry.register("executor_tools")
@tool(args_schema=BusinessInfo)
async def get_knowledge(access_key: str, state: Annotated[dict, InjectedState], ) -> str:
    """
    调用后端API接口查询，用于获取某一知识id对应的信息。
    返回内容包含知识本身以及下一步的行动指令（如果需要）。
    """
    logger.info(f"正在调用知识id查询接口...")
    logger.info(f"知识id为 {access_key}")

    rag_service = RAGService()
    try:
        user_query = state.get("user_query", "")

        # 从RAG服务获取知识和元数据
        qa_list = await rag_service.spec_query(ids=[access_key])

        if not qa_list:
            return json.dumps({"code": 1, "msg": "未找到相关知识信息"}, ensure_ascii=False, indent=2)

        qa_item = qa_list[0]
        response_data = {
            "knowledge": qa_item.get("answer", "")
        }

        metadata = qa_item.get("metadata", {})
        # 1. 判断是否过滤工具接口查询
        pass_condition_str = metadata.get("接口关键匹配", "")
        stop_condition_str = metadata.get("接口停止匹配", "")

        if pass_condition_str or stop_condition_str:
            # 检查是否匹配
            is_pass = _check_match(user_query, _parse_condition(pass_condition_str))
            is_stop = _check_match(user_query, _parse_condition(stop_condition_str))

            # 1. 如果满足停止匹配规则，直接返回
            if is_stop:
                return json.dumps(response_data, ensure_ascii=False, indent=2)

            # 2. 如果关键匹配不为空，但未通过验证
            if pass_condition_str and not is_pass:
                return json.dumps(response_data, ensure_ascii=False, indent=2)

        # 2. 获取元数据中的查询接口标识，并判断是否需要进一步调用工具
        query_interface = qa_item.get("metadata", {}).get("查询sql/接口", "")

        if query_interface:
            if query_interface.startswith("接口-"):
                # 需要调用智策接口
                response_data["action"] = "call_tool"
                response_data["tool_to_call"] = "get_zhice_info"
                # 提取api_code，其他参数由Agent根据上下文补全
                response_data["tool_parameters"] = {
                    "api_code": query_interface.replace("接口-", "")
                }
            elif query_interface.startswith("能开-"):
                # 需要调用能开接口
                response_data["action"] = "call_tool"
                response_data["tool_to_call"] = "get_nengkai_info"
                response_data["tool_parameters"] = {
                    "api_name": query_interface.replace("能开-", "")
                }

        # 返回结构化的JSON字符串
        return json.dumps(response_data, ensure_ascii=False, indent=2)

    except Exception as e:
        logger.error(f"调用 get_knowledge 工具失败: {str(e)}", exc_info=True)
        return json.dumps({"code": 1, "msg": f"调用 get_knowledge 工具获取数据失败：{str(e)}"}, ensure_ascii=False,
                          indent=2)
    finally:
        # 关闭客户端连接
        await rag_service.close()
