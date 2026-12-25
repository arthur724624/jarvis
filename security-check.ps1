# A fixed, local, read-only snapshot. No command lines, tokens or login identities leave this script.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$WarningPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$result = @{}
try {
    $mp = Get-MpComputerStatus
    if ($null -ne $mp.RealTimeProtectionEnabled) {
        $result.defender = [bool]($mp.AntivirusEnabled -and $mp.RealTimeProtectionEnabled)
    }
} catch {}
try {
    $profiles = @(Get-NetFirewallProfile -PolicyStore ActiveStore)
    if ($profiles.Count -gt 0) {
        $result.firewall = @($profiles | Where-Object { $_.Enabled -eq 'False' } | ForEach-Object { $_.Name })
    }
} catch {}
try {
    $history = (New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher()
    $count = $history.GetTotalHistoryCount()
    for ($offset=0; $offset -lt $count; $offset+=100) {
        $latest = $history.QueryHistory($offset,[math]::Min(100,$count-$offset)) |
            Where-Object { $_.Operation -eq 1 -and $_.ResultCode -eq 2 -and
                $_.Title -match 'Windows' -and $_.Title -notmatch 'Defender|KB2267602|KB4052623' } |
            Select-Object -First 1
        if ($latest) {
            $result.updated = ([datetimeoffset]$latest.Date).ToUnixTimeSeconds()
            break
        }
    }
} catch {}
try {
    $result.startup = @(Get-CimInstance Win32_StartupCommand | ForEach-Object {
        "$($_.Location) · $($_.Name)"
    } | Sort-Object -Unique)
} catch {}
try {
    $result.tasks = @(Get-ScheduledTask | ForEach-Object { "$($_.TaskPath)$($_.TaskName)" })
} catch {}
try {
    $processes = @{}
    Get-Process | ForEach-Object {
        $path = $null
        try { $path=$_.Path } catch {}
        if (-not $path) { $path=$_.ProcessName }
        $processes[[int]$_.Id]=$path
    }
    $result.network = @(Get-NetTCPConnection -State Listen,Established | ForEach-Object {
        $idNumber = [int]$_.OwningProcess
        $name = $processes[$idNumber]
        if (-not $name) { $name = 'PID '+$idNumber }
        if ($_.State -eq 'Listen') {
            @{program=$name; kind='listen'; endpoint="[$($_.LocalAddress)]:$($_.LocalPort)"}
        } elseif (-not [ipaddress]::IsLoopback([ipaddress]$_.RemoteAddress)) {
            @{program=$name; kind='peer'; endpoint="[$($_.RemoteAddress)]:$($_.RemotePort)"}
        }
    })
} catch {}
try {
    $events = @(Get-WinEvent -FilterHashtable @{LogName='Security';Id=4625;StartTime=(Get-Date).AddMinutes(-10)} -MaxEvents 100)
    $result.failures = $events.Count
} catch {
    if ($_.FullyQualifiedErrorId -like 'NoMatchingEventsFound*') { $result.failures=0 }
}
ConvertTo-Json -InputObject $result -Depth 4 -Compress
