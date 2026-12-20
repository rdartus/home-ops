#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(git rev-parse --show-toplevel)"
cd "$ROOT_DIR"

MODE="staged"
if [[ "${1:-}" == "--all" ]]; then
  MODE="all"
fi

require_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "[kustomization-check] Missing required command: $1" >&2
    exit 1
  fi
}

require_cmd uv
require_cmd kubectl

collect_kustomizations() {
  if [[ "$MODE" == "all" ]]; then
    find kubernetes -type f -name 'kustomization.yaml' | sort
  else
    git diff --cached --name-only --diff-filter=ACMR \
      | grep -E '(^|/)kustomization\.yaml$' || true
  fi
}

mapfile -t KUSTOMIZATION_FILES < <(collect_kustomizations)

if [[ "${#KUSTOMIZATION_FILES[@]}" -eq 0 ]]; then
  echo "[kustomization-check] No kustomization.yaml files to validate ($MODE mode)."
  exit 0
fi

failures=0
checked="${#KUSTOMIZATION_FILES[@]}"

if ! uv run --no-project --quiet --with pyyaml python - "${KUSTOMIZATION_FILES[@]}" <<'PY'
import sys
from pathlib import Path

import yaml

LIST_FIELDS = (
    "resources",
    "components",
    "crds",
    "configurations",
    "generators",
    "patchesStrategicMerge",
)
GENERATOR_FIELDS = ("configMapGenerator", "secretGenerator")


def extract_refs(doc):
    if not isinstance(doc, dict):
        return []
    refs = []
    for field in LIST_FIELDS:
        items = doc.get(field)
        if items is None:
            continue
        if isinstance(items, list):
            for item in items:
                if isinstance(item, str):
                    refs.append(item)
    patches = doc.get("patches")
    if isinstance(patches, list):
        for patch in patches:
            if isinstance(patch, dict):
                path = patch.get("path")
                if isinstance(path, str) and path:
                    refs.append(path)
    for field in GENERATOR_FIELDS:
        gens = doc.get(field)
        if isinstance(gens, list):
            for gen in gens:
                if isinstance(gen, dict):
                    files = gen.get("files")
                    if isinstance(files, list):
                        for item in files:
                            if isinstance(item, str):
                                refs.append(item)
    return refs


failed = False
for kf in sys.argv[1:]:
    path = Path(kf)
    if not path.is_file():
        print(f"[kustomization-check] Missing file in index/worktree: {kf}")
        failed = True
        continue

    base_dir = path.parent
    print(f"[kustomization-check] Checking references in {kf}")
    try:
        with path.open("r", encoding="utf-8") as handle:
            docs = list(yaml.safe_load_all(handle))
    except yaml.YAMLError as exc:
        print(f"  [ERROR] Failed to parse YAML in {kf}: {exc}", file=sys.stderr)
        failed = True
        continue

    for doc in docs:
        for ref in extract_refs(doc):
            if not ref:
                continue
            if "=" in ref:
                ref = ref.split("=", 1)[1]
            # Skip remote references
            if "://" in ref or ref.startswith("git::"):
                continue
            if ref.startswith("./"):
                ref = ref[2:]
            if not Path(f"{base_dir}/{ref}").exists():
                print(f"  [MISSING] {ref}")
                failed = True

sys.exit(1 if failed else 0)
PY
then
  failures=1
fi

for kf in "${KUSTOMIZATION_FILES[@]}"; do
  if [[ ! -f "$kf" ]]; then
    continue
  fi

  base_dir="$(dirname "$kf")"
  echo "[kustomization-check] Rendering $base_dir with kubectl kustomize"
  if ! kubectl kustomize "$base_dir" >/dev/null; then
    echo "  [ERROR] kubectl kustomize failed for $base_dir"
    failures=1
  fi
done

if [[ "$failures" -ne 0 ]]; then
  echo "[kustomization-check] Validation failed."
  exit 1
fi

echo "[kustomization-check] Validation passed for $checked file(s)."
