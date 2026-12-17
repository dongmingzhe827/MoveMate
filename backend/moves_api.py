from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from accounts import current_user
from chat_api import Message
from db import SessionLocal, get_db
from models import AgentSession, Confirmation, Item, Move, PlanDraft, Quote, Todo, ToolRun, User
from plan_runs import chat_turn, issue
from plan_service import (
    DraftChoice, assess, compare, conditions, item_dict, locked_move, save_draft,
)

router = APIRouter(prefix="/api/moves")
Database = Annotated[Session, Depends(get_db)]
SignedIn = Annotated[User, Depends(current_user)]

class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class MoveInput(Input):
    title: str = Field(min_length=1, max_length=100)


class ItemInput(Input):
    name: str = Field(min_length=1, max_length=80)
    quantity: int = Field(strict=True, ge=1, le=100)
    unit: Literal["箱", "件"] | None = None


class TodoInput(Input):
    done: bool = Field(strict=True)


class ConditionsInput(Input):
    budget_yuan: int = Field(strict=True, ge=0, le=1_000_000)
    deadline: AwareDatetime


class QuoteInput(Input):
    vendor: str = Field(min_length=1, max_length=80)
    base_yuan: int = Field(strict=True, ge=0, le=1_000_000)
    box_yuan: int = Field(strict=True, ge=0, le=1_000_000)
    floor_yuan: int | None = Field(default=None, strict=True, ge=0, le=1_000_000)
    start_at: AwareDatetime | None = None
    duration_min: int | None = Field(default=None, strict=True, ge=1, le=10080)


class CompareInput(Input):
    boxes: int = Field(strict=True, ge=1, le=100)
    budget_yuan: int = Field(strict=True, ge=0, le=1_000_000)
    deadline: AwareDatetime


def owned_move(move_id: int, user: SignedIn, db: Database) -> Move:
    move = db.scalar(select(Move).where(Move.id == move_id, Move.owner_id == user.id))
    if move is None:
        raise HTTPException(404, "搬家任务不存在")
    return move


def writable_move(move_id: int, user: SignedIn, db: Database):
    return locked_move(db, move_id, user.id)

OwnedMove = Annotated[Move, Depends(owned_move)]
WritableMove = Annotated[Move, Depends(writable_move)]

def find_item(db, move, item_id):
    row = db.scalar(select(Item).where(Item.move_id == move.id, Item.id == item_id))
    if row is None:
        raise HTTPException(404, "当前任务中没有这件物品")
    return row

def item_data(row: Item) -> dict:
    return item_dict(row)


def quote_data(row: Quote) -> dict:
    return {
        "id": row.id,
        "vendor": row.vendor,
        "base_yuan": row.base_yuan,
        "box_yuan": row.box_yuan,
        "floor_yuan": row.floor_yuan,
        "start_at": row.start_at,
        "duration_min": row.duration_min,
    }

def read_quotes(db, move):
    return db.scalars(select(Quote).where(Quote.move_id == move.id).order_by(Quote.id))


@router.get("")
def list_moves(user: SignedIn, db: Database):
    rows = db.scalars(select(Move).where(Move.owner_id == user.id).order_by(Move.id))
    return [{"id": row.id, "title": row.title} for row in rows]


@router.post("", status_code=201)
def create_move(body: MoveInput, user: SignedIn, db: Database):
    move = Move(owner_id=user.id, title=body.title)
    db.add(move)
    db.flush()
    db.add(AgentSession(move_id=move.id))
    db.commit()
    return {"id": move.id, "title": move.title}


@router.get("/{move_id:int}")
def get_move(move: OwnedMove):
    return {"id": move.id, "title": move.title}


@router.get("/{move_id:int}/items")
def list_items(move: OwnedMove, db: Database):
    rows = db.scalars(select(Item).where(Item.move_id == move.id).order_by(Item.id))
    return [item_data(row) for row in rows]


