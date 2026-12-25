param(
    [Parameter(Position = 0)]
    [ValidateSet("help", "software", "stress", "icarus", "xsim", "vivado", "reverify", "check")]
    [string]$Action = "help",
    [ValidateSet("all", "k_mid_pre", "k_direct4")]
    [string]$Target = "all"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
$Py = "python"

function Show-Help {
    @"
Phase 4C reproduction entry (run from package root)

  .\run.ps1 software              Recompute the 200+96 software matrix and summaries.
  .\run.ps1 stress                Regenerate the frozen 96-case stress input deterministically.
  .\run.ps1 icarus                Run Icarus all200 stream, joint mid->tile4, controls, direct.
  .\run.ps1 xsim                  Run XSim cross-run cases (sample wdb kept).
  .\run.ps1 vivado -Target all    Run Vivado 2018.1 OOC for k_mid_pre and k_direct4.
  .\run.ps1 reverify              Verify manifest, rerun software summary and one joint frame.
  .\run.ps1 check                 Verify manifest.sha256 only.

Environment overrides used by the scripts:
  FA4C_VIVADO_BIN   directory containing vivado.bat (default D:/Xilinx/Vivado/2018.1/bin)
  FA4C_VIVADO_WORK  short work directory for Vivado OOC runs
  FA4C_XSIM_WORK    short work directory for XSim runs
Icarus runs through WSL (wsl.exe -e bash -lc ...).
"@
}

switch ($Action) {
    "help"     { Show-Help; exit 0 }
    "software" { & $Py "scripts/phase4c/matrix4c.py"; exit $LASTEXITCODE }
    "stress"   { & $Py "scripts/phase4c/gen_stress.py"; exit $LASTEXITCODE }
    "icarus"   { & $Py "scripts/phase4c/run_icarus.py" --only all; exit $LASTEXITCODE }
    "xsim"     { & $Py "scripts/phase4c/xsim_runner4c.py"; exit $LASTEXITCODE }
    "vivado"   { & $Py "scripts/phase4c/vivado4c.py" --target $Target; exit $LASTEXITCODE }
    "reverify" { & $Py "scripts/phase4c/reverify_checks.py"; exit $LASTEXITCODE }
    "check"    { & $Py "scripts/phase4c/verify_manifest.py"; exit $LASTEXITCODE }
    default    { Show-Help; exit 0 }
}
