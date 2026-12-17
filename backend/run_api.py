import asyncio
import json
import logging

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from chat_api import Message
from db import SessionLocal
from models import RunEvent, ToolRun
from moves_api import Database, OwnedMove
from plan_runs import chat_turn, end_run, finish, issue, now

router = APIRouter(prefix="/api/moves")
log = logging.getLogger(__name__)


async def work(message, rid, sid, expires):
    try:
        await chat_turn(message, rid, sid, expires)
    except HTTPException:
        pass  # chat_turn 已保存业务失败原因
    except Exception:
        log.exception("运行 %s 异常", rid)
        await asyncio.to_thread(finish, rid, "failed", "后台运行异常")


@router.post("/{move_id:int}/runs", status_code=202)
async def start_run(
    body: Message, move: OwnedMove, db: Database, background: BackgroundTasks
):
    rid, sid, expires = issue(db, move.id, move.owner_id)
    db.close()
    background.add_task(work, body.message, rid, sid, expires)
    return {"run_id": rid}


@router.get("/{move_id:int}/runs/latest")
def latest(move: OwnedMove, db: Database):
    rid = db.scalar(
        select(RunEvent.run_id)
        .join(ToolRun, ToolRun.id == RunEvent.run_id)
        .where(
            ToolRun.move_id == move.id,
            ToolRun.owner_id == move.owner_id,
            RunEvent.kind == "start",
        )
        .order_by(RunEvent.id.desc())
        .limit(1)
    )
    return {"run_id": rid}


def query_run(rid, mid, uid):
    return select(ToolRun).where(
        ToolRun.id == rid, ToolRun.move_id == mid, ToolRun.owner_id == uid
    )


def batch(rid, mid, uid, after):
    with SessionLocal() as db:
        stmt = query_run(rid, mid, uid)
        run = db.scalar(stmt)
        if run is None:
            raise HTTPException(404, "当前任务没有这次运行")

        if run.status == "active" and now() >= run.expires_at:
            run = db.scalar(
                stmt.with_for_update().execution_options(populate_existing=True)
            )
            if run.status == "active" and now() >= run.expires_at:
                end_run(db, run, "timeout", "超过运行期限，请查看已完成的工具记录")
            db.commit()

        status = run.status
        rows = db.scalars(
            select(RunEvent)
            .where(RunEvent.run_id == rid, RunEvent.id > after)
            .order_by(RunEvent.id)
            .limit(64)
        )
        entries = [
            {"id": e.id, "kind": e.kind, "data": e.data, "at": e.at.isoformat()}
            for e in rows
        ]

        last = None
        if status != "active":
            last = db.scalar(
                select(RunEvent.data)
                .where(RunEvent.run_id == rid, RunEvent.kind == "end")
                .order_by(RunEvent.id.desc())
                .limit(1)
            )
            if last is None:
                last = {
                    "status": status, "error": run.detail, "draft_id": run.draft_id
                }
        return entries, last


def frame(packet, event_id=None):
    prefix = "" if event_id is None else f"id: {event_id}\n"
    return prefix + "data: " + json.dumps(packet, ensure_ascii=False) + "\n\n"


@router.get("/{move_id:int}/runs/{rid}/events")
def events(
    rid: str, move: OwnedMove, db: Database, after: int = Query(0, ge=0)
):
    mid, uid = move.id, move.owner_id
    if db.scalar(query_run(rid, mid, uid)) is None:
        raise HTTPException(404, "当前任务没有这次运行")
    db.close()

    async def stream():
        cursor, idle = after, 0
        while True:
            rows, terminal = await asyncio.to_thread(batch, rid, mid, uid, cursor)
            for row in rows:
                cursor = row["id"]
                yield frame(row, cursor)

            if len(rows) == 64:
                continue
            if terminal is not None:
                yield frame({"kind": "state", "data": terminal})
                return

            idle = 0 if rows else idle + 1
            if idle == 20:
                yield ": heartbeat\n\n"
                idle = 0
            await asyncio.sleep(0.5)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )