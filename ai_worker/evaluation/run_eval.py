"""API-free CLI. A live Claude selector is deliberately not exposed."""

import argparse
import asyncio
import hashlib
import json
import subprocess
from pathlib import Path

from ai_worker.evaluation.evaluator import evaluate
from ai_worker.evaluation.schema import load_dataset


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--mode", choices=("candidates", "recommendation"), default="candidates")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        dataset = load_dataset(args.dataset)
        report = asyncio.run(evaluate(dataset, mode=args.mode, repeats=args.repeats))
        report["code_revision"] = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        report["code_dirty"] = bool(
            subprocess.check_output(["git", "diff", "HEAD", "--", "ai_worker", "shared"], text=True)
        )
        report["dataset_sha256"] = hashlib.sha256(args.dataset.read_bytes()).hexdigest()
    except (ValueError, OSError, subprocess.CalledProcessError):
        parser.exit(2, "Evaluation failed: check dataset schema, guide IDs, input path and repeats.\n")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"{report['mode']}: {report['case_count']} cases; JSON saved to {args.output}")


if __name__ == "__main__":
    main()
