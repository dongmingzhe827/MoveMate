from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from accounts import router as accounts_router
from chat_api import router as chat_router
from moves_api import router as moves_router
from plan_runs import router as planner_router
from run_api import router as run_api_router
import uvicorn
app = FastAPI(title="MoveMate 搬家助手")

app.include_router(accounts_router)
app.include_router(chat_router)
app.include_router(moves_router)
app.include_router(planner_router)
app.include_router(run_api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=False,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
)

def calculate_quote(boxes: int) -> dict:
    if not 1 <= boxes <= 100:
        raise ValueError("纸箱数量必须在 1～100 之间")
    base_fee = 380
    floor_fee = 60
    box_fee = boxes * 30

    return {
        "boxes": boxes,
        "base_fee": base_fee,
        "floor_fee": floor_fee,
        "box_fee": box_fee,
        "total": base_fee + floor_fee + box_fee,
    }


@app.get("/")
def home():
    return {"message": "Welcome to MoveMate 搬家助手"}

@app.get("/api/quote")
def get_quote(boxes: int = Query(..., ge=1, le=100)):
    return calculate_quote(boxes)

@app.get("/api/chat")
def chat(message: str = Query(..., min_length=1)):
    return {"message": message}

if __name__ == "__main__":

    uvicorn.run(app, host="127.0.0.1", port=18080)
