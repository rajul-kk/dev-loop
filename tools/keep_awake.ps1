# Keep Windows from idle-sleeping while process <WatchPid> runs (with_slot.sh starts it per job; owner decision
# 1 Dec 2026). The request belongs to this process, so Windows drops it as soon as this exits, even if killed.
# It does not stop a lid close or a manual Sleep.
param([Parameter(Mandatory)][int]$WatchPid)
Add-Type -Namespace KeepAwake -Name Native -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);'
# ES_CONTINUOUS | ES_SYSTEM_REQUIRED
if ([KeepAwake.Native]::SetThreadExecutionState([uint32]2147483649) -eq 0) { exit 1 }
while (Get-Process -Id $WatchPid -ErrorAction SilentlyContinue) { Start-Sleep -Seconds 30 }
