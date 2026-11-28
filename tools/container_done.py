"""Exit 0 when a Docker container is no longer running, 1 while it runs, 2 if Docker cannot be asked (never 'done').

CLI: python container_done.py <container id>
"""
import subprocess
import sys


def main(cid):
    try:
        r = subprocess.run(["docker", "ps", "-q", "--no-trunc"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return 2
    if r.returncode != 0:
        return 2
    return 1 if any(line.startswith(cid) for line in r.stdout.split()) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
