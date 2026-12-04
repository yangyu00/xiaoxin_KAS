import requests
import json
import sys

API_URL = "http://127.0.0.1:23335/multi_api"

# 构造测试数据
test_data = {
    "access_key": "202607131443301513",
    "user_query": "15020868271 撤单问题",
    "additional_info": "只能在180天内回退业务",
    "zc_query_parameter": {
        "operid": "菲比丘比",
        "servnumber": "15020868271",
        "region": "999",
        "starttime": "",
        "endtime": "",
        "time_jf": ""
    }

}


def parse_sse_line(line: str) -> dict:
    """
    简单解析 SSE (Server-Sent Events) 格式
    格式通常为: data: {"content": "Hello"}
    """
    if line.startswith("data:"):
        json_str = line[len("data:"):].strip()
        if json_str == "[DONE]":
            return {"type": "DONE"}
        try:
            data = json.loads(json_str)
            return {"type": "DATA", "content": data}
        except json.JSONDecodeError:
            return {"type": "RAW", "content": json_str}
    return {"type": "UNKNOWN"}


def stream_test():
    print("🚀 开始测试 API 流式连通性...\n")
    print(f"📤 请求地址: {API_URL}")
    print(f"📤 发送请求数据: {json.dumps(test_data, indent=2, ensure_ascii=False)}\n")
    print("-" * 50)
    print("⏳ 正在等待流式响应 (Streaming Output):")
    print("-" * 50)

    try:
        # 关键点: 使用 requests 的 stream=True 模式
        response = requests.post(
            url=API_URL,
            json=test_data,
            timeout=300,
            stream=True  # 必须启用流模式
        )

        # 检查状态码
        if response.status_code != 200:
            print(f"❌ 请求失败，状态码: {response.status_code}")
            print(f"响应内容: {response.text}")
            return

        # 逐行读取流数据
        full_content = ""
        for chunk in response.iter_lines(decode_unicode=True, chunk_size=1024):
            # 过滤掉心跳包（空行）
            if chunk:
                parsed = parse_sse_line(chunk)
                if parsed["type"] == "DATA":
                    # 提取文本内容并实时打印
                    content = parsed["content"].get("content", "")
                    # 为了美观，尝试避免重复打印结构化数据
                    if content and content != "None":
                        print(f"{content}", flush=True, end='')
                        full_content += content
                elif parsed["type"] == "DONE":
                    print("\n\n✅ 流式传输结束 [DONE]")
                    break

        print("\n" + "-" * 50)
        print("✅ 测试成功！流式连接正常。")
        print(f"📝 最终聚合文本长度: {len(full_content)} 字符")

    except requests.exceptions.ConnectionError:
        print("❌ 连接失败。请确保 FastAPI 服务已经启动。")
        print("   启动命令: uvicorn app.main:app --reload --host 0.0.0.0 --port 23334")
    except requests.exceptions.Timeout:
        print("⏰ 请求超时。LLM 处理可能较慢，或者网络存在问题。")
    except KeyboardInterrupt:
        print("\n👋 用户中断测试。")
    except Exception as e:
        print(f"🚨 发生未知错误: {e}")
        print(f"详细信息: {sys.exc_info()}")


if __name__ == "__main__":
    stream_test()
