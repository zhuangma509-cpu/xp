param(
    [ValidateSet('check','software','icarus','xsim','xsim-quick','vivado','reverify','all','mutation','figures','help')]
    [string]$Action = 'check',
    [ValidateSet('enc8','dot1','tile4','dot0','dot2','dot_ref','dot_qkv0','tile8','tile8_full')]
    [string]$Target = 'tile4',
    [switch]$Tile8Full,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8 = '1'
$Python = if ($env:FA4B_PYTHON) { $env:FA4B_PYTHON } else { 'python' }

function Invoke-Py {
    param([string[]]$PyArgs)
    Write-Host ">> $Python $($PyArgs -join ' ')"
    & $Python -X utf8 @PyArgs
    if ($LASTEXITCODE -ne 0) {
        throw "command failed with exit code $LASTEXITCODE"
    }
}

function Invoke-Check {
    if (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'manifest.sha256')) {
        Invoke-Py @('scripts/phase4b/verify_manifest.py')
    }
    Invoke-Py @('handoff/qa4b/check.py', 'results')
}

function Show-Help {
    Write-Host @'
Phase 4B reproduction entry (run from any directory; paths are relative to this script).
  -Action check      [default] verify manifest.sha256 + official NumPy checker (~2-5 s)
  -Action software   rebuild 15x200 software matrix with NumPy + checker (~15-60 s)
  -Action icarus     Icarus enc8 65536 + dot0/1/2 all phases + tile4/8 datasets + controls (~1-3 min)
  -Action xsim       full 5 modules x 5 samples x 2 modes x 2 paces Icarus+XSim combos (~10-20 min)
  -Action xsim-quick dot1/tile4 x sample/fresh_near_00 x direct/mid x pace0 subset (~1-2 min)
  -Action vivado     single target OOC synth+route via Vivado 2018.1; -Target enc8|dot1|tile4|dot0|dot2|dot_ref|dot_qkv0|tile8 (~4-5 min each)
                     For tile8 add -Tile8Full for the one default full implementation attempt (~8-12 min)
  -Action reverify   clean rebuild: software + Icarus enc8/controls + XSim subset + official checker (~2-4 min)
                     Run in an extracted copy if you want to preserve the shipped full combo reports.
  -Action all        same as reverify
  -Action mutation   isolated negative mutations (formal RTL restored, not synthesized; ~1 min)
  -Action figures    regenerate figures CSV/SVG/PNG data using matplotlib (~10-20 s)
Exit code 0 = all requested steps passed; nonzero = failure. Overrides: FA4B_PYTHON, FA4B_WORK_ROOT, FA4B_VIVADO_BIN.
'@
}

try {
    switch ($Action) {
        'help' { Show-Help }
        'check' { Invoke-Check }
        'software' {
            Invoke-Py @('scripts/matrix4b.py', 'full')
            Invoke-Check
        }
        'icarus' {
            Invoke-Py @('scripts/phase4b/enc_driver.py')
            Invoke-Py @('scripts/phase4b/dot_driver.py', '--phase', 'all')
            Invoke-Py @('scripts/phase4b/tile_driver.py', '--n', '4')
            Invoke-Py @('scripts/phase4b/tile_driver.py', '--n', '8')
            Invoke-Py @('scripts/phase4b/ctrl_driver.py')
            Invoke-Py @('handoff/qa4b/check.py', 'results')
        }
        'xsim' {
            Invoke-Py @('scripts/phase4b/combo_driver.py')
        }
        'xsim-quick' {
            Invoke-Py @('scripts/phase4b/combo_driver.py', '--sims', 'icarus,xsim', '--modules', 'dot1,tile4', '--samples', 'sample,fresh_near_00', '--modes', 'direct,mid', '--paces', '0')
        }
        'vivado' {
            $t = $Target
            $extra = @('--only', $t, '--workers', '1')
            if ($t -eq 'tile8_full') {
                $t = 'tile8'
                $extra = @('--only', $t, '--workers', '1', '--tile8-full')
            } elseif ($t -eq 'tile8' -and $Tile8Full) {
                $extra = @('--only', 'tile8', '--workers', '1', '--tile8-full')
            }
            if ($Force) { $extra += '--force' }
            Invoke-Py (@('scripts/phase4b/vivado4b.py') + $extra)
        }
        'reverify' {
            Invoke-Py @('scripts/phase4b/reverify_checks.py')
        }
        'all' {
            Invoke-Py @('scripts/phase4b/reverify_checks.py')
        }
        'mutation' {
            Invoke-Py @('scripts/phase4b/mutation_test.py')
        }
        'figures' {
            Invoke-Py @('scripts/phase4b/make_figure_data.py')
            Invoke-Py @('figures/rebuild_figures.py')
        }
    }
    exit 0
} catch {
    Write-Error $_
    exit 1
}
