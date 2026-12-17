"""验证 Hermes 插件注册、会话绑定和业务转发，无需外部模型。"""

import importlib.util
import io
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from urllib.parse import urlsplit

from db import SessionLocal
from plan_runs import issue


def plugin(folder):
    spec = importlib.util.spec_from_file_location(folder.name, folder / "__init__.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_hermes_plugins(api, accounts, monkeypatch):
    agent = Path(__file__).resolve().parents[2] / "agent"
    quote = plugin(agent)
    # 在隔离配置中加载插件，禁止读取本机 Hermes 配置。
    config = SimpleNamespace(get_env_value=os.getenv)
    monkeypatch.setitem(sys.modules, "hermes_cli.config", config)
    planner = plugin(agent / "movemate_planner")
    tools = {}

    def register_tool(name, toolset, schema, handler):
        assert schema["name"] == name
        assert name not in tools
        tools[name] = handler

    ctx = SimpleNamespace(register_tool=register_tool)
    quote.register(ctx)
    planner.register(ctx)
    assert set(tools) == {
        "movemate_quote", "move_conditions", "move_items", "move_compare", "move_save_draft",
    }

    def local_request(req, timeout):
        if isinstance(req, str):
            url = urlsplit(req)
            response = api.get(url.path + "?" + url.query)
        else:
            url = urlsplit(req.full_url)
            response = api.post(url.path, headers=dict(req.header_items()), content=req.data)
        assert url.netloc == "127.0.0.1:18080"
        response.raise_for_status()
        return io.BytesIO(response.content)

    monkeypatch.setattr(quote, "urlopen", local_request)
    monkeypatch.setattr(planner, "urlopen", local_request)
    assert json.loads(tools["movemate_quote"]({"boxes": 2}))["total"] == 500
    assert "error" in json.loads(tools["movemate_quote"]({"boxes": True}))

    uid, auth = accounts[0]
    mid = api.post("/api/moves", headers=auth, json={"title": "测试"}).json()["id"]
    path = f"/api/moves/{mid}"
    api.put(path + "/conditions", headers=auth, json={
        "budget_yuan": 450, "deadline": "2030-01-01T12:00:00+08:00",
    }).raise_for_status()
    api.post(path + "/quotes", headers=auth, json={
        "vendor": "商家", "base_yuan": 400, "box_yuan": 20, "floor_yuan": 10,
        "start_at": "2030-01-01T03:00:00Z", "duration_min": 60,
    }).raise_for_status()
    with SessionLocal() as db:
        rid, sid, _ = issue(db, mid, uid)

    assert "error" in json.loads(tools["move_conditions"]({"run_id": rid}))

    def run(tool_name, **args):
        return json.loads(tools[tool_name]({"run_id": rid, **args}, session_id=sid))

    assert run("move_conditions")["budget_yuan"] == 450
    assert run("move_compare")["missing_fields"] == ["boxes"]
    run("move_items", action="add", name="书", unit="箱", quantity=2)
    offers = run("move_compare")
    chosen, = offers["quotes"]
    assert chosen["total_yuan"] == 450
    saved = run("move_save_draft", quote_id=chosen["quote_id"],
                expected_version=offers["data_version"])
    draft, = api.get(path + "/drafts", headers=auth).json()
    assert draft["id"] == saved["draft_id"]
    assert draft["confirmation_id"] is None
