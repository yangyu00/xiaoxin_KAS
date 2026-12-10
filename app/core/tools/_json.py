"""工具返回值的序列化约定：消除各工具重复的 json.dumps 参数样板。

单纯一个函数，无状态、无注册表、无扩展点。
"""
import json
from typing import Any


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)
