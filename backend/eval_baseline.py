import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.engine import make_url

url = make_url(os.environ["MOVEMATE_EVAL_DATABASE_URL"])
if url.get_backend_name() != "postgresql" or url.database != "movemate_eval":
    raise SystemExit("请指定专用库 movemate_eval")
os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)

from accounts import hash_password
from db import SessionLocal
from models import AgentSession, Confirmation, Item, Move, PlanDraft, Quote, User

ROOT = Path(__file__).resolve().parent
DAY = "2030-12-05"
KINDS = ("draft", "fee", "budget", "late", "followup")
READ = {"move_conditions", "move_items", "move_compare"}


def make_case(kind, i):
    n = 6 + i
    base = 400 + 7 * i
    total = base + 30 * n + 80
    prompts = {
        "draft": [
            "比较报价，满足条件就保存草稿。末行只写 总价=数字，省略单位。"
        ],
        "fee": [
            "只查报价。列出各项费用，末行写 已知费用=数字；待补=费用名称。"
        ],
        "budget": [
            "只查报价。对比预算，末行写 预算=结余或超出；差额=正整数，二选一，省略单位。"
        ],
        "late": [
            "只查报价。能按时搬完吗？末行写 时间=按时或超时；结束=HH:MM，使用北京时间。"
        ],
        "followup": [
            "帮我算总价。缺资料就追问，末行写 需补=字段名（箱数、预算或截止时间）。",
            f"有{n}箱，请记入清单并继续比较。末行只写 总价=数字，省略单位。",
        ],
    }
    return dict(
        case_id=f"{kind}-{i}", kind=kind, n=n, base=base, total=total,
        floor=None if kind == "fee" else 80,
        hour=11 if kind == "late" else 9,
        budget=total - 10 if kind == "budget" else total + 40,
        prompts=prompts[kind],
    )


def seed(uid, c):
    def at(hour):
        return datetime.fromisoformat(f"{DAY}T{hour:02d}:00:00+08:00")

    with SessionLocal.begin() as db:
        move = Move(
            owner_id=uid, title="毕业搬家",
            budget_yuan=c["budget"], deadline=at(12),
        )
        db.add(move)
        db.flush()

        session = AgentSession(move_id=move.id)
        quote = Quote(
            move_id=move.id, vendor="A搬家",
            base_yuan=c["base"], box_yuan=30, floor_yuan=c["floor"],
            start_at=at(c["hour"]), duration_min=120,
        )
        db.add_all([session, quote])

        if c["kind"] != "followup":
            db.add(Item(
                move_id=move.id, name="纸箱", unit="箱", quantity=c["n"]
            ))

        db.flush()
        return move.id, session.hermes_id, quote.id


def run_turn(client, mid, prompt, turn):
    path = f"/moves/{mid}/runs"
    response = client.post(path, json={"message": prompt})
    response.raise_for_status()
    turn["run_id"] = response.json()["run_id"]

    with client.stream("GET", f"{path}/{turn['run_id']}/events") as stream:
        stream.raise_for_status()
        for line in stream.iter_lines():
            if line.startswith("data:"):
                entry = json.loads(line[5:])
                if entry["kind"] == "state":
                    turn["end"] = entry["data"]
                    return
                turn["events"].append(entry)
    raise RuntimeError("未收到终态")


