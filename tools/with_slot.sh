#!/bin/bash
# Run one command under a slots.py slot, waiting for the slot, and release it afterwards. Start it hidden so it
# outlives Claude Code's shells (the jobs skill):
#   powershell -NoProfile -Command "Start-Process -WindowStyle Hidden -FilePath 'C:\Program Files\Git\bin\bash.exe'
#     -ArgumentList '<tools dir>/with_slot.sh <dir> <job> <class> <gb> <min> <wait_min> <log> <cmd...>'"
# <dir> the working directory; <log> gets the command's stdout and stderr, then "rc=<exit code>" (or "no slot: ...").
HERE=$(cd "$(dirname "$0")" && pwd)
pid=$(cat /proc/$$/winpid 2>/dev/null || echo $$)   # Git Bash: the Windows pid slots.py can see (L79)
cd "$1" || exit 2
job=$2 cls=$3 gb=$4 min=$5 wait=$6 log=$7
mkdir -p "$(dirname "$log")" || exit 1
shift 7
S=""
for _ in $(seq $(( wait * 2 + 1 ))); do
  S=$(python "$HERE/slots.py" acquire "$job" "$cls" "$gb" "$min" "$pid" 2>&1 | tail -1)
  [[ $S =~ ^[0-9a-f]{8}$ ]] && break
  sleep 30
done
[[ $S =~ ^[0-9a-f]{8}$ ]] || { echo "no slot: $S" > "$log"; python "$HERE/eventlog.py" emit "$job" end rc=no-slot out="$log" >/dev/null; exit 1; }
# keep Windows awake while this job runs (owner 1 Dec 2026); the helper exits within 30 s after this script
powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "$(cygpath -w "$HERE/keep_awake.ps1")" "$pid" >/dev/null 2>&1 &
"$@" > "$log" 2>&1
rc=$?
echo "rc=$rc" >> "$log"
python "$HERE/slots.py" release "$S" "$rc"
python "$HERE/eventlog.py" emit "$job" end rc="$rc" out="$log" >/dev/null   # wakes `eventlog.py wait` on this job
