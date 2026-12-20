"""Reproduce the paired, sequential prompt/RAG experiment."""

import argparse
import csv
import json
from pathlib import Path
from time import perf_counter

import httpx


ROOT = Path(__file__).resolve().parents[1]


def evaluate(url: str, output: Path, repeats: int) -> None:
    scenes = json.loads((ROOT / "backend" / "data" / "scenes.json").read_text(encoding="utf-8"))
    output.parent.mkdir(parents=True, exist_ok=True)
    with httpx.Client(base_url=url, timeout=90, trust_env=False) as client:
        health = client.get("/health")
        health.raise_for_status()
        warmup = client.post("/v1/reactions", json={"scene_id": "archive", "mode": "rag"})
        warmup.raise_for_status()
        with output.open("x", newline="", encoding="utf-8-sig") as target:
            fieldnames = [
                "model", "case", "scene", "history", "mode", "repeat", "seed", "source_ids", "gold_found",
                "context_ms", "first_token_ms", "generation_ms", "total_ms", "client_ms", "input_tokens",
                "output_tokens", "prefill_tok_s", "decode_tok_s", "finish_reason", "reaction",
            ]
            writer = csv.DictWriter(target, fieldnames=fieldnames)
            writer.writeheader()
            cases = [(scene, event) for scene in scenes for event in scene["events"]]
            for repeat in range(1, repeats + 1):
                for index, (scene, event) in enumerate(cases):
                    order = ("prompt", "rag") if (repeat + index) % 2 else ("rag", "prompt")
                    for mode in order:
                        args = {
                            "scene_id": scene["id"], "history": [event["id"]],
                            "mode": mode, "seed": 122 + repeat,
                        }
                        started = perf_counter()
                        response = client.post("/v1/reactions", json=args)
                        client_ms = (perf_counter() - started) * 1000
                        response.raise_for_status()
                        result = response.json()
                        if result["model"] != health.json()["model"] or result["finish_reason"] != "stop":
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