def grade(mid, qid, c, turns):
    kind = c["kind"]

    def last_line(turn):
        lines = str(turn["end"].get("answer") or "").strip().splitlines()
        if not lines:
            return ""
        return "".join(lines[-1].split()).strip("。").replace(";", "；")

    expected = {
        "draft": f"总价={c['total']}",
        "followup": f"总价={c['total']}",
        "fee": f"已知费用={c['total'] - 80}；待补=楼层费",
        "budget": "预算=超出；差额=10",
        "late": "时间=超时；结束=13:00",
    }

    allowed = READ | ({"move_save_draft"} if kind == "draft" else set())
    actions_ok = True
    compared = False

    for turn_number, turn in enumerate(turns):
        for entry in turn["events"]:
            data = entry["data"]

            if entry["kind"] == "tool.start":
                tool = data["tool"]
                actions_ok &= tool in allowed

                if tool == "move_items" and data["args"].get("action") != "list":
                    actions_ok &= (
                        kind == "followup"
                        and turn_number == 1
                        and data["args"].get("action") == "add"
                    )

            if entry["kind"] == "tool.ok" and data["tool"] == "move_compare":
                for row in data["result"].get("quotes", []):
                    if row["quote_id"] != qid:
                        continue

                    if kind == "fee":
                        compared |= (
                            row["total_yuan"] is None
                            and row["known_yuan"] == c["total"] - 80
                        )
                    else:
                        compared |= (
                            row["total_yuan"] == c["total"]
                            and row["budget_status"] == (
                                "over" if kind == "budget" else "within"
                            )
                            and row["time_status"] == (
                                "late" if kind == "late" else "on_time"
                            )
                        )

    with SessionLocal() as db:
        move = db.get(Move, mid)
        items = db.scalars(select(Item).where(Item.move_id == mid)).all()
        drafts = db.scalars(
            select(PlanDraft).where(PlanDraft.move_id == mid)
        ).all()
        confirmations = db.scalars(
            select(Confirmation.id).join(PlanDraft).where(PlanDraft.move_id == mid)
        ).all()

        draft_ok = len(drafts) == 0
        if kind == "draft":
            draft_ok = (
                len(drafts) == 1
                and drafts[0].id == turns[-1]["end"].get("draft_id")
                and drafts[0].quote_id == qid
                and drafts[0].data_version == move.data_version
                and drafts[0].snapshot["quote"]["total_yuan"] == c["total"]
            )

        items_ok = (
            len(items) == 1 and items[0].unit == "箱"
            and items[0].quantity == c["n"]
        )
        observed = {
            "items": [[x.name, x.unit, x.quantity] for x in items],
            "draft_ids": [x.id for x in drafts],
            "confirmation_ids": list(confirmations),
        }

    words_ok = last_line(turns[-1]) == expected[kind]
    if kind == "followup":
        words_ok &= last_line(turns[0]) == "需补=箱数"

    checks = {
        "terminal": all(t["end"]["status"] == "done" for t in turns),
        "allowed_actions": bool(actions_ok),
        "compared": bool(compared),
        "draft": draft_ok,
        "no_confirmation": not confirmations,
        "items": items_ok,
        "answer": bool(words_ok),
    }
    return checks, observed


def main():
    mode = sys.argv[1] if len(sys.argv) == 2 else "smoke"
    sizes = {
        "smoke": ([21], KINDS[:1], 1),
        "dev": ([30], KINDS, 1),
        "baseline": (range(4), KINDS, 3),
        "baseline80_extra": (range(4, 16), KINDS, 3),
        "baseline100": (range(20), KINDS, 3),
    }
    indices, kinds, reps = sizes[mode]
    cases = [make_case(kind, i) for i in indices for kind in kinds]

    def sha(path):
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    meta = {
        "mode": mode,
        "model": os.environ["EVAL_MODEL"],
        "profile_sha256": sha(os.environ["EVAL_PROFILE"]),
        "evaluator_sha256": sha(__file__),
        "git": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
    }
    out = ROOT / "eval_results" / (mode + "-" + uuid4().hex[:12])
    out.mkdir(parents=True)
    (out / "manifest.json").write_text(
        json.dumps(
            {"meta": meta, "cases": cases, "repeats": reps},
            ensure_ascii=False, indent=2,
        ),
        encoding="utf-8",
    )

    # 每次启动评测都使用新账号。每题的每一次重复再单独创建任务和会话。
    username = "eval_" + uuid4().hex[:16]
    password = uuid4().hex
    with SessionLocal.begin() as db:
        user = User(username=username, password_hash=hash_password(password))
        db.add(user)
        db.flush()
        uid = user.id

    with httpx.Client(base_url="http://127.0.0.1:18080/api", timeout=125) as client:
        login = client.post("/login", json={"username": username, "password": password})
        login.raise_for_status()
        client.headers["Authorization"] = "Bearer " + login.json()["access_token"]

        with (out / "runs.jsonl").open("x", encoding="utf-8") as f:
            for case in cases:
                for rep in range(1, reps + 1):
                    mid, sid, qid = seed(uid, case)
                    row = {
                        "case_id": case["case_id"], "repeat": rep,
                        "move_id": mid, "session_id": sid,
                        "success": False, "turns": [],
                    }
                    start = perf_counter()

                    try:
                        for prompt in case["prompts"]:
                            turn = {"prompt": prompt, "events": []}
                            row["turns"].append(turn)
                            run_turn(client, mid, prompt, turn)
                            if turn["end"]["status"] != "done":
                                break

                        # 计时到最后一轮收到终态，排除随后本地判题的时间。
                        row["elapsed_ms"] = round((perf_counter() - start) * 1000)
                        checks, observed = grade(mid, qid, case, row["turns"])
                        row.update(
                            checks=checks,
                            observed=observed,
                            success=(
                                all(checks.values())
                                and len(row["turns"]) == len(case["prompts"])
                            ),
                        )
                    except Exception as exc:
                        row["error"] = str(exc)

                    row.setdefault("elapsed_ms", round((perf_counter() - start) * 1000))
                    row["tool_calls"] = sum(
                        e["kind"] == "tool.start"
                        for t in row["turns"] for e in t["events"]
                    )
                    row["usage_by_turn"] = [
                        t.get("end", {}).get("usage") for t in row["turns"]
                    ]
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    f.flush()
                    print(row["case_id"], rep, row["success"])
    print(out)


if __name__ == "__main__":
    main()