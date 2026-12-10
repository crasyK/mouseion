# Keep Windows awake while the Mouseion pause flag exists (at most 4 hours).
$sig = '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint f);'
Add-Type -Namespace MouseionW -Name P -MemberDefinition $sig
$flag = "C:\llm\control\pause.flag"
for ($i = 0; $i -lt 480 -and (Test-Path $flag); $i++) {
  [MouseionW.P]::SetThreadExecutionState([uint32]2147483649) | Out-Null   # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
  Start-Sleep -Seconds 30
}
"keep-awake ended $(Get-Date -Format s)"
