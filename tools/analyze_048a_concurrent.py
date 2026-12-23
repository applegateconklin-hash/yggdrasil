"""Summarize the preserved one-world and two-world isolated queue results."""

import argparse
import json
from pathlib import Path
import statistics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    status = json.loads((args.run / "status.json").read_text(encoding="utf-8"))
    contexts = sorted({row["context"] for row in status["rows"]})
    groups = []
    for context in contexts:
        for mode in ("single", "paired"):
            rows = [row for row in status["rows"]
                    if row["context"] == context and row["mode"] == mode]
            if not rows:
                continue
            worlds = [world for row in rows for world in row["worlds"]]
            warm = [row["pair_elapsed_seconds"] for row in rows if row["turn"] > 0]
            groups.append({
                "context": context, "mode": mode, "rounds": len(rows),
                "requests": len(worlds), "cold_round_seconds": rows[0]["pair_elapsed_seconds"],
                "warm_round_median_seconds": statistics.median(warm) if warm else None,
                "warm_round_max_seconds": max(warm) if warm else None,
                "prompt_tokens_min": min(world["prompt_tokens"] for world in worlds
                                         if world["prompt_tokens"] is not None),
                "prompt_tokens_max": max(world["prompt_tokens"] for world in worlds
                                         if world["prompt_tokens"] is not None),
                "valid_actions": sum(world["valid_action"] for world in worlds),
                "failures": [world["failure"] for world in worlds if world["failure"]],
                "unique_choices": len({world["choice"] for world in worlds}),
                "peak_after_gpu_used_mib": max(row["after"]["gpu"]["used_mib"] for row in rows),
                "peak_after_shared_gpu_mib": max(row["after"]["shared_gpu_mib"]
                                                 for row in rows if row["after"]["shared_gpu_mib"] is not None),
                "fully_gpu_resident": all(item.get("size_vram") == item.get("size")
                                          for row in rows for item in row["loaded_model"]),
            })
    summary = {"state": status["state"], "rounds": len(status["rows"]),
               "groups": groups}
    rendered = json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered)


if __name__ == "__main__":
    main()
