"""通过 HTTP 覆盖首次使用、本地生成草稿、权限和 Hermes 运行结果。"""

import json
import os
import warnings

import pytest
from fastapi import HTTPException

import plan_runs
from db import SessionLocal
from main import app


def create_move(api, headers):
    response = api.post("/api/moves", json={"title": "新居"}, headers=headers)
    response.raise_for_status()
    return "/api/moves/" + str(response.json()["id"])


def test_chat_routes(api, accounts):
    with warnings.catch_warnings():
        warnings.filterwarnings("error", message="Duplicate Operation ID.*")
        paths = app.openapi()["paths"]
    assert "post" in paths["/api/chat"]
    message = {"message": "询价"}
    assert api.post("/api/chat", json=message).status_code == 401
    response = api.post("/api/chat", json=message, headers=accounts[0][1])
    assert response.status_code == 503
    assert "HERMES_API_KEY" in response.json()["detail"]


def test_local_plan_and_todos(api, accounts):
    _, auth = accounts[0]
    _, other = accounts[1]
    path = create_move(api, auth)
    recommend = path + "/drafts/recommend"
    missing = api.post(recommend, headers=auth)
    assert missing.status_code == 422
    assert "预算" in missing.json()["detail"]

    api.put(path + "/conditions", headers=auth, json={
        "budget_yuan": 600, "deadline": "2030-01-01T12:00:00+08:00",
    }).raise_for_status()
    api.post(path + "/items", headers=auth, json={
        "name": "书", "unit": "箱", "quantity": 5,
    }).raise_for_status()

    def add(vendor, floor, start="2030-01-01T03:00:00Z"):
        api.post(path + "/quotes", headers=auth, json={
            "vendor": vendor, "base_yuan": 400, "box_yuan": 20, "floor_yuan": floor,
            "start_at": start, "duration_min": 60,
        }).raise_for_status()

    add("不完整", None)
    add("超时", 0, "2030-01-01T03:01:00Z")
    add("超预算", 101)
    assert api.post(recommend, headers=auth).status_code == 422
    add("合适", 100)
    add("首选", 50)
    add("相同价格", 50)

    assert api.post(recommend, headers=other).status_code == 404
    result = api.post(recommend, headers=auth)
    result.raise_for_status()
    quote = result.json()["snapshot"]["quote"]
    assert (quote["vendor"], quote["total_yuan"]) == ("首选", 550)
    did = result.json()["draft_id"]
    assert api.post(recommend, headers=auth).json()["draft_id"] == did
    assert api.get(path + "/todos", headers=auth).json() == []
    api.post(f"{path}/drafts/{did}/confirm", headers=auth).raise_for_status()

    todo, second = api.get(path + "/todos", headers=auth).json()
    assert not todo["done"] and not second["done"]
    url = path + "/todos/" + str(todo["id"])
    assert api.put(url, headers=other, json={"done": True}).status_code == 404
    assert api.put(url, headers=auth, json={"done": "false"}).status_code == 422
    for done in (True, False):
        changed = api.put(url, headers=auth, json={"done": done})
        assert changed.json()["done"] == done
        assert api.get(path + "/todos", headers=auth).json()[0]["done"] == done


@pytest.mark.parametrize("outcome", ["done", "timeout", "failed"])
def test_run_events(api, accounts, monkeypatch, outcome):
    async def fake_hermes(message, sid, system, meter):
        assert sid in system
        if outcome == "timeout":
            raise HTTPException(504, "等待 Hermes 超时")
        if outcome == "failed":
            raise HTTPException(502, "网关出错")
        meter["usage"] = {"total_tokens": 35}
        return "测试回答"

    monkeypatch.setattr(plan_runs, "ask_hermes", fake_hermes)
    _, auth = accounts[0]
    path = create_move(api, auth) + "/runs"
    resp = api.post(path, headers=auth, json={"message": "查询报价"})
    assert resp.status_code == 202
    rid = resp.json()["run_id"]
    assert api.get(path + "/latest", headers=auth).json()["run_id"] == rid
    url = path + "/" + rid + "/events"
    assert api.get(url, headers=accounts[1][1]).status_code == 404

    def events(after=0):
        resp = api.get(url, headers=auth, params={"after": after})
        return [json.loads(line[5:]) for line in resp.text.splitlines()
                if line.startswith("data:")]

    start, end, state = events()
    assert [start["kind"], end["kind"], state["kind"]] == ["start", "end", "state"]
    assert end["data"] == state["data"]
    assert state["data"]["status"] == outcome
    if outcome == "done":
        assert state["data"]["usage"]["total_tokens"] == 35
    assert events(start["id"]) == [end, state]
    assert events(end["id"]) == [state]


def test_tool_no_op_and_idempotency(api, accounts):
    uid, auth = accounts[0]
    path = create_move(api, auth)
    with SessionLocal() as db:
        rid, sid, _ = plan_runs.issue(db, int(path.split("/")[-1]), uid)

    def inventory(**args):
        result = api.post("/api/internal/planner/move_items",
                          headers={"X-MoveMate-Key": os.environ["MOVEMATE_TOOL_KEY"]},
                          json={"run_id": rid, "session_id": sid, "args": args})
        result.raise_for_status()
        return result.json()

    addition = dict(action="add", name="纸箱", unit="箱", quantity=3)
    item = inventory(**addition)
    assert inventory(**addition) == item
    no_op = inventory(action="set", item_id=item["item"]["id"], quantity=3)
    assert no_op == item
    assert inventory(action="list")["items"] == [item["item"]]
