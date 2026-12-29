param([Parameter(Mandatory=$true)][string]$BuildRoot)
$ErrorActionPreference = 'Stop'
$sourceRoot = Split-Path -Parent $PSScriptRoot
$BuildRoot = [IO.Path]::GetFullPath($BuildRoot)
$downloads = Join-Path $BuildRoot 'downloads'
$stage = Join-Path $BuildRoot ('stage-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $BuildRoot,$downloads,$stage,(Join-Path $stage 'app'),(Join-Path $stage 'packages') -Force | Out-Null
$lock = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'runtimes.lock.json') -Raw -Encoding utf8 | ConvertFrom-Json
foreach ($asset in $lock.runtimes) {
    $path = Join-Path $downloads $asset.archive
    if (-not (Test-Path -LiteralPath $path)) {
        Write-Host ('Downloading ' + $asset.name)
        Invoke-WebRequest -Uri $asset.url -OutFile $path -UseBasicParsing -TimeoutSec 300
    }
    if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLower() -ne $asset.sha256) {
        throw ('Runtime checksum mismatch: ' + $asset.name)
    }
}
$compilerFolder = Join-Path $BuildRoot 'inno-setup'
$compiler = Join-Path $compilerFolder 'ISCC.exe'
if (-not (Test-Path -LiteralPath $compiler)) {
    $compilerSetup = Join-Path $downloads 'innosetup-6.7.4.exe'
    if (-not (Test-Path -LiteralPath $compilerSetup)) {
        Invoke-WebRequest 'https://github.com/jrsoftware/issrc/releases/download/is-6_7_4/innosetup-6.7.4.exe' -OutFile $compilerSetup -UseBasicParsing -TimeoutSec 120
    }
    if ((Get-FileHash -LiteralPath $compilerSetup).Hash.ToLower() -ne 'a549929319f9120716677c685535ca4671e4b937b5fdc87e2585f32d8eb30e8c') {
        throw 'Installer compiler checksum mismatch.'
    }
    $compilerProcess = Start-Process -FilePath $compilerSetup -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/CURRENTUSER','/NOICONS',('/DIR="' + $compilerFolder + '"')) -WindowStyle Hidden -Wait -PassThru
    if ($compilerProcess.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $compiler)) { throw 'Could not install the private build compiler.' }
}
# Keep source selection explicit: no working-tree data, credentials or Git history.
$appFiles = @('server.py','repository.py','jobs.py','worker.py','highlights.py','wukong.py','canvases.py','desktop_entry.py')
foreach ($name in $appFiles) { Copy-Item -LiteralPath (Join-Path $sourceRoot $name) -Destination (Join-Path $stage 'app') }
New-Item -ItemType Directory -Path (Join-Path $stage 'app\web') -Force | Out-Null
Get-ChildItem -LiteralPath (Join-Path $sourceRoot 'web') -File | Where-Object Extension -in '.html','.css','.js' | Copy-Item -Destination (Join-Path $stage 'app\web')
foreach ($name in @('LICENSE','README.md','WINDOWS.md','THIRD_PARTY_NOTICES.md')) {
    Copy-Item -LiteralPath (Join-Path $sourceRoot $name) -Destination $stage
}
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'runtimes.lock.json') -Destination $stage
$wheelLock = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'python-wheels.lock.json') -Raw -Encoding utf8 | ConvertFrom-Json
$wheelFiles = @()
$hashedRequirements = @()
foreach ($wheel in $wheelLock.wheels) {
    $wheelName = [IO.Path]::GetFileName(([uri]$wheel.url).AbsolutePath)
    $wheelPath = Join-Path $downloads $wheelName
    if (-not (Test-Path -LiteralPath $wheelPath)) { Invoke-WebRequest $wheel.url -OutFile $wheelPath -UseBasicParsing -TimeoutSec 120 }
    if ((Get-FileHash -LiteralPath $wheelPath).Hash.ToLower() -ne $wheel.sha256) { throw ('Wheel checksum mismatch: ' + $wheel.name) }
    $wheelFiles += $wheelPath
    $hashedRequirements += ($wheel.name + '==' + $wheel.version + ' --hash=sha256:' + $wheel.sha256)
}
$hashedRequirementsPath = Join-Path $BuildRoot 'python-requirements.lock.txt'
[IO.File]::WriteAllLines($hashedRequirementsPath,$hashedRequirements,[Text.Encoding]::ASCII)
python -B -m pip install --disable-pip-version-check --no-input --no-index --no-deps --require-hashes --find-links $downloads --only-binary=:all: --platform win_amd64 --implementation cp --python-version 3.14 --abi cp314 --no-compile --target (Join-Path $stage 'packages') --report (Join-Path $BuildRoot 'python-packages-report.json') -r $hashedRequirementsPath
if ($LASTEXITCODE -ne 0) { throw 'Could not assemble Windows Python dependencies.' }
$packageReportPath = Join-Path $BuildRoot 'python-packages-report.json'
$packageReport = Get-Content -LiteralPath $packageReportPath -Raw -Encoding utf8 | ConvertFrom-Json
foreach ($installedPackage in $packageReport.install) {
    $lockedWheel = $wheelLock.wheels | Where-Object { $_.name -eq $installedPackage.metadata.name } | Select-Object -First 1
    if (-not $lockedWheel -or $installedPackage.download_info.archive_info.hashes.sha256 -ne $lockedWheel.sha256) { throw 'Packaged wheel differs from the lock file.' }
    $installedPackage.download_info.url = $lockedWheel.url
}
$packageReport | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath $packageReportPath -Encoding utf8
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& $csc /nologo /target:winexe /platform:x64 /optimize+ ('/out:' + (Join-Path $stage 'ClipForge.exe')) /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:System.Web.Extensions.dll /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll (Join-Path $PSScriptRoot 'Launcher.cs') (Join-Path $PSScriptRoot 'Provision.cs')
if ($LASTEXITCODE -ne 0) { throw 'Desktop launcher compilation failed.' }
$generated = [Collections.Generic.List[string]]::new()
$generated.Add('procedure AddRuntimes;')
$generated.Add('begin')
$generated.Add('  SetArrayLength(Runtimes, ' + $lock.runtimes.Count + ');')
for ($i=0; $i -lt $lock.runtimes.Count; $i++) {
    foreach ($field in @('Name','URL','Archive','SHA256')) {
        $value = [string]$lock.runtimes[$i].$field
        if ($value.Contains("'")) { throw 'Unexpected quote in runtime manifest.' }
        $generated.Add(('  Runtimes[{0}].{1} := ''{2}'';' -f $i,$field,$value))
    }
}
$generated.Add('end;')
[IO.File]::WriteAllLines((Join-Path $BuildRoot 'RuntimeDownloads.iss'),$generated,[Text.Encoding]::UTF8)
& $compiler /Qp ('/DStageDir=' + $stage) ('/DBuildDir=' + $BuildRoot) (Join-Path $PSScriptRoot 'ClipForge.iss')
if ($LASTEXITCODE -ne 0) { throw 'Windows installer compilation failed.' }
Get-Item -LiteralPath (Join-Path $BuildRoot 'output\ClipForge-0.5.0-beta.1-windows-x64-setup.exe') | Select-Object FullName,Length
