import json
from typing import Literal

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from models import Item, Move, PlanDraft, Quote
from quote_rules import evaluate_quote


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ItemAction(Empty):
    action: Literal["list", "add", "set"]
    item_id: int | None = Field(default=None, strict=True, ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=80)
    unit: Literal["箱", "件"] | None = None
    quantity: int | None = Field(default=None, strict=True, ge=1, le=100)

    @model_validator(mode="after")
    def check_fields(self):
        required = {
            "list": set(),
            "add": {"name", "unit", "quantity"},
            "set": {"item_id", "quantity"},
        }
        supplied = set(self.model_dump(exclude_none=True)) - {"action"}
        if supplied != required[self.action]:
            raise ValueError("list 只需 action，add 需名称、单位和数量，set 需物品 ID 和数量")
        return self


class DraftChoice(Empty):
    quote_id: int = Field(strict=True, ge=1)
    expected_version: int = Field(strict=True, ge=1)


def locked_move(db, move_id, owner_id):
    stmt = select(Move).where(Move.id == move_id, Move.owner_id == owner_id)
    move = db.scalar(stmt.with_for_update().execution_options(populate_existing=True))
    if move is None:
        raise HTTPException(404, "搬家任务不存在")
    return move


def conditions(move):
    return {
        "title": move.title,
        "budget_yuan": move.budget_yuan,
        "deadline": move.deadline,
        "data_version": move.data_version,
    }


def read_items(db, move):
    stmt = select(Item).where(Item.move_id == move.id).order_by(Item.id)
    return list(db.scalars(stmt))


def item_dict(row):
    return {"id": row.id, "name": row.name, "unit": row.unit, "quantity": row.quantity}


def inventory(db, move, args, run):
    if args.action == "list":
        return {"items": [item_dict(row) for row in read_items(db, move)],
                "data_version": move.data_version}

    # 同一轮里，模型重复发送同一条“加一箱”，复用第一次的写入结果。
    signature = json.dumps(args.model_dump(exclude_none=True), sort_keys=True)
    if signature in run.receipts:
        return run.receipts[signature]

    if args.action == "set":
        row = db.scalar(select(Item).where(
            Item.move_id == move.id, Item.id == args.item_id
        ))
        if row is None:
            raise HTTPException(404, "当前任务中没有这件物品")
        row.quantity = args.quantity
    else:
        matches = list(db.scalars(select(Item).where(
            Item.move_id == move.id, Item.name == args.name, Item.unit == args.unit
        )))
        if len(matches) > 1:
            return {"needs_input": "有多条同名记录，请先查清单并确认要改哪一条"}
        if matches:
            row = matches[0]
            if row.quantity + args.quantity > 100:
                raise HTTPException(422, "单条物品最多 100 个单位")
            row.quantity += args.quantity
        else:
            row = Item(move_id=move.id, name=args.name, unit=args.unit,
                       quantity=args.quantity)
            db.add(row)

    if row in db.new or db.is_modified(row):
        move.data_version += 1
    db.flush()
    result = {"item": item_dict(row), "data_version": move.data_version}
    run.receipts = {**run.receipts, signature: result}
    return result


def assess(row, boxes, budget_yuan, deadline):
    return evaluate_quote(
        boxes=boxes, budget_yuan=budget_yuan, deadline=deadline,
        base_yuan=row.base_yuan, box_yuan=row.box_yuan, floor_yuan=row.floor_yuan,
        start_at=row.start_at, duration_min=row.duration_min,
    )


def compare(db, move):
    items = read_items(db, move)
    boxes = sum(row.quantity for row in items if row.unit == "箱")
    quotes = list(db.scalars(
        select(Quote).where(Quote.move_id == move.id).order_by(Quote.id)
    ))
    missing = []
    if boxes == 0:
        missing.append("boxes")
    if move.budget_yuan is None:
        missing.append("budget_yuan")
    if move.deadline is None:
        missing.append("deadline")
    if not quotes:
        missing.append("quotes")

    result = {"boxes": boxes, "data_version": move.data_version,
              "missing_fields": missing, "quotes": []}
    if missing:
        return result
    if boxes > 100:
        raise HTTPException(422, "报价支持 1～100 箱，请核对已保存的总箱数。")

    for row in quotes:
        result["quotes"].append({
            "quote_id": row.id, "vendor": row.vendor,
            **assess(row, boxes, move.budget_yuan, move.deadline),
        })
    return result


def save_draft(db, move, args):
    if args.expected_version != move.data_version:
        return {"needs_input": "资料已变化，请重新比较报价"}

    comparison = compare(db, move)
    if comparison["missing_fields"]:
        return comparison

    quote = next((q for q in comparison["quotes"] if q["quote_id"] == args.quote_id), None)
    if quote is None:
        raise HTTPException(404, "当前任务中没有这份报价")
    if quote["budget_status"] != "within" or quote["time_status"] != "on_time":
        return {"needs_input": "报价没有同时满足预算和截止时间", "quote": quote}

    draft = db.scalar(select(PlanDraft).where(
        PlanDraft.move_id == move.id,
        PlanDraft.quote_id == args.quote_id,
        PlanDraft.data_version == move.data_version,
    ))
    if draft is None:
        snapshot = jsonable_encoder({
            "conditions": conditions(move),
            "boxes": comparison["boxes"],
            "items": [item_dict(row) for row in read_items(db, move)],
            "quote": quote,
        })
        draft = PlanDraft(move_id=move.id, quote_id=args.quote_id,
                          data_version=move.data_version, snapshot=snapshot)
        db.add(draft)
        db.flush()

    return {"draft_id": draft.id, "data_version": draft.data_version,
            "snapshot": draft.snapshot}
