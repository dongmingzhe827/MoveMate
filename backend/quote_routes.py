import json
import sys
from pathlib import Path

KINDS = ("fee", "budget", "late")
THREE = ("move_conditions", "move_items:list", "move_compare")


def tool_path(row):
    """按实际执行顺序，取出一次任务中所有已发起的工具调用。"""
    steps = []
    for turn in row["turns"]:
        for event in turn["events"]:
            if event["kind"] != "tool.start":
                continue

            data = event["data"]
            name = data["tool"]
            if name == "move_items":
                name += ":" + str(data["args"].get("action", "?"))

            steps.append(name)
    return tuple(steps)


def report(folders):
    records = {}

    for folder in folders:
        path = Path(folder) / "runs.jsonl"
        with path.open(encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue

                row = json.loads(line)
                kind = row["case_id"].split("-")[0]
                if kind not in KINDS:
                    continue

                key = (row["case_id"], row["repeat"])
                if key in records:
                    raise ValueError(f"重复运行记录：{key}，请检查目录")

                records[key] = (kind, row["success"], tool_path(row))

    expected = {
        (f"{kind}-{i}", rep)
        for kind in KINDS
        for i in range(16)
        for rep in (1, 2, 3)
    }
    if set(records) != expected:
        raise ValueError(
            f"只读报价题应有 144 条，缺 {len(expected - records.keys())} 条，"
            f"多 {len(records.keys() - expected)} 条"
        )

    print("类别 | 运行 | 严格通过 | 恰好旧三步 | 首次即比较 | 未调用比较 | 尝试写入 | 工具总数")
    for group in (*KINDS, "合计"):
        rows = [
            record for record in records.values()
            if group == "合计" or record[0] == group
        ]
        paths = [record[2] for record in rows]
        writes = {"move_save_draft", "move_items:add", "move_items:set"}

        print(
            group,
            len(rows),
            sum(record[1] for record in rows),
            sum(path == THREE for path in paths),
            sum(path[:1] == ("move_compare",) for path in paths),
            sum("move_compare" not in path for path in paths),
            sum(bool(writes.intersection(path)) for path in paths),
            sum(len(path) for path in paths),
            sep=" | ",
        )


if __name__ == "__main__":
    report(sys.argv[1:])