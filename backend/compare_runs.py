import argparse
import json
import math
from decimal import Decimal
from pathlib import Path

KINDS = ("draft", "fee", "budget", "late", "followup")


def load_group(folders, count):
    cases = {}
    rows = {}
    sessions = set()
    configs = set()
    revisions = set()

    for folder in folders:
        manifest = json.loads(
            (folder / "manifest.json").read_text(encoding="utf-8")
        )
        meta = manifest["meta"]
        configs.add((meta["model"], meta["profile_sha256"]))
        revisions.add((meta["git"][:10], meta["evaluator_sha256"][:12]))

        if manifest["repeats"] != 3:
            raise ValueError(f"{folder.name} 不是每题重复 3 次的正式批次")

        local = {c["case_id"]: c for c in manifest["cases"]}
        if len(local) != len(manifest["cases"]) or cases.keys() & local.keys():
            raise ValueError(f"{folder.name} 有重复题号")
        cases.update(local)

        with (folder / "runs.jsonl").open(encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue

                row = json.loads(line)
                key = (row["case_id"], row["repeat"])
                sid = row["session_id"]

                if key[0] not in local or key in rows or not sid or sid in sessions:
                    raise ValueError(f"{folder.name} 题号或会话异常：{key}")
                if (
                    type(row["success"]) is not bool
                    or row["elapsed_ms"] < 0
                    or row["tool_calls"] < 0
                ):
                    raise ValueError(f"记录无效：{key}")

                rows[key] = row
                sessions.add(sid)

    expected_ids = {
        f"{kind}-{i}"
        for i in range(count // len(KINDS))
        for kind in KINDS
    }
    expected = {
        (case_id, rep)
        for case_id in expected_ids
        for rep in (1, 2, 3)
    }

    if set(cases) != expected_ids or set(rows) != expected or len(configs) != 1:
        raise ValueError(
            f"请检查批次：共 {len(cases)} 题，"
            f"{len(rows)}/{count * 3} 条记录，{len(configs)} 种模型配置"
        )

    return cases, list(rows.values()), sessions, configs, revisions


def metrics(rows, yuan):
    n = len(rows)
    passed = sum(r["success"] for r in rows)
    times = sorted(r["elapsed_ms"] for r in rows)
    p95 = times[math.ceil(0.95 * n) - 1] / 1000
    avg_calls = sum(r["tool_calls"] for r in rows) / n

    cost = "N/A"
    if yuan is not None:
        if not yuan.is_finite() or yuan < 0:
            raise ValueError("账单金额应为非负有限数")
        if passed:
            cost = f"{yuan / passed:.4f}"

    return [
        f"{passed}/{n} ({passed / n:.1%})",
        f"{avg_calls:.3f}",
        cost,
        f"{p95:.3f}",
    ]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--before", nargs="+", type=Path, required=True)
    parser.add_argument("--after", nargs="+", type=Path)
    parser.add_argument("--cases", type=int, choices=[20, 80], default=80)
    parser.add_argument("--before-yuan", type=Decimal)
    parser.add_argument("--after-yuan", type=Decimal)
    args = parser.parse_args()

    cases, rows, ids, cfg, rev = load_group(args.before, args.cases)
    before = metrics(rows, args.before_yuan)
    after = ["—"] * 4
    print("优化前 Git / 评测脚本指纹", sorted(rev))

    if args.after:
        new_cases, new_rows, new_ids, new_cfg, new_rev = load_group(
            args.after, args.cases
        )
        if new_cases != cases or new_cfg != cfg or ids & new_ids:
            raise ValueError("前后题目、模型配置不同，或复用了会话")
        print("优化后 Git / 评测脚本指纹", sorted(new_rev))
        after = metrics(new_rows, args.after_yuan)

    print("| 指标 | 优化前 | 优化后 |")
    print("|---|---:|---:|")
    labels = [
        "严格任务完成率",
        "平均工具调用数",
        "每成功任务模型成本（元）",
        "P95 端到端耗时（秒）",
    ]
    for name, pre, post in zip(labels, before, after):
        print(f"| {name} | {pre} | {post} |")


if __name__ == "__main__":
    main()