"""Time one public smog-lean read of a trusted Lake project and its cached repeat."""

import argparse
import json
import subprocess
from pathlib import Path
from time import perf_counter

from smog import Codebase
from smog_lean import lean


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--bodies", action="store_true")
    args = parser.parse_args()
    project = args.project.resolve()
    lake_version = subprocess.check_output(["lake", "--version"], cwd=project, text=True).strip()
    codebase = Codebase(project)
    start = perf_counter()
    model = lean(codebase, bodies=args.bodies)
    elapsed = perf_counter() - start
    start = perf_counter()
    cached = lean(codebase, bodies=args.bodies)
    cached_seconds = perf_counter() - start
    assert cached is model
    print(
        json.dumps(
            {
                "lake_version": lake_version,
                "bodies": args.bodies,
                "modules": len(model.modules),
                "source_lines": sum(len(file.line_texts) for file in model.files),
                "declarations": len(model.declarations),
                "elaborated_bodies": sum(d.elaborated_body is not None for d in model.declarations),
                "seconds": round(elapsed, 3),
                "cached_seconds": round(cached_seconds, 6),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
