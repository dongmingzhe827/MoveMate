import json
from urllib.error import URLError
from urllib.request import urlopen


def handle_quote(params, **kwargs):
    boxes = params.get("boxes")
    if type(boxes) is not int or not 1 <= boxes <= 100:
        return json.dumps({"error": "纸箱数量必须是 1～100 的整数"}, ensure_ascii=False)

    url = f"http://127.0.0.1:18080/api/quote?boxes={boxes}&source=hermes"
    try:
        with urlopen(url, timeout=5) as response:
            return response.read().decode("utf-8")
    except (URLError, TimeoutError):
        return json.dumps({"error": "报价服务暂不可用"}, ensure_ascii=False)


def register(ctx):
    schema = {
        "name": "movemate_quote",
        "description": "根据用户提供的纸箱数量，从 MoveMate 查询搬家费用明细。",
        "parameters": {
            "type": "object",
            "properties": {
                "boxes": {"type": "integer", "minimum": 1, "maximum": 100}
            },
            "required": ["boxes"],
        },
    }
    ctx.register_tool(
        name="movemate_quote",
        toolset="movemate",
        schema=schema,
        handler=handle_quote,
    )