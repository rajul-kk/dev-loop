#!/bin/sh
# A plugin has no installer interpreter to pin, so take the first Python that actually starts (python3 can be a stub).
for py in python3 python py; do
  "$py" -c "" 2>/dev/null && exec "$py" "$(dirname "$0")/hooks.py" "$@"
done
echo "hook.sh: no python found, hook not run" >&2
