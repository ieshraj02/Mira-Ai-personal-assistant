# Assembles build\bundle for the Windows installer. Runs on a GitHub Actions windows runner
# (see .github/workflows/release.yml); needs uv, Node, Rust, MSVC and the runner's PostgreSQL.
#   pwsh installer/windows/build.ps1
$ErrorActionPreference = 'Stop'
$repo = Resolve-Path "$PSScriptRoot\..\.."
$build = Join-Path $repo 'build'
$bundle = Join-Path $build 'bundle'
if (Test-Path $bundle) { Remove-Item -Recurse -Force $bundle }
New-Item -ItemType Directory -Force $bundle | Out-Null

# 1. Portable Python 3.13 (python-build-standalone, relocatable) with every server dependency,
#    including the free local voice (Piper + faster-whisper).
$pyRoot = Join-Path $build 'pyinst'
uv python install 3.13 --install-dir $pyRoot
if ($LASTEXITCODE) { throw 'uv python install failed' }
$pyExe = Get-ChildItem $pyRoot -Recurse -Filter python.exe | Select-Object -First 1
Copy-Item -Recurse $pyExe.Directory.FullName (Join-Path $bundle 'python')
$python = Join-Path $bundle 'python\python.exe'
Push-Location (Join-Path $repo 'backend')
uv export --frozen --no-dev --extra local-voice --no-hashes --no-emit-project -o (Join-Path $build 'requirements.txt')
if ($LASTEXITCODE) { throw 'uv export failed' }
Pop-Location
uv pip install --python $python --break-system-packages -r (Join-Path $build 'requirements.txt')
if ($LASTEXITCODE) { throw 'installing server dependencies failed' }

# 2. The server and the built web app.
$backend = Join-Path $bundle 'backend'
New-Item -ItemType Directory -Force $backend | Out-Null
foreach ($p in 'app', 'alembic', 'alembic.ini', 'pyproject.toml') {
  Copy-Item -Recurse (Join-Path $repo "backend\$p") $backend
}
Get-ChildItem $backend -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
Copy-Item -Recurse (Join-Path $repo 'frontend\dist') (Join-Path $bundle 'web')

# 3. PostgreSQL (the runner's own copy) with pgvector built for it. Only what MIRA needs.
$pgRoot = $env:PGROOT
if (-not $pgRoot) { $pgRoot = (Get-ChildItem 'C:\Program Files\PostgreSQL' | Sort-Object Name | Select-Object -Last 1).FullName }
Write-Host "PostgreSQL from $pgRoot"
$pgvector = Join-Path $build 'pgvector'
if (-not (Test-Path $pgvector)) {
  git clone --depth 1 --branch v0.8.7 https://github.com/pgvector/pgvector.git $pgvector
}
Push-Location $pgvector
$env:PGROOT = $pgRoot
nmake /NOLOGO /F Makefile.win
if ($LASTEXITCODE) { throw 'pgvector build failed' }
nmake /NOLOGO /F Makefile.win install
if ($LASTEXITCODE) { throw 'pgvector install failed' }
Pop-Location
$pg = Join-Path $bundle 'pgsql'
New-Item -ItemType Directory -Force $pg | Out-Null
foreach ($d in 'bin', 'lib', 'share') { Copy-Item -Recurse (Join-Path $pgRoot $d) $pg }
Get-ChildItem $pg -Recurse -Include *.pdb | Remove-Item -Force
foreach ($d in 'bin\pgAdmin 4', 'share\doc', 'share\locale') {
  $x = Join-Path $pg $d; if (Test-Path $x) { Remove-Item -Recurse -Force $x }
}
if (-not (Test-Path (Join-Path $pg 'share\extension\vector.control'))) { throw 'pgvector missing from bundle' }

# 4. Desktop app (Tauri) as MIRA.exe, and the launcher.
Push-Location (Join-Path $repo 'desktop')
npm ci
npx tauri build --no-bundle
if ($LASTEXITCODE) { throw 'desktop build failed' }
Pop-Location
Copy-Item (Join-Path $repo 'desktop\src-tauri\target\release\mira-desktop.exe') (Join-Path $bundle 'MIRA.exe')
Copy-Item (Join-Path $PSScriptRoot 'launcher.py') $bundle
Copy-Item (Join-Path $repo 'LICENSE*') $bundle -ErrorAction SilentlyContinue

$size = (Get-ChildItem $bundle -Recurse | Measure-Object Length -Sum).Sum / 1MB
Write-Host ("Bundle ready: {0:N0} MB" -f $size)
