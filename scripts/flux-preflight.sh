#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(git rev-parse --show-toplevel)"
cd "$ROOT_DIR"

INCLUDE_ARCHIVE=false
if [[ "${1:-}" == "--include-archive" ]]; then
  INCLUDE_ARCHIVE=true
fi

require_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "[flux-preflight] Missing required command: $1" >&2
    exit 1
  fi
}

require_cmd flux
require_cmd uv

if [[ "$INCLUDE_ARCHIVE" == true ]]; then
  mapfile -t KS_FILES < <(find kubernetes -type f -name 'ks.yaml' | sort)
else
  mapfile -t KS_FILES < <(find kubernetes -type f -name 'ks.yaml' -not -path 'kubernetes/_archive/*' | sort)
fi

if [[ "${#KS_FILES[@]}" -eq 0 ]]; then
  echo "[flux-preflight] No ks.yaml files found."
  exit 0
fi

entries="$(
  uv run --no-project --quiet --with pyyaml python - "${KS_FILES[@]}" <<'PY'
import sys
from pathlib import Path

import yaml

failed = False
for ks_file in sys.argv[1:]:
    try:
        with Path(ks_file).open("r", encoding="utf-8") as handle:
            docs = list(yaml.safe_load_all(handle))
    except yaml.YAMLError as exc:
        print(f"[flux-preflight] [ERROR] Failed to parse YAML in {ks_file}: {exc}", file=sys.stderr)
        failed = True
        continue

    for doc in docs:
        if not isinstance(doc, dict):
            continue
        api_version = doc.get("apiVersion") or ""
        if doc.get("kind") != "Kustomization" or not str(api_version).startswith(
            "kustomize.toolkit.fluxcd.io/"
        ):
            continue
        metadata = doc.get("metadata") or {}
        spec = doc.get("spec") or {}
        name = metadata.get("name") or ""
        namespace = metadata.get("namespace") or "flux-system"
        path = spec.get("path") or ""
        print(f"{ks_file}\t{name}\t{namespace}\t{path}")

if failed:
    sys.exit(1)
PY
)"

failures=0
count=0

while IFS=$'\t' read -r file name namespace path; do
  [[ -z "$name" || -z "$path" ]] && continue

  count=$((count + 1))
  echo "[flux-preflight] Building $namespace/$name from $file"

  if ! flux -n "$namespace" build kustomization "$name" \
    --path "$path" \
    --kustomization-file "$file" \
    --dry-run >/dev/null; then
    echo "  [ERROR] flux build failed for $namespace/$name"
    failures=1
  fi
done <<< "$entries"

if [[ "$count" -eq 0 ]]; then
  echo "[flux-preflight] No Flux Kustomization objects found in ks.yaml files."
  exit 0
fi

if [[ "$failures" -ne 0 ]]; then
  echo "[flux-preflight] Failed ($count Kustomization object(s) checked)."
  exit 1
fi

echo "[flux-preflight] OK ($count Kustomization object(s) checked)."
