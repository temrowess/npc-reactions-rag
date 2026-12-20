"""Validate experiment files and reproduce quality counts and time statistics."""

import csv
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from statistics import median


ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "experiments"
MODELS = {"E4B": "gemma-e4b.csv", "E2B": "gemma-e2b.csv"}
if (FOLDER / "deepseek-flash.csv").exists():
    MODELS["DeepSeek"] = "deepseek-flash.csv"


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def rounded(value, places=1):
    if value is None:
        return "—"
    return str(value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)).replace(".", ",")


def summarize():
    labels = read(FOLDER / "evaluation.csv")
    scores = {(r["model"], r["case"], r["mode"]):
              (int(r["complete_fact"]), int(r["history_reference"])) for r in labels}
    if len(scores) != len(labels) or len(scores) != 24 * len(MODELS):
        raise ValueError("Expected one annotation per model, case and condition")
    baseline = None
    for model, file in MODELS.items():
        rows = read(FOLDER / file)
        cases = {r["case"] for r in rows}
        if baseline is None:
            baseline = cases
        if len(rows) != 72 or len(cases) != 12 or baseline != cases:
            raise ValueError(f"Incomplete data in {file}")
        for mode in ("prompt", "rag"):
            group = [r for r in rows if r["mode"] == mode]
            expected = {(case, str(rep)) for case in cases for rep in range(1, 4)}
            if {(r["case"], r["repeat"]) for r in group} != expected:
                raise ValueError(f"Missing pairs in {file}")
            if not all(r["reaction"].strip() and r["finish_reason"] == "stop"
                       and int(r["seed"]) == 122 + int(r["repeat"]) for r in group):
                raise ValueError(f"Invalid response in {file}")
            if mode == "prompt" and any(r["source_ids"] for r in group):
                raise ValueError("Retrieval in the baseline")
            annotations = [scores[model, case, mode] for case in cases]
            if any(value not in (0, 1) for pair in annotations for value in pair):
                raise ValueError("Expected binary annotations")
            times = sorted(Decimal(r["client_ms"]) for r in group)
            if not all(value.is_finite() and value > 0 for value in times):
                raise ValueError("Expected positive response times")
            rates = [Decimal(r["output_tokens"]) * 1000 / Decimal(r["client_ms"])
                     for r in group if r["output_tokens"]]

            def measure(name):
                values = [Decimal(r[name]) for r in group if r[name]]
                return median(values) if len(values) == len(group) else None

            yield {
                "model": model, "mode": mode,
                "facts": sum(f for f, _ in annotations),
                "history": sum(h for _, h in annotations),
                "both": sum(f * h for f, h in annotations),
                "found": sum(int(r["gold_found"]) for r in group
                             if mode == "rag" and r["repeat"] == "1"),
                "identical": sum(len({r["reaction"] for r in group if r["case"] == c}) == 1
                                 for c in cases),
                "first": measure("first_token_ms"), "total": median(times),
                "p90": times[(9 * len(times) - 1) // 10],
                "context": measure("context_ms"), "input": measure("input_tokens"),
                "output": measure("output_tokens"), "decode": measure("decode_tok_s"),
                "prefill": measure("prefill_tok_s"),
                "end_to_end_tok_s": median(rates) if len(rates) == len(group) else None,
            }


if __name__ == "__main__":
    for i, result in enumerate(summarize()):
        if not i:
            print(*result, sep="\t")
        print(*(rounded(v, 2 if k == "context" else 1)
                if isinstance(v, Decimal) or v is None else str(v)
                for k, v in result.items()), sep="\t")
