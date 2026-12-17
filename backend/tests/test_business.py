import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier

import pytest
from sqlalchemy import select

from db import SessionLocal
from models import AgentSession, Confirmation, Item, Move, Quote, Todo, ToolRun
from plan_runs import issue
from plan_service import DraftChoice, save_draft

DAY = "2030-12-05"
DEADLINE = DAY + "T12:00:00+08:00"


def seed(owner, boxes=6):
    """每组测试创建一项独立任务、一份可行报价和一份待确认草稿。"""
    with SessionLocal.begin() as db:
        move = Move(
            owner_id=owner, title="D9测试", budget_yuan=10000,
            deadline=datetime.fromisoformat(DEADLINE),
        )
        db.add(move)
        db.flush()

        item = Item(move_id=move.id, name="纸箱", unit="箱", quantity=boxes)
        quote = Quote(
            move_id=move.id, vendor="A", base_yuan=400, box_yuan=30,
            floor_yuan=80,
            start_at=datetime.fromisoformat(DAY + "T09:00:00+08:00"),
            duration_min=120,
        )
        db.add_all([item, quote, AgentSession(move_id=move.id)])
        db.flush()

        draft = save_draft(
            db, move,
            DraftChoice(quote_id=quote.id, expected_version=move.data_version),
        )
        return move.id, item.id, quote.id, draft["draft_id"]


def final_state(draft_id):
    """重新开数据库会话，读取请求完成后真正保存的结果。"""
    with SessionLocal() as db:
        ids = db.scalars(select(Confirmation.id).where(
            Confirmation.draft_id == draft_id
        )).all()
        codes = db.scalars(
            select(Todo.code)
            .join(Confirmation)
            .where(Confirmation.draft_id == draft_id)
            .order_by(Todo.code)
        ).all()
        return ids, codes


def offer(floor=80, hour=9):
    return {
        "vendor": "A", "base_yuan": 400, "box_yuan": 30,
        "floor_yuan": floor,
        "start_at": f"{DAY}T{hour:02d}:00:00+08:00",
        "duration_min": 120,
    }


@pytest.mark.parametrize("floor,budget,hour,total,left,bs,ts", [
    (None, 700, 9, None, None, "unknown", "on_time"),
    (80, 650, 9, 660, -10, "over", "on_time"),
    (80, 700, 11, 660, 40, "within", "late"),
    (0, 580, 10, 580, 0, "within", "on_time"),
])
def test_quote(api, accounts, floor, budget, hour, total, left, bs, ts):
    uid, auth = accounts[0]
    mid, _, qid, _ = seed(uid)
    url = f"/api/moves/{mid}/quotes"

    api.put(f"{url}/{qid}", headers=auth, json=offer(floor, hour)).raise_for_status()
    response = api.post(url + "/compare", headers=auth, json={
        "boxes": 6, "budget_yuan": budget, "deadline": DEADLINE,
    })
    response.raise_for_status()
    row, = response.json()

    assert (
        row["total_yuan"], row["budget_left_yuan"],
        row["budget_status"], row["time_status"],
    ) == (total, left, bs, ts)
    assert row["missing_fields"] == (["floor_yuan"] if floor is None else [])
    assert row["known_yuan"] == (580 if total is None else total)


def test_owner(api, accounts):
    uid, auth = accounts[0]
    mid, _, _, did = seed(uid)
    other, _, _, _ = seed(uid)

    path = f"/api/moves/{mid}/drafts/{did}/confirm"
    assert api.post(path, headers=accounts[1][1]).status_code == 404
    assert api.post(
        f"/api/moves/{other}/drafts/{did}/confirm", headers=auth
    ).status_code == 404
    assert final_state(did) == ([], [])