@router.post("/{move_id:int}/items", status_code=201)
def create_item(body: ItemInput, move: WritableMove, db: Database):
    row = Item(
        move_id=move.id,
        name=body.name,
        quantity=body.quantity,
        unit=body.unit or "件",
    )
    db.add(row)
    move.data_version += 1
    db.commit()
    return item_data(row)


def owned_item(move: OwnedMove, item_id: int, db: Database) -> Item:
    row = db.scalar(select(Item).where(Item.id == item_id, Item.move_id == move.id))
    if row is None:
        raise HTTPException(404, "任务里没有这件物品")
    return row


@router.put("/{move_id:int}/items/{item_id:int}")
def update_item(item_id: int, body: ItemInput, move: WritableMove, db: Database):
    row = find_item(db, move, item_id)
    row.name = body.name
    row.quantity = body.quantity

    if body.unit is not None:
        row.unit = body.unit

    if db.is_modified(row):
        move.data_version += 1

    db.commit()
    return item_data(row)

@router.delete("/{move_id:int}/items/{item_id:int}", status_code=204)
def delete_item(item_id: int, move: WritableMove, db: Database):
    row = find_item(db, move, item_id)
    db.delete(row)
    move.data_version += 1
    db.commit()
    return Response(status_code=204)


@router.get("/{move_id:int}/quotes")
def list_quotes(move: OwnedMove, db: Database):
    rows = db.scalars(select(Quote).where(Quote.move_id == move.id).order_by(Quote.id))
    return [quote_data(row) for row in rows]


@router.post("/{move_id:int}/quotes", status_code=201)
def create_quote(body: QuoteInput, move: WritableMove, db: Database):
    row = Quote(move_id=move.id, **body.model_dump())
    db.add(row)
    move.data_version += 1
    db.commit()
    return quote_data(row)


@router.post("/{move_id:int}/chat")
async def chat_in_move(
    body: Message,
    move: OwnedMove,
    db: Database
):
    rid, sid, expires = issue(
        db,
        move.id,
        move.owner_id
    )

    db.close()

    data = await chat_turn(
        body.message,
        rid,
        sid,
        expires
    )

    with SessionLocal() as reader:
        data["draft_id"] = reader.scalar(
            select(ToolRun.draft_id).where(
                ToolRun.id == rid
            )
        )

    data["run_id"] = rid

    return data


@router.put("/{move_id:int}/quotes/{quote_id:int}")
def update_quote(quote_id: int, body: QuoteInput, move: WritableMove, db: Database):
    row = db.scalar(
        select(Quote).where(
            Quote.id == quote_id,
            Quote.move_id == move.id,
        )
    )
    if row is None:
        raise HTTPException(404, "当前搬家任务中没有这条报价")

    row.vendor = body.vendor
    row.base_yuan = body.base_yuan
    row.box_yuan = body.box_yuan
    row.floor_yuan = body.floor_yuan
    row.start_at = body.start_at
    row.duration_min = body.duration_min
    if db.is_modified(row):
        move.data_version += 1
    db.commit()
    return quote_data(row)

@router.post("/{move_id:int}/quotes/compare")
def compare_quotes(body: CompareInput, move: OwnedMove, db: Database):
    return [{"id": row.id, "vendor": row.vendor,
             **assess(row, body.boxes, body.budget_yuan, body.deadline)}
            for row in read_quotes(db, move)]

@router.get("/{move_id:int}/conditions")
def get_conditions(move: OwnedMove):
    return conditions(move)


@router.put("/{move_id:int}/conditions")
def put_conditions(body: ConditionsInput, move: WritableMove, db: Database):
    move.budget_yuan = body.budget_yuan
    move.deadline = body.deadline
    if db.is_modified(move):
        move.data_version += 1
    db.commit()
    return conditions(move)


