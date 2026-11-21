$base = "http://localhost:8000/eval/hitl"
$done = @{}
Write-Host "Waiting for requests... (Ctrl+C to stop)"
while ($true) {
    $pending = Invoke-RestMethod "$base/pending"
    foreach ($r in $pending) {
        if ($done.ContainsKey($r.request_id)) { continue }
        Write-Host ""
        Write-Host "GOAL:   $($r.user_intent)"
        Write-Host "ACTION: $($r.proposal)"
        Write-Host "WHY:    $($r.reason)"
        $a = Read-Host "Allow or block? (a/b)"
        $d = if ($a -eq "a") { "allow" } else { "block" }
        Invoke-RestMethod -Method Post -Uri "$base/$($r.request_id)/resolve" -ContentType "application/json" -Body (@{decision = $d} | ConvertTo-Json) | Out-Null
        $done[$r.request_id] = $true
        Write-Host "Sent: $d"
    }
    Start-Sleep -Seconds 2
}