def test_session(api, accounts):
    uid, _ = accounts[0]
    mid, iid, _, _ = seed(uid)
    other, _, _, _ = seed(uid)

    with SessionLocal() as db:
        rid, sid, _ = issue(db, mid, uid)
        wrong_sid = db.get(AgentSession, other).hermes_id

    headers = {"X-MoveMate-Key": os.environ["MOVEMATE_TOOL_KEY"]}
    url = "/api/internal/planner/move_items"
    args = {"action": "set", "item_id": iid, "quantity": 8}

    response = api.post(url, headers=headers, json={
        "run_id": rid, "session_id": wrong_sid, "args": args,
    })
    assert response.status_code == 403

    with SessionLocal() as db:
        assert db.get(ToolRun, rid).calls == 0
        assert db.get(Item, iid).quantity == 6

    good = api.post(url, headers=headers, json={
        "run_id": rid, "session_id": sid, "args": {"action": "list"},
    })
    assert good.status_code == 200
    assert good.json()["items"][0]["id"] == iid


@pytest.mark.parametrize("n", range(50))
def test_stale(api, accounts, n):
    uid, auth = accounts[0]
    mid, iid, qid, did = seed(uid, n + 1)
    url = f"/api/moves/{mid}"

    if n % 3 == 0:
        change = api.put(f"{url}/items/{iid}", headers=auth, json={
            "name": "纸箱", "unit": "箱", "quantity": n + 2,
        })
    elif n % 3 == 1:
        change = api.put(f"{url}/quotes/{qid}", headers=auth, json=offer(81))
    else:
        change = api.put(url + "/conditions", headers=auth, json={
            "budget_yuan": 9999, "deadline": DEADLINE,
        })
    change.raise_for_status()

    response = api.post(f"{url}/drafts/{did}/confirm", headers=auth)
    assert response.status_code == 409
    assert final_state(did) == ([], [])


@pytest.mark.parametrize("n", range(50))
def test_repeat(api, accounts, n):
    uid, auth = accounts[0]
    mid, _, _, did = seed(uid, n + 1)
    path = f"/api/moves/{mid}/drafts/{did}/confirm"
    gate = Barrier(2) if n >= 25 else None

    def send(_):
        if gate is not None:
            gate.wait(timeout=10)
        response = api.post(path, headers=auth)
        response.raise_for_status()
        return response.json()

    if gate is None:
        a, b = send(0), send(1)
    else:
        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = pool.map(send, range(2))

    assert sorted([a["replayed"], b["replayed"]]) == [False, True]
    assert a["confirmation_id"] == b["confirmation_id"]
    assert final_state(did) == ([a["confirmation_id"]], ["contact", "pack"])


def test_compare_reads_current_data(api, accounts):
    uid, auth = accounts[0]
    mid, iid, qid, _ = seed(uid)
    path = f"/api/moves/{mid}"

    with SessionLocal() as db:
        rid, sid, _ = issue(db, mid, uid)

    def read_quote():
        response = api.post(
            "/api/internal/planner/move_compare",
            headers={"X-MoveMate-Key": os.environ["MOVEMATE_TOOL_KEY"]},
            json={"run_id": rid, "session_id": sid, "args": {}},
        )
        response.raise_for_status()
        data = response.json()
        quote, = data["quotes"]
        return data["data_version"], data["boxes"], quote["total_yuan"]

    # 第一次：400 元起步费 + 6 × 30 元纸箱费 + 80 元楼层费。
    v1, boxes, total = read_quote()
    assert (boxes, total) == (6, 660)

    # 同一次运行期间，把物品从 6 箱改成 7 箱。
    response = api.put(
        f"{path}/items/{iid}",
        headers=auth,
        json={"name": "纸箱", "unit": "箱", "quantity": 7},
    )
    response.raise_for_status()
    v2, boxes, total = read_quote()
    assert v2 > v1
    assert (boxes, total) == (7, 690)

    # 仍然使用同一个 run_id，把楼层费由 80 元改为 100 元。
    response = api.put(
        f"{path}/quotes/{qid}",
        headers=auth,
        json=offer(100),
    )
    response.raise_for_status()
    v3, boxes, total = read_quote()
    assert v3 > v2
    assert (boxes, total) == (7, 710)
