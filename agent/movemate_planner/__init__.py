import json
from functools import partial
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from hermes_cli.config import get_env_value

def error(message):
    return json.dumps({"error": message}, ensure_ascii=False)


def forward(name, params, session_id=None, conversation_id=None, **kwargs):
    # 会话身份取自 Hermes 运行时，工具参数只携带本轮 run_id 和业务参数。
    sid = conversation_id or session_id
    key = get_env_value("MOVEMATE_TOOL_KEY")

    missing = []
    if not sid:
        missing.append("Hermes 会话 ID")
    if not key:
        missing.append("movemate 配置中的 MOVEMATE_TOOL_KEY")
    if missing:
        return error("插件运行时缺少：" + "、".join(missing))

    args = dict(params)
    body = {"run_id": args.pop("run_id", ""), "session_id": sid, "args": args}
    req = Request(
        "http://127.0.0.1:18080/api/internal/planner/" + name,
        method="POST",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-MoveMate-Key": key},
    )
    try:
        with urlopen(req, timeout=6) as res:
            return res.read().decode("utf-8")
    except HTTPError as exc:
        return error(f"业务接口返回 HTTP {exc.code}，请检查工具密钥和会话绑定")
    except (URLError, TimeoutError):
        return error("业务接口未及时返回，请先查询清单或草稿核对写入结果")


def register(ctx):
    run_ref = {"type": "string", "description": "使用本轮系统提示中的 run_id"}
    positive_id = {"type": "integer", "minimum": 1}
    item_fields = {
        "action": {"type": "string", "enum": ["list", "add", "set"]},
        "name": {"type": "string", "maxLength": 80},
        "unit": {"type": "string", "enum": ["箱", "件"]},
        "quantity": {"type": "integer", "minimum": 1, "maximum": 100},
        "item_id": positive_id,
    }
    definitions = [
        ("move_conditions", "查询当前搬家任务的预算、截止时间和资料版本。", {}, []),
        ("move_items", "list 查清单；add 用 name、unit、quantity 增加；"
         "set 用 item_id、quantity 改为指定数量。", item_fields, ["action"]),
        ("move_compare", "按已保存的物品、预算和截止时间比较商家报价。", {}, []),
        ("move_save_draft", "保存可行方案。expected_version 填最近比较返回的 data_version。",
         {"quote_id": positive_id, "expected_version": positive_id},
         ["quote_id", "expected_version"]),
    ]

    for name, description, fields, required in definitions:
        schema = {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {"run_id": run_ref, **fields},
                "required": ["run_id", *required],
                "additionalProperties": False,
            },
        }
        ctx.register_tool(name=name, toolset="movemate_planner",
                          schema=schema, handler=partial(forward, name))
