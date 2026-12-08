# Start llama.cpp's server for the `local` backend. Needs LLAMA_SERVER_BIN and LLAMA_MODEL (see .env.example).
Set-Location (Join-Path $PSScriptRoot "..")
if (Test-Path .env) {
  Get-Content .env | Where-Object { $_ -match '^\s*[A-Z_]+=' } | ForEach-Object { $k, $v = $_ -split '=', 2; Set-Item "env:$k" $v }
}
$bin = if ($env:LLAMA_SERVER_BIN) { $env:LLAMA_SERVER_BIN } else { "llama-server" }
$port = if ($env:LLAMA_PORT) { $env:LLAMA_PORT } else { "8081" }
$ngl = if ($env:LLAMA_GPU_LAYERS) { $env:LLAMA_GPU_LAYERS } else { "99" }
& $bin -m $env:LLAMA_MODEL --port $port -c 4096 -ngl $ngl --no-webui
