"""Stable entry copied under each public tool name; select one version per process."""

import json
import runpy
import sys
from pathlib import Path


def main():
    stub = Path(__file__).resolve()
    root = stub.parent.parent
    version = json.loads((root / "current.json").read_text(encoding="utf-8"))["current"]
    tools = root / "versions" / version
    if stub.name == "release_entry.py":
        sys.stdout.write((tools / Path(sys.argv[1]).name).as_posix())
        return
    sys.dont_write_bytecode = True
    sys.path[0] = str(tools)
    runpy.run_path(str(tools / stub.name), run_name="__main__")


if __name__ == "__main__":
    main()
