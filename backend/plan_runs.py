import asyncio
import logging
import os
import secrets
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from time import perf_counter
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from chat_api import ask_hermes
from db import SessionLocal, get_db
from models import AgentSession, RunEvent, ToolRun
from plan_service import (
    DraftChoice, Empty, ItemAction, compare, conditions,
    inventory, locked_move, save_draft,
)

router = APIRouter()
MAX_CALLS = 10
RUN_SECONDS = 90

ARG_MODELS = {
    "move_conditions": Empty,
    "move_items": ItemAction,
    "move_compare": Empty,
    "move_save_draft": DraftChoice,
}
STATUS_CODE = {"invalid": 422, "limit": 429, "timeout": 504, "failed": 502}


def now():
    return datetime.now(timezone.utc)


def event(db, run, kind, **data):
    db.add(RunEvent(
        run_id=run.id,
        kind=kind,
        data=jsonable_encoder(data),
    ))


def issue(db, move_id, owner_id):
    locked_move(db, move_id, owner_id)

    active = db.scalar(select(ToolRun.id).where(
        ToolRun.move_id == move_id,
        ToolRun.status == "active",
        ToolRun.expires_at > now(),
    ).limit(1))
    if active:
        raise HTTPException(409, "请等待当前任务上一条消息处理完毕")

    session = db.get(AgentSession, move_id)
    if session is None:
        raise HTTPException(409, "当前搬家任务缺少 Agent 会话")

    run = ToolRun(
        id=str(uuid4()),
        move_id=move_id,
        owner_id=owner_id,
        session_id=session.hermes_id,
        expires_at=now() + timedelta(seconds=RUN_SECONDS),
    )
    db.add(run)
    db.flush()
    event(db, run, "start", move_id=move_id, session_id=run.session_id)
    db.commit()
    return run.id, run.session_id, run.expires_at


class ToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=1, max_length=50)
    session_id: str = Field(min_length=1, max_length=150)
    args: dict


def end_run(db, run, status, detail="", answer=None, meter=None):
    if run.status == "active":
        run.status = status
        run.detail = detail

        history = list(db.scalars(select(RunEvent).where(
            RunEvent.run_id == run.id
        ).order_by(RunEvent.id)))

        # 如果一次工具调用只写了开始事件，给它补一条终止原因。
        pending = {}
        for e in history:
            if e.kind == "tool.start":
                pending[e.data["call"]] = e
            elif e.kind in {"tool.ok", "tool.error"}:
                pending.pop(e.data["call"], None)

        for number, e in pending.items():
            event(
                db, run, "tool.error",
                tool=e.data["tool"],
                call=number,
                error=detail or "运行结束时这次调用尚未完成",
                elapsed_ms=round((now() - e.at).total_seconds() * 1000),
            )

        elapsed = (
            round((now() - history[0].at).total_seconds() * 1000)
            if history else None
        )
        event(
            db, run, "end",
            status=status,
            error=detail,
            answer=answer,
            elapsed_ms=elapsed,
            draft_id=run.draft_id,
            usage=(meter or {}).get("usage"),
            response_model=(meter or {}).get("response_model"),
        )

    return {"status": run.status, "error": run.detail}


