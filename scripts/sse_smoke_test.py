#!/usr/bin/env python3
"""手工 SSE 连通性冒烟：python scripts/sse_smoke_test.py --url http://127.0.0.1:23335/multi_api"""
import argparse
import json
import sys

import requests

DEFAULT_URL = "http://127.0.0.1:23335/multi_api"

TEST_DATA = {
    "access_key": "202607131443301513",
    "user_query": "15000000000 撤单问题",
    "additional_info": "只能在180天内回退业务",
    "zc_query_parameter": {
        "operid": "测试工号",
        "servnumber": "15000000000",
        "region": "999",
        "starttime": "",
        "endtime": "",
        "time_jf": "",
    },
    "nk_query_parameter": {},
    "session_id": "smoke-001",
    "region_num": "999",
}


def parse_sse_line(line: str) -> dict:
    if not line.startswith("data:"):
        return {"type": "UNKNOWN"}
    raw = line[len("data:") :].strip()
    if raw == "[DONE]":
        return {"type": "DONE"}
    try:
        return {"type": "DATA", "content": json.loads(raw)}
    except json.JSONDecodeError:
        return {"type": "RAW", "content": raw}


def main() -> int:
    parser = argparse.ArgumentParser(description="xiaoxin KAS SSE 冒烟测试")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()

    print(f"📤 POST {args.url}")
    print(json.dumps(TEST_DATA, ensure_ascii=False, indent=2))
    print("-" * 50)

    try:
        response = requests.post(args.url, json=TEST_DATA, timeout=args.timeout, stream=True)
        if response.status_code != 200:
            print(f"❌ HTTP {response.status_code}: {response.text}")
            return 1

        collected = []
        for line in response.iter_lines(decode_unicode=True):
            if not line:
                continue
            parsed = parse_sse_line(line)
            if parsed["type"] == "DONE":
                print("\n✅ 收到 [DONE]")
                break
            if parsed["type"] == "DATA":
                event = parsed["content"]
                content = event.get("content")
                if content:
                    print(str(content), end="", flush=True)
                    collected.append(str(content))
                else:
                    print(f"\n[{event.get('type')}] {json.dumps(event, ensure_ascii=False)}")
        print(f"\n✅ 流式结束，累计文本 {len(''.join(collected))} 字符")
        return 0
    except requests.exceptions.ConnectionError:
        print(f"❌ 无法连接 {args.url}，请先启动服务")
    except requests.exceptions.Timeout:
        print("⏰ 请求超时")
    except KeyboardInterrupt:
        print("\n👋 用户中断")
        return 130
    except Exception as exc:  # noqa: BLE001
        print(f"🚨 未知错误: {exc}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
