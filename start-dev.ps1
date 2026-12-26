param(
    [string] $Python,
    [string] $QtRoot = 'C:\Qt',
    [string] $QtVersion,
    [string] $MingwKit,
    [ValidateRange(1, 65535)] [int] $Port = 8765,
    [switch] $CreateAdmin,
    [switch] $BuildOnly
)
$ErrorActionPreference = 'Stop'

$backend = Join-Path $PSScriptRoot 'backend'
$client = Join-Path $PSScriptRoot 'client'
$build = Join-Path $PSScriptRoot 'build'
function Find-Tool($preferred, $name) {
    if (Test-Path -LiteralPath $preferred -PathType Leaf) {
        return (Resolve-Path -LiteralPath $preferred).ProviderPath
    }
    $tool = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (!$tool) { throw "Install $name or add it to PATH. Checked: $preferred" }
    return $tool.Source
}

if (!$BuildOnly) {
    if (!$Python) { $Python = Find-Tool (Join-Path $PSScriptRoot '.venv\Scripts\python.exe') 'python.exe' }
    $Python = (Resolve-Path -LiteralPath $Python).ProviderPath
}
$QtRoot = (Resolve-Path -LiteralPath $QtRoot).ProviderPath
if (!$QtVersion) {
    $QtVersion = Get-ChildItem -LiteralPath $QtRoot -Directory | Where-Object {
        $_.Name -match '^6\.\d+\.\d+$' -and [version]$_.Name -ge [version]'6.2' -and
        (Test-Path -LiteralPath (Join-Path $_.FullName 'mingw_64\lib\cmake\Qt6Charts\Qt6ChartsConfig.cmake'))
    } | Sort-Object { [version]$_.Name } -Descending | Select-Object -First 1 -ExpandProperty Name
    if (!$QtVersion) { throw "Install Qt 6.2+ MinGW 64-bit with Qt Charts under $QtRoot, or specify -QtRoot and -QtVersion." }
}
$qt = Join-Path $QtRoot "$QtVersion\mingw_64"
if (!(Test-Path -LiteralPath "$qt\bin\Qt6Charts.dll")) { throw "Missing Qt Charts: $qt" }
$tools = Join-Path $QtRoot 'Tools'
$cmake = Find-Tool "$tools\CMake_64\bin\cmake.exe" 'cmake.exe'
$ninja = Find-Tool "$tools\Ninja\ninja.exe" 'ninja.exe'
if ($MingwKit) {
    $gxx = (Resolve-Path -LiteralPath "$tools\$MingwKit\bin\g++.exe").ProviderPath
} else {
    $gxx = Find-Tool "$tools\mingw1310_64\bin\g++.exe" 'g++.exe'
}
Write-Host "Qt $QtVersion | $gxx | $cmake | $ninja"
$sha = [System.Security.Cryptography.SHA256]::Create()
try {
    $toolchain = "$PSScriptRoot|$qt|$gxx|$ninja|$cmake"
    $repoHash = $sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($toolchain))
} finally {
    $sha.Dispose()
}
$key = ([BitConverter]::ToString($repoHash) -replace '-', '').Substring(0, 16)
$scratch = Join-Path $env:TEMP "smartlab-qt-$key"
$qtSource = Join-Path $scratch 'source'
$qtBuild = Join-Path $scratch 'release'
[IO.Directory]::CreateDirectory($qtSource) | Out-Null
[IO.Directory]::CreateDirectory($build) | Out-Null
Copy-Item -LiteralPath (Join-Path $client 'CMakeLists.txt'), (Join-Path $client 'src'), (Join-Path $client 'qml'), (Join-Path $client 'assets') -Destination $qtSource -Recurse -Force
$oldPath = $env:Path
$oldPythonUtf8 = $env:PYTHONUTF8
$env:Path = "$qt\bin;$(Split-Path $gxx);$(Split-Path $ninja);$oldPath"
$env:PYTHONUTF8 = '1'
try {
    if (!$BuildOnly) {
        & $Python -B -c 'import fastapi, uvicorn, sqlalchemy, jwt, openpyxl, tzdata'
        if ($LASTEXITCODE -ne 0) { throw "Install backend dependencies: $Python -m pip install -r $backend\requirements.txt" }
    }

    Push-Location -LiteralPath $scratch
    try {
        & $cmake -S $qtSource -B $qtBuild -G Ninja "-DCMAKE_PREFIX_PATH=$qt" "-DCMAKE_MAKE_PROGRAM=$ninja" "-DCMAKE_CXX_COMPILER=$gxx" '-DCMAKE_BUILD_TYPE=Release'
        if ($LASTEXITCODE -ne 0) { throw 'CMake configuration failed.' }
        & $cmake --build $qtBuild
        if ($LASTEXITCODE -ne 0) { throw 'Qt client build failed.' }
    } finally {
        Pop-Location
    }
    $executable = Join-Path $build 'SmartLab.exe'
    Copy-Item -LiteralPath (Join-Path $qtBuild 'SmartLab.exe') -Destination $executable -Force
    if ($BuildOnly) {
        Write-Output $executable
        return
    }

    Push-Location -LiteralPath $backend
    try {
        if ($CreateAdmin) {
            & $Python -B -m app.seed_admin
            if ($LASTEXITCODE -ne 0) { throw 'Administrator initialization failed.' }
        }
        & $Python -B -m app.dev --client (Join-Path $qtBuild 'SmartLab.exe') --port $Port
        if ($LASTEXITCODE -ne 0) { throw 'SmartLab stopped with an error.' }
    } finally {
        Pop-Location
    }
} finally {
    $env:Path = $oldPath
    $env:PYTHONUTF8 = $oldPythonUtf8
}