@router.post("/api/internal/planner/{name}", include_in_schema=False)
def handle_tool(
    name: str,
    call: ToolCall,
    db: Session = Depends(get_db),
    x_movemate_key: str = Header(default=""),
):
    key = os.getenv("MOVEMATE_TOOL_KEY", "")
    if not key or not secrets.compare_digest(key.encode(), x_movemate_key.encode()):
        raise HTTPException(403, "工具服务身份校验失败")

    stmt = (
        select(ToolRun)
        .where(ToolRun.id == call.run_id, ToolRun.session_id == call.session_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    clock = perf_counter()

    # 第一段事务提交后，网页就能读到“开始执行工具”。
    with db.begin():
        run = db.scalar(stmt)
        if run is None:
            raise HTTPException(403, "运行与会话不匹配")
        if run.status != "active":
            return {"status": run.status, "error": "本轮已结束"}
        if now() >= run.expires_at:
            return end_run(db, run, "timeout", "本轮已超时")
        if run.calls >= MAX_CALLS:
            return end_run(db, run, "limit", f"最多调用 {MAX_CALLS} 次业务工具")
        if name not in ARG_MODELS:
            return end_run(db, run, "invalid", "未知工具")

        run.calls += 1
        number = run.calls
        args_for_log = {
            k: v for k, v in call.args.items()
            if k in ARG_MODELS[name].model_fields
        }
        event(db, run, "tool.start", tool=name, call=number, args=args_for_log)

    # 第二段事务执行实际业务，并把结果与业务写入一起提交。
    with db.begin():
        run = db.scalar(stmt)
        if run.status != "active":
            return {"status": run.status, "error": "本轮已结束"}

        try:
            with db.begin_nested():
                if now() >= run.expires_at:
                    raise TimeoutError("运行已超时")

                postgres = db.get_bind().dialect.name == "postgresql"
                if postgres:
                    db.execute(text("SET LOCAL lock_timeout = '2s'"))
                    db.execute(text("SET LOCAL statement_timeout = '4s'"))

                args = ARG_MODELS[name].model_validate(call.args)
                move = locked_move(db, run.move_id, run.owner_id)

                if name == "move_conditions":
                    result = conditions(move)
                elif name == "move_items":
                    result = inventory(db, move, args, run)
                elif name == "move_compare":
                    if os.environ.pop("MOVEMATE_QUOTE_TIMEOUT_ONCE", "") == "1":
                        if not postgres:
                            raise TimeoutError("数据库操作超时")
                        db.execute(text("SET LOCAL statement_timeout = '150ms'"))
                        db.execute(text("SELECT pg_sleep(0.5)"))
                    result = compare(db, move)
                else:
                    result = save_draft(db, move, args)
                    if "draft_id" in result:
                        run.draft_id = result["draft_id"]

                db.flush()
                if now() >= run.expires_at:
                    raise TimeoutError("运行已超时")

        except Exception as exc:
            status = "invalid"
            if isinstance(exc, DBAPIError):
                timed_out = getattr(exc.orig, "sqlstate", "") in {"57014", "55P03"}
                status = "timeout" if timed_out else "failed"
                reason = "数据库操作超时" if timed_out else "数据库操作失败"
            elif isinstance(exc, TimeoutError):
                status, reason = "timeout", str(exc)
            elif isinstance(exc, HTTPException):
                reason = str(exc.detail)
            elif isinstance(exc, ValidationError):
                reason = exc.errors(include_input=False)[0]["msg"]
            else:
                status, reason = "failed", "业务工具内部异常"
                logging.exception("run=%s tool=%s", run.id, name)

            title = "查询报价失败" if name == "move_compare" else "工具执行失败"
            detail = f"{title}：{reason}"
            event(
                db, run, "tool.error",
                tool=name, call=number, error=detail,
                elapsed_ms=round((perf_counter() - clock) * 1000),
            )
            return end_run(db, run, status, detail)

        event(
            db, run, "tool.ok",
            tool=name, call=number, result=result,
            elapsed_ms=round((perf_counter() - clock) * 1000),
        )
        print(f"run={run.id} tool={name} calls={number}", flush=True)
        return result


def read_status(run_id):
    with SessionLocal() as db:
        return db.execute(select(ToolRun.status, ToolRun.detail).where(
            ToolRun.id == run_id
        )).one()


def finish(run_id, status, message="", answer=None, meter=None):
    with SessionLocal.begin() as db:
        run = db.scalar(select(ToolRun).where(
            ToolRun.id == run_id
        ).with_for_update())

        if now() >= run.expires_at and run.status == "active":
            end_run(db, run, "timeout", "本轮执行超过期限", meter=meter)
        else:
            end_run(db, run, status, message, answer, meter)
        return run.status, run.detail


SYSTEM = """当前运行ID：run_id={run_id}
当前会话ID：session_id={session_id}
调用业务工具必须使用本轮真实运行标识，不得猜测或复用历史ID。
身份校验或会话绑定失败时，停止重试。

用户只询问报价、已知费用、预算差额或能否按时完成时，先调用 move_compare。
根据它返回的 boxes、missing_fields 和 quotes 回答。
顶层 missing_fields 表示整个任务缺少的资料；每份报价里的 missing_fields 表示该商户缺报的项目。
需要查看具体物品名称、单位或某条物品记录时，再调用 move_items，action=list。
需要预算原值或截止时间原值，而本次比较结果没有提供时，再调用 move_conditions。
用户只要求查询时，允许读取资料，不得增加物品、修改物品或保存草稿。
物品、报价或搬家条件发生变化后，重新调用 move_compare。
所有时间向用户按北京时间表述。"""


async def chat_turn(message, run_id, session_id, expires):
    meter = {}
    task = asyncio.create_task(
        ask_hermes(
            message,
            session_id,
            SYSTEM.format(run_id=run_id, session_id=session_id),
            meter=meter,
        )
    )
    try:
        async with asyncio.timeout(max(0, (expires - now()).total_seconds())):
            while True:
                done, _ = await asyncio.wait({task}, timeout=0.5)
                status, detail = await asyncio.to_thread(read_status, run_id)
                if status != "active":
                    raise HTTPException(
                        STATUS_CODE.get(status, 409), detail or "本轮已结束"
                    )
                if done:
                    answer = task.result()
                    status, detail = await asyncio.to_thread(
                        finish, run_id, "done", "", answer, meter
                    )
                    if status != "done":
                        raise HTTPException(STATUS_CODE.get(status, 409), detail)
                    return {"answer": answer, "run_id": run_id}

    except TimeoutError:
        status, detail = await asyncio.to_thread(
            finish, run_id, "timeout", "等待回答超时", meter=meter
        )
        raise HTTPException(STATUS_CODE.get(status, 504), detail or "等待回答超时")
    except HTTPException as exc:
        status = "timeout" if exc.status_code == 504 else "failed"
        await asyncio.to_thread(finish, run_id, status, str(exc.detail), meter=meter)
        raise
    except Exception:
        await asyncio.to_thread(finish, run_id, "failed", "运行内部异常", meter=meter)
        raise
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await task
        await asyncio.to_thread(finish, run_id, "cancelled", "本轮已结束", meter=meter)
