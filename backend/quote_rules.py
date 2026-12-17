from datetime import datetime, timedelta


def evaluate_quote(
    *,
    boxes: int,
    budget_yuan: int,
    deadline: datetime,
    base_yuan: int,
    box_yuan: int,
    floor_yuan: int | None,
    start_at: datetime | None,
    duration_min: int | None,
) -> dict:
    missing_fields = []
    known_yuan = base_yuan + boxes * box_yuan

    # 楼层费为 None 表示待定，为 0 表示商家明确免费。
    if floor_yuan is None:
        missing_fields.append("floor_yuan")
        total_yuan = None
    else:
        known_yuan += floor_yuan
        total_yuan = known_yuan

    # 即使楼层费还没报，已知金额也可能已经超过预算。
    if known_yuan > budget_yuan:
        budget_status = "over"
    elif total_yuan is None:
        budget_status = "unknown"
    else:
        budget_status = "within"

    budget_left_yuan = None if total_yuan is None else budget_yuan - total_yuan

    if start_at is None:
        missing_fields.append("start_at")
    if duration_min is None:
        missing_fields.append("duration_min")

    end_at = None
    time_status = "unknown"
    if start_at is not None and duration_min is not None:
        end_at = start_at + timedelta(minutes=duration_min)
        time_status = "on_time" if end_at <= deadline else "late"

    return {
        "known_yuan": known_yuan,
        "total_yuan": total_yuan,
        "budget_left_yuan": budget_left_yuan,
        "budget_status": budget_status,
        "end_at": end_at,
        "time_status": time_status,
        "missing_fields": missing_fields,
    }