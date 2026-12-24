param(
  [Parameter(Mandatory=$true)][string]$ArchiveName
)
$ErrorActionPreference = "Stop"
$parts = Get-ChildItem -File -Filter "$ArchiveName.part*" | Sort-Object Name
if ($parts.Count -eq 0) { throw "No parts found for $ArchiveName" }
$expected = 1
foreach ($part in $parts) {
  if ($part.Name -ne ("{0}.part{1:D3}" -f $ArchiveName, $expected)) {
    throw "Missing part $expected. Keep every numbered part in this folder."
  }
  $expected++
}
$out = [System.IO.File]::Open((Join-Path (Get-Location) $ArchiveName), [System.IO.FileMode]::Create)
try {
  foreach ($part in $parts) {
    $input = [System.IO.File]::OpenRead($part.FullName)
    try { $input.CopyTo($out) } finally { $input.Dispose() }
  }
} finally { $out.Dispose() }
Write-Host "Joined $ArchiveName"
