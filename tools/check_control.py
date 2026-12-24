"""Check the recorded single-card trials without running a model."""

import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SEEDS = (123, 124, 125)
# All patterns for a scene must match. These are the report's lexical checks.
PATTERNS = {
    "archive": ("рассвет",),
    "workshop": ("верхн", "ящик", "верстак"),
    "bridge": ("рассвет",),
    "well": ("полден", "кто|автор", "не знаю|неизвест"),
    "ledger": ("пять монет", "вечер"),
    "gate": ("писар", "западн", "башн"),
}


def check_file(path, targets, model):
    remaining = {(case, seed) for case in targets for seed in SEEDS}
    complete = {seed: [] for seed in SEEDS}
    with path.open(encoding="utf-8") as source:
        for number, line in enumerate(source, 1):
            row = json.loads(line)
            case, seed = row["case"], row["seed"]
            if (case, seed) not in remaining:
                raise ValueError(f"{path}:{number}: duplicate or unexpected trial {case}, {seed}")
            remaining.remove((case, seed))
            if row["model"] != model or row["manual"] != targets[case]:
                raise ValueError(f"{path}:{number}: wrong model or card for {case}")
            if row["finish_reason"] != "stop" or not row["reaction"].strip():
                raise ValueError(f"{path}:{number}: incomplete answer")
            text = row["reaction"].casefold().replace("ё", "е")
            scene = case.split(".")[0]
            if all(re.search(pattern, text) for pattern in PATTERNS[scene]):
                complete[seed].append(case)
    if remaining:
        raise ValueError(f"{path}: missing trials {sorted(remaining)}")
    return complete


def main():
    scenes = json.loads((ROOT / "backend/data/scenes.json").read_text(encoding="utf-8"))
    targets = {}
    for scene in scenes:
        card, = scene["fact_ids"]
        if card not in {doc["id"] for doc in scene["documents"]}:
            raise ValueError(f"Unknown card: {card}")
        for event in scene["events"]:
            targets[f"{scene['id']}.{event['id']}"] = card
    for variant in ("e4b", "e2b"):
        path = ROOT / "experiments/control" / f"gemma-{variant}.jsonl"
        result = check_file(path, targets, f"gemma-4-{variant}")
        for seed, cases in result.items():
            print(f"{variant.upper()} seed={seed}: {len(cases)}/{len(targets)}  {', '.join(cases)}")


if __name__ == "__main__":
    main()
