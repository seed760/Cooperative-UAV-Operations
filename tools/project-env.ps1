# Dot-source this file in a project PowerShell session. No system settings change.
$projectCache = Join-Path (Split-Path -Parent $PSScriptRoot) 'cache'
$cacheFolders = @{
    TEMP = 'tmp'
    TMP = 'tmp'
    TMPDIR = 'tmp'
    PIP_CACHE_DIR = 'pip'
    UV_CACHE_DIR = 'uv'
    MPLCONFIGDIR = 'matplotlib'
    npm_config_cache = 'npm'
    PYTHONPYCACHEPREFIX = 'pycache'
}
foreach ($entry in $cacheFolders.GetEnumerator()) {
    $folder = Join-Path $projectCache $entry.Value
    [System.IO.Directory]::CreateDirectory($folder) | Out-Null
    [System.Environment]::SetEnvironmentVariable($entry.Key, $folder, 'Process')
}
