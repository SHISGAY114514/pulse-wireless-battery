<#
Observe an already-running portable PULSE, including its bootloader.
Use the same interval, devices and panel state for both measurements.
#>
param(
    [ValidateRange(1, 3600)][int]$Seconds = 185,
    [string]$Executable = (Join-Path $PSScriptRoot '..\..\PULSE.exe')
)
$ErrorActionPreference = 'Stop'
$target = (Resolve-Path -LiteralPath $Executable).Path
$processes = @(Get-Process -Name ([IO.Path]::GetFileNameWithoutExtension($target)) |
    Where-Object { $_.Path -eq $target })
if (!$processes.Count) { throw "PULSE is not running at $target" }
if (-not ('PulseMetrics' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class PulseMetrics {
    [DllImport("kernel32.dll", SetLastError=true)]
    public static extern bool QueryProcessCycleTime(IntPtr process, out ulong cycles);
}
'@
}
function Read-PulseSample {
    $cpu = $cycles = $ws = $private = $handles = 0
    foreach ($p in $processes) {
        $p.Refresh()
        if ($p.HasExited) { throw "PULSE exited during measurement" }
        [UInt64]$c = 0
        if (![PulseMetrics]::QueryProcessCycleTime($p.Handle, [ref]$c)) {
            throw "Cannot read processor cycles"
        }
        $cycles += $c
        $cpu += $p.TotalProcessorTime.TotalMilliseconds
        $ws += $p.WorkingSet64
        $private += $p.PrivateMemorySize64
        $handles += $p.HandleCount
    }
    [pscustomobject]@{CpuMs=$cpu; Cycles=$cycles; WorkingSet=$ws; PrivateBytes=$private; Handles=$handles}
}
$samples = @()
$samples += Read-PulseSample
$timer = [Diagnostics.Stopwatch]::StartNew()
for ($i = 1; $i -le $Seconds; $i++) {
    Start-Sleep -Milliseconds ([Math]::Max(0, [int](1000 * $i - $timer.Elapsed.TotalMilliseconds)))
    $samples += Read-PulseSample
}
$timer.Stop()
$cpu = $samples[-1].CpuMs - $samples[0].CpuMs
$logical = [Environment]::ProcessorCount
[pscustomobject]@{
    Version = [Diagnostics.FileVersionInfo]::GetVersionInfo($target).FileVersion
    Pids = @($processes.Id)
    LogicalProcessors = $logical
    Seconds = [Math]::Round($timer.Elapsed.TotalSeconds, 3)
    CpuMs = $cpu
    CpuPercentOfMachine = [Math]::Round(100 * $cpu / ($timer.Elapsed.TotalMilliseconds * $logical), 6)
    Cycles = $samples[-1].Cycles - $samples[0].Cycles
    AvgWorkingSetMiB = [Math]::Round(($samples | Measure-Object WorkingSet -Average).Average / 1MB, 2)
    MaxSampledWorkingSetMiB = [Math]::Round(($samples | Measure-Object WorkingSet -Maximum).Maximum / 1MB, 2)
    AvgPrivateCommitMiB = [Math]::Round(($samples | Measure-Object PrivateBytes -Average).Average / 1MB, 2)
    HandlesStartEnd = @($samples[0].Handles, $samples[-1].Handles)
} | ConvertTo-Json