@router.get("/{move_id:int}/drafts")
def list_drafts(move: OwnedMove, db: Database):
    rows = db.execute(
        select(PlanDraft, Confirmation.id)
        .outerjoin(Confirmation, Confirmation.draft_id == PlanDraft.id)
        .where(PlanDraft.move_id == move.id)
        .order_by(PlanDraft.id.desc())
    )
    return [ {
            "id": draft.id,
            "data_version": draft.data_version,
            "is_current": draft.data_version == move.data_version,
            "snapshot": draft.snapshot,
            "confirmation_id": confirmation_id,
        }
            for draft, confirmation_id in rows]


@router.post("/{move_id:int}/drafts/recommend")
def recommend_draft(move: WritableMove, db: Database):
    """按已保存的资料选最低价可行方案，不调用模型，也不代替用户确认。"""
    result = compare(db, move)
    if result["missing_fields"]:
        labels = {"boxes": "以箱为单位的物品", "budget_yuan": "预算",
                  "deadline": "截止时间", "quotes": "商家报价"}
        missing = "、".join(labels[key] for key in result["missing_fields"])
        raise HTTPException(422, f"请先补充并保存以下资料：{missing}")

    offers = [q for q in result["quotes"]
              if q["budget_status"] == "within" and q["time_status"] == "on_time"]
    if not offers:
        raise HTTPException(422, "没有同时满足预算和截止时间的完整报价，请核对费用和搬运时间。")
    best = min(offers, key=lambda q: (q["total_yuan"], q["quote_id"]))
    draft = save_draft(db, move, DraftChoice(
        quote_id=best["quote_id"], expected_version=result["data_version"],
    ))
    db.commit()
    return draft


@router.get("/{move_id:int}/todos")
def list_todos(move: OwnedMove, db: Database):
    rows = db.scalars(
        select(Todo)
        .join(Confirmation, Todo.confirmation_id == Confirmation.id)
        .join(PlanDraft, Confirmation.draft_id == PlanDraft.id)
        .where(PlanDraft.move_id == move.id)
        .order_by(Todo.id)
    )
    return [{"id": row.id, "title": row.title, "done": row.done,
             "confirmation_id": row.confirmation_id} for row in rows]


@router.put("/{move_id:int}/todos/{todo_id:int}")
def update_todo(todo_id: int, body: TodoInput, move: WritableMove, db: Database):
    row = db.scalar(
        select(Todo)
        .join(Confirmation, Todo.confirmation_id == Confirmation.id)
        .join(PlanDraft, Confirmation.draft_id == PlanDraft.id)
        .where(PlanDraft.move_id == move.id, Todo.id == todo_id)
    )
    if row is None:
        raise HTTPException(404, "当前任务中没有这项待办")
    row.done = body.done
    db.commit()
    return {"id": row.id, "title": row.title, "done": row.done,
            "confirmation_id": row.confirmation_id}


@router.post("/{move_id:int}/drafts/{draft_id:int}/confirm")
def confirm_draft(draft_id: int, move: WritableMove, user: SignedIn, db: Database):
    # WritableMove 已核对登录用户，并锁住当前任务行。
    draft = db.scalar(select(PlanDraft).where(
        PlanDraft.id == draft_id,
        PlanDraft.move_id == move.id,
    ))
    if draft is None:
        raise HTTPException(404, "当前任务中没有这份草稿")

    existing = db.scalar(select(Confirmation).where(Confirmation.draft_id == draft.id))
    if existing is not None:
        return {"confirmation_id": existing.id, "replayed": True}

    if draft.data_version != move.data_version:
        raise HTTPException(409, "资料已变化，请重新生成草稿")

    confirmation = Confirmation(draft_id=draft.id, user_id=user.id)
    db.add(confirmation)
    db.flush()

    vendor = draft.snapshot["quote"]["vendor"]
    db.add_all([
        Todo(confirmation_id=confirmation.id, code="pack",
             title="按已确认的物品清单装箱"),
        Todo(confirmation_id=confirmation.id, code="contact",
             title=f"联系{vendor}核对到场时间"),
    ])

    db.commit()
    return {"confirmation_id": confirmation.id, "replayed": False}
