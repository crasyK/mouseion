# Keep Windows awake for a number of minutes (default 240), for long jobs that don't pause fast.
param([int]$Minutes = 240)
$sig = '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint f);'
Add-Type -Namespace MouseionW -Name P -MemberDefinition $sig
$end = (Get-Date).AddMinutes($Minutes)
while ((Get-Date) -lt $end) {
  [MouseionW.P]::SetThreadExecutionState([uint32]2147483649) | Out-Null   # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
  Start-Sleep -Seconds 30
}
"keep-awake ended $(Get-Date -Format s)"
