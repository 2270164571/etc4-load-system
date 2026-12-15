param(
    [string]$InputPath = '',
    [string]$OutputPath = '',
    [string]$PairsJson = '',
    [string]$ResultJson = ''
)
$ErrorActionPreference = 'Stop'
$wordApplication = $null
$results = @()

try {
    if ($PairsJson) {
        $raw = Get-Content -LiteralPath $PairsJson -Raw -Encoding UTF8
        $pairs = ConvertFrom-Json -InputObject $raw
        if ($pairs -isnot [System.Array]) { $pairs = @($pairs) }
    } elseif ($InputPath -and $OutputPath) {
        $pairs = @([PSCustomObject]@{ input = $InputPath; output = $OutputPath })
    } else {
        throw 'Either -PairsJson or -InputPath and -OutputPath must be provided.'
    }

    $wordApplication = New-Object -ComObject Word.Application
    $wordApplication.Visible = $false
    $wordApplication.DisplayAlerts = 0

    foreach ($pair in $pairs) {
        $inFile = [string]$pair.input
        $outFile = [string]$pair.output
        $wordDocument = $null
        try {
            $wordDocument = $wordApplication.Documents.Open($inFile, $false, $true)
            $wordDocument.ExportAsFixedFormat($outFile, 17)
            $results += [PSCustomObject]@{ output = $outFile; error = $null }
        } catch {
            $results += [PSCustomObject]@{ output = $outFile; error = $_.Exception.Message }
        } finally {
            if ($null -ne $wordDocument) {
                try { $wordDocument.Close(0) } catch {}
                try { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($wordDocument) } catch {}
            }
        }
    }
} finally {
    if ($null -ne $wordApplication) {
        try { $wordApplication.Quit() } catch {}
        try { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($wordApplication) } catch {}
    }
    if ($ResultJson) {
        $json = ConvertTo-Json -InputObject @($results) -Depth 3
        [System.IO.File]::WriteAllText($ResultJson, $json, [System.Text.UTF8Encoding]::new($false))
    }
}
