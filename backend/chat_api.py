import json
import os
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import httpx
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from accounts import current_user
from db import get_db

load_dotenv(Path(__file__).with_name(".env"))
router = APIRouter()


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=2000)


async def ask_hermes(
    message: str,
    session_id: str,
    system_prompt: str | None = None,
    meter: dict | None = None,
):
    key = os.getenv("HERMES_API_KEY")
    if not key:
        raise HTTPException(503, "请配置 HERMES_API_KEY 并重启后端")

    base = os.getenv("HERMES_BASE_URL", "http://127.0.0.1:8643/v1").rstrip("/")
    prompt = system_prompt or "你是搬家助手，询价时调用 movemate_quote，箱数未知先询问。"
    payload = {
        "model": os.getenv("HERMES_MODEL", "hermes-agent"),
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": message},
        ],
        "stream": False,
    }
    headers = {"Authorization": f"Bearer {key}", "X-Hermes-Session-Id": session_id}
    started = perf_counter()
    record = {"event": "chat", "session_id": session_id, "status": "error", "usage": None}

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=5)) as client:
            response = await client.post(f"{base}/chat/completions", headers=headers, json=payload)
            response.raise_for_status()

        data = response.json()
        if meter is not None:
            usage = data.get("usage")
            meter["usage"] = usage if isinstance(usage, dict) else None
            meter["response_model"] = data.get("model")
        record["usage"] = data.get("usage")
        choice = data["choices"][0]
        answer = choice["message"]["content"]
        if choice.get("finish_reason") != "stop" or not isinstance(answer, str) or not answer.strip():
            raise HTTPException(502, "Hermes 没有完成本轮回答")
        record["status"] = "ok"
        return answer

    except httpx.TimeoutException as exc:
        raise HTTPException(504, "等待 Hermes 超时") from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(502, f"Hermes 返回 HTTP {exc.response.status_code}") from exc
    except httpx.RequestError as exc:
        raise HTTPException(502, "无法连接 Hermes Gateway") from exc
    except (KeyError, IndexError, AttributeError, TypeError, ValueError) as exc:
        raise HTTPException(502, "Hermes 返回的数据格式异常") from exc
    finally:
        record["elapsed_ms"] = round((perf_counter() - started) * 1000)
        print(json.dumps(record, ensure_ascii=False), flush=True)


@router.post("/api/chat", dependencies=[Depends(current_user)])
async def one_turn_chat(body: Message, db: Session = Depends(get_db)):
    # 登录校验结束，释放数据库连接再等待模型。
    db.close()
    session_id = str(uuid4())
    return {"answer": await ask_hermes(body.message, session_id), "session_id": session_id}
