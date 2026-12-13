# Source from the d01 root in a local shell.
export D01_MODE="${D01_MODE:-local}"
export APP_ENV="${APP_ENV:-development}"
export NEXT_TELEMETRY_DISABLED=1
export PYTHONDONTWRITEBYTECODE=1
export D01_RUNTIME="${D01_RUNTIME:-$PWD/.runtime}"
export D01_SOCKET="${D01_SOCKET:-/tmp/atelier-$(id -u)-$(echo "$D01_RUNTIME" | shasum | cut -c1-10)}"
export D01_OBJECTS="${D01_OBJECTS:-$D01_RUNTIME/objects}"
export PATH="$PWD/.venv/bin:$PATH"
if [ -x "$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node" ]; then
  export PATH="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PATH"
fi
