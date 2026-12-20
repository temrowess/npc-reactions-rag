"""Reproduce the paired, sequential prompt/RAG experiment."""

import argparse
import csv
import json
from pathlib import Path
from time import perf_counter

import httpx


ROOT = Path(__file__).resolve().parents[1]


FIELDS = [
    "model", "case", "scene", "history", "mode", "repeat", "seed", "source_ids", "gold_found",
    "context_ms", "first_token_ms", "generation_ms", "total_ms", "client_ms", "input_tokens",
    "output_tokens", "prefill_tok_s", "decode_tok_s", "finish_reason", "reaction",
]


def trials(scenes, repeats):
    cases = [(scene, event) for scene in scenes for event in scene["events"]]
    for repeat in range(1, repeats + 1):
        for index, (scene, event) in enumerate(cases):
            order = ("prompt", "rag") if (repeat + index) % 2 else ("rag", "prompt")
            for mode in order:
                yield repeat, scene, event, mode


def completed_rows(output, plan, model):
    with output.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        if reader.fieldnames != FIELDS:
            raise ValueError("Unexpected CSV columns")
        rows = list(reader)
    if len(rows) > len(plan) or not output.read_bytes().endswith(b"\n"):
        raise ValueError("Invalid CSV length or unfinished last line")
    for row, (repeat, scene, event, mode) in zip(rows, plan):
        expected = {
            "model": model, "scene": scene["id"], "history": event["id"], "mode": mode,
            "repeat": str(repeat), "seed": str(122 + repeat), "finish_reason": "stop",
            "case": f"{scene['id']}.{event['id']}",
        }
        if (None in row or not (row["reaction"] or "").strip()
                or any(row[k] != v for k, v in expected.items())):
            raise ValueError("CSV does not match the experiment schedule")
    return len(rows)


def evaluate(url: str, output: Path, repeats: int, *, resume=False) -> None:
    scenes = json.loads((ROOT / "backend" / "data" / "scenes.json").read_text(encoding="utf-8"))
    plan = list(trials(scenes, repeats))
    output.parent.mkdir(parents=True, exist_ok=True)
    with httpx.Client(base_url=url, timeout=90, trust_env=False) as client:
        health = client.get("/health")
        health.raise_for_status()
        model = health.json()["model"]
        if not resume and output.exists():
            raise FileExistsError(output)
        offset = completed_rows(output, plan, model) if resume else 0
        if offset == len(plan):
            print("All measurements are present.")
            return
        warmup = client.post("/v1/reactions", json={"scene_id": "archive", "mode": "rag"})
        warmup.raise_for_status()
        with output.open("a" if resume else "x", newline="", encoding="utf-8" if resume else "utf-8-sig") as target:
            writer = csv.DictWriter(target, fieldnames=FIELDS)
            if not resume:
                writer.writeheader()
            for repeat, scene, event, mode in plan[offset:]:
                args = {
                    "scene_id": scene["id"], "history": [event["id"]],
                    "mode": mode, "seed": 122 + repeat,
                }
                started = perf_counter()
                response = client.post("/v1/reactions", json=args)
                client_ms = (perf_counter() - started) * 1000
                if response.status_code in (502, 504):
                    print(scene["id"], event["id"], mode, repeat, response.json()["detail"], flush=True)
                response.raise_for_status()
                result = response.json()
                if result["model"] != model or result["finish_reason"] != "stop":
                    raise ValueError("Unexpected model or incomplete answer")
                ids = result.pop("source_ids")
                row = {
                    **result,
                    "case": f"{scene['id']}.{event['id']}",
                    "scene": scene["id"], "history": event["id"],
                    "repeat": repeat, "seed": args["seed"], "client_ms": round(client_ms, 2),
                    "source_ids": "|".join(ids),
                    "gold_found": int(set(scene["fact_ids"]).issubset(ids)) if mode == "rag" else "",
                }
                writer.writerow(row)
                target.flush()
                print(f"{row['case']} {mode} #{repeat} {client_ms:.0f} ms", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8060")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=3, choices=range(1, 11))
    args = parser.parse_args()
    evaluate(args.url, args.output, args.repeats)
