# All caller data arrives on stdin as one JSON object. Never run a caller-supplied command.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$req = [Console]::ReadLine() | ConvertFrom-Json
function Write-Result($value) {
    [Console]::WriteLine((ConvertTo-Json -InputObject $value -Depth 6 -Compress))
}
if ($req.op -eq 'catalog') {
    $items = @(Get-StartApps -ErrorAction SilentlyContinue | ForEach-Object {
        [ordered]@{name=$_.Name; target=$_.AppID; kind='app'}
    })
    Write-Result $items
    exit
}
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$root = [Windows.Automation.AutomationElement]::FromHandle([IntPtr][long]$req.hwnd)
if (!$root -or $root.Current.ProcessId -ne $req.pid -or $root.Current.Name -cne $req.title) {
    Write-Result @{error='changed'}
    exit
}
$types = [Windows.Automation.ControlType]
$ae = [Windows.Automation.AutomationElement]
$scope = [Windows.Automation.TreeScope]::Descendants
$available = [Collections.Generic.List[object]]::new()
$filters = @($types::Button, $types::Edit, $types::TabItem, $types::MenuItem, $types::Document) | ForEach-Object {
    [Windows.Automation.PropertyCondition]::new($ae::ControlTypeProperty, $_)
}
$condition = [Windows.Automation.OrCondition]::new([Windows.Automation.Condition[]]$filters)
$nodes = $root.FindAll($scope, $condition)
foreach ($el in $nodes) {
    if ($available.Count -ge 150) { break }
    try {
        $info = $el.Current
        if ($info.IsOffscreen -or !$info.IsEnabled -or $info.IsPassword) { continue }
        $name = [string]$info.Name
        $kind = $info.ControlType.ProgrammaticName.Split('.')[-1]
        if ($name.Length -gt 128) { continue }
        $pattern = $null
        if ($kind -in 'Edit','Document') {
            if (!$el.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern, [ref]$pattern)) { continue }
            if ($pattern.Current.IsReadOnly -or $pattern.Current.Value.Length -gt 0) { continue }
            $action = 'fill'
        } elseif ($kind -eq 'TabItem') {
            if (!$el.TryGetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern, [ref]$pattern)) { continue }
            $action = 'select'
        } else {
            if (!$name -or !$el.TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern, [ref]$pattern)) { continue }
            $action = 'invoke'
        }
        $id = ($el.GetRuntimeId() -join '.') + ':' + $info.AutomationId
        if ($req.op -eq 'list') {
            $available.Add(@{id=$id;name=$name;action=$action;kind=$kind})
            continue
        }
        if ($id -cne $req.id -or $action -ne $req.action -or $name -cne $req.name) { continue }
        if ($root.Current.Name -cne $req.title -or $el.Current.IsPassword) { break }
        if ($action -eq 'fill') {
            if ($pattern.Current.Value.Length -ne 0) { break }
            $pattern.SetValue([string]$req.text)
            Write-Result @{status='filled'; verified=($pattern.Current.Value -ceq $req.text)}
        } elseif ($action -eq 'select') {
            $pattern.Select()
            Write-Result @{status='selected'; verified=$pattern.Current.IsSelected}
        } else {
            $pattern.Invoke()
            Write-Result @{status='invoked'; verified=$false}
        }
        exit
    } catch {
        if ($req.op -ne 'list' -and $id -ceq $req.id) {
            Write-Result @{error='unsupported'}
            exit
        }
    }
}
if ($req.op -eq 'list') { Write-Result $available.ToArray() }
else { Write-Result @{error='changed'} }

