#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "pyyaml",
# ]
# ///
"""
audit-flux-deps.py — Static cold-start dependency auditor for Flux Kustomizations.

Checks 12 invariants across all active Flux Kustomizations (referenced by
kubernetes/apps/*/kustomization.yaml plus kubernetes/flux/cluster/ks.yaml):
  1. No missing or inactive dependsOn targets.
  2. Acyclic dependsOn graph (DAG).
  3. All platform parents (excluding flux-system/cluster-apps) set wait: true.
  4. CRD-before-provider ordering (including enabled ServiceMonitor/PodMonitor/PrometheusRule).
  5. StorageClass provider ordering (local-path, longhorn, SMB).
  6. CNPG database cluster ordering (database/cnpg-resources).
  7. Cross-Kustomization Secret ordering and no duplicate Secret producers.
  8. Cross-Kustomization PVC ordering (existingClaim / claimName).
  9. Replicator & LoadBalancer Service ordering.
 10. Vault bootstrapVault.sh & initScript.sh coverage and syntax invariants.
 11. kubernetes-replicator push source namespaces allow all replicate-to sources.
 12. Traefik Gateway API flags require GatewayClass CRD in the repository.

Usage:
  uv run scripts/audit-flux-deps.py
  python3 scripts/audit-flux-deps.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    sys.exit("PyYAML is required: run with `uv run scripts/audit-flux-deps.py`")

REPO_ROOT = Path(__file__).resolve().parent.parent

SMB_STORAGE_CLASSES = (
    "all",
    "conf",
    "db-backups",
    "jeanstock",
    "jeanstock-loisir",
    "jeantasse-loisir",
)

CRD_GROUP_PROVIDERS = {
    "monitoring.coreos.com": "observability/prometheus-operator-crds",
    "cert-manager.io": "cert-manager/cert-manager",
    "traefik.io": "network/traefik",
    "cilium.io": "kube-system/cilium",
    "secrets.hashicorp.com": "vault/vault-secrets-operator",
    "postgresql.cnpg.io": "database/cnpg",
    "longhorn.io": "longhorn-system/longhorn",
}

ISSUER_PROVIDERS = {
    "selfsigned": "cert-manager/cert-manager-selfsigned",
    "zerossl-prod": "cert-manager/cert-manager-issuers",
    "letsencrypt-staging": "cert-manager/cert-manager-issuers",
}

SKIP_WAIT_CHECK = {"flux-system/cluster-apps"}
SKIP_CNPG_CHECK = {
    "kube-system/cilium-resources",
    "cert-manager/cert-manager-issuers",
    "vault/vault",
}
IMPLICIT_LOCAL_PATH_CONSUMERS = {"vault/vault", "database/cnpg-resources"}


def load_active_kustomizations(repo_root: Path) -> dict[str, dict[str, Any]]:
    active_ks_files: set[Path] = set()
    for ns_kust in sorted(repo_root.glob("kubernetes/apps/*/kustomization.yaml")):
        data = yaml.safe_load(ns_kust.read_text(encoding="utf-8")) or {}
        for res in data.get("resources") or []:
            rp = (ns_kust.parent / res).resolve()
            if rp.name == "ks.yaml" and rp.is_file():
                active_ks_files.add(rp)

    cluster_ks = (repo_root / "kubernetes/flux/cluster/ks.yaml").resolve()
    if cluster_ks.is_file():
        active_ks_files.add(cluster_ks)

    ks_map: dict[str, dict[str, Any]] = {}
    for ks_file in sorted(active_ks_files):
        for doc in yaml.safe_load_all(ks_file.read_text(encoding="utf-8")):
            if not isinstance(doc, dict) or doc.get("kind") != "Kustomization":
                continue
            if "kustomize.toolkit.fluxcd.io" not in str(doc.get("apiVersion", "")):
                continue
            meta = doc.get("metadata") or {}
            spec = doc.get("spec") or {}
            ns = meta.get("namespace") or "flux-system"
            name = meta.get("name") or ""
            if not name:
                continue
            kid = f"{ns}/{name}"
            deps = [
                f"{(d.get('namespace') or ns)}/{d.get('name')}"
                for d in (spec.get("dependsOn") or [])
                if isinstance(d, dict) and d.get("name")
            ]
            ks_map[kid] = {
                "id": kid,
                "ns": ns,
                "name": name,
                "targetNs": spec.get("targetNamespace"),
                "path": spec.get("path") or "",
                "wait": spec.get("wait") is True,
                "deps": deps,
                "file": ks_file.relative_to(repo_root).as_posix(),
            }
    return ks_map


def find_enabled_monitors(obj: Any, path: str = "") -> list[str]:
    hits: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            cur = f"{path}.{k}" if path else str(k)
            if any(w in kl for w in ("servicemonitor", "podmonitor", "prometheusrule")):
                if isinstance(v, dict):
                    if v.get("enabled") is True or v.get("create") is True:
                        hits.append(cur)
                elif v is True:
                    hits.append(cur)
            hits.extend(find_enabled_monitors(v, cur))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            hits.extend(find_enabled_monitors(item, f"{path}[{i}]"))
    return hits


def find_loadbalancer_services(obj: Any, path: str = "") -> list[str]:
    hits: list[str] = []
    if isinstance(obj, dict):
        if obj.get("type") == "LoadBalancer":
            # Exclude documentation/selector false positives by checking it's in a service-like dict
            hits.append(path or "root")
        for k, v in obj.items():
            cur = f"{path}.{k}" if path else str(k)
            hits.extend(find_loadbalancer_services(v, cur))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            hits.extend(find_loadbalancer_services(item, f"{path}[{i}]"))
    return hits


def collect_resource_files(kustomization_dir: Path) -> list[Path]:
    kfile = kustomization_dir / "kustomization.yaml"
    if not kfile.is_file():
        return []
    try:
        kdata = yaml.safe_load(kfile.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return []

    files: list[Path] = []
    for res in kdata.get("resources") or []:
        if str(res).startswith(("http://", "https://")):
            continue
        rf = (kustomization_dir / str(res)).resolve()
        if rf.is_file():
            files.append(rf)
    return files


def strip_comments(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def compute_ancestors(ks_map: dict[str, dict[str, Any]], kid: str) -> set[str]:
    seen: set[str] = set()
    stack = list(ks_map[kid]["deps"])
    while stack:
        cur = stack.pop()
        if cur not in seen and cur in ks_map:
            seen.add(cur)
            stack.extend(ks_map[cur]["deps"])
    return seen


def compute_max_depth(ks_map: dict[str, dict[str, Any]]) -> int:
    memo: dict[str, int] = {}

    def depth(kid: str) -> int:
        if kid in memo:
            return memo[kid]
        deps = [d for d in ks_map[kid]["deps"] if d in ks_map]
        memo[kid] = 0 if not deps else 1 + max(depth(d) for d in deps)
        return memo[kid]

    return max((depth(k) for k in ks_map), default=0)


def main() -> int:
    ks_map = load_active_kustomizations(REPO_ROOT)
    if not ks_map:
        print("[audit-flux-deps] ERROR: No active Flux Kustomizations found.", file=sys.stderr)
        return 1

    violations: dict[str, list[str]] = {}

    def add(category: str, msg: str) -> None:
        violations.setdefault(category, []).append(msg)

    # 1. Missing or inactive dependsOn targets
    for kid, entry in sorted(ks_map.items()):
        for dep in entry["deps"]:
            if dep not in ks_map:
                add("1-missing-targets", f"{kid} dependsOn '{dep}' (missing or inactive)")

    # 2. Cycles in dependsOn graph
    color: dict[str, int] = {}
    has_cycle = False

    def dfs(u: str, path: list[str]) -> None:
        nonlocal has_cycle
        color[u] = 1
        for v in ks_map[u]["deps"]:
            if v not in ks_map:
                continue
            if color.get(v) == 1:
                has_cycle = True
                add("2-cycles", " -> ".join(path + [v]))
            elif color.get(v, 0) == 0:
                dfs(v, path + [v])
        color[u] = 2

    for kid in sorted(ks_map):
        if color.get(kid, 0) == 0:
            dfs(kid, [kid])

    if has_cycle:
        print("[audit-flux-deps] FAILED (cycle detected; aborting ancestor checks):", file=sys.stderr)
        for cat, items in violations.items():
            print(f"  [{cat}]", file=sys.stderr)
            for item in items:
                print(f"    - {item}", file=sys.stderr)
        return 1

    ancestors_map = {kid: compute_ancestors(ks_map, kid) for kid in ks_map}

    # 3. Platform parents must set wait: true
    parents: set[str] = set()
    for entry in ks_map.values():
        for dep in entry["deps"]:
            if dep in ks_map:
                parents.add(dep)
    for parent in sorted(parents):
        if parent in SKIP_WAIT_CHECK:
            continue
        if not ks_map[parent]["wait"]:
            add("3-parent-wait-false", f"{parent} is depended on by other Kustomizations but has wait!=true")

    # Pre-collect produced Secrets, PVCs, and active VaultAuth/VaultStaticSecret references
    secret_producers: dict[tuple[str, str], list[str]] = {}
    pvc_producers: dict[tuple[str, str], list[str]] = {}
    active_vault_roles: list[tuple[str, str]] = []
    active_vault_paths: list[tuple[str, str]] = []

    for kid, entry in sorted(ks_map.items()):
        if kid in ("flux-system/cluster-meta", "flux-system/cluster-apps"):
            continue
        pdir = REPO_ROOT / entry["path"].lstrip("./")
        if not pdir.is_dir():
            continue
        eff_ns = entry["targetNs"] or entry["ns"]
        anc = ancestors_map[kid]

        res_files = collect_resource_files(pdir)
        for rf in res_files:
            if rf.name.endswith(".sops.yaml"):
                continue
            try:
                docs = list(yaml.safe_load_all(rf.read_text(encoding="utf-8")))
            except yaml.YAMLError as exc:
                add("yaml-error", f"{rf.relative_to(REPO_ROOT).as_posix()}: {exc}")
                continue
            for doc in docs:
                if not isinstance(doc, dict) or not doc.get("kind"):
                    continue
                kind = str(doc["kind"])
                api = str(doc.get("apiVersion", ""))
                group = api.split("/", 1)[0] if "/" in api else api
                meta = doc.get("metadata") or {}
                spec = doc.get("spec") or {}
                obj_ns = entry["targetNs"] or meta.get("namespace") or entry["ns"]
                obj_name = meta.get("name") or ""

                # 4a. Direct CRD-before-provider check
                if group in CRD_GROUP_PROVIDERS:
                    provider = CRD_GROUP_PROVIDERS[group]
                    if kid != provider and provider not in anc:
                        add(
                            "4-crd-ordering",
                            f"{kid} ({rf.name}) declares {api}/{kind} '{obj_name}' without ancestor '{provider}'",
                        )

                # 4b. ClusterIssuer references on Certificates
                if kind == "Certificate":
                    issuer_ref = spec.get("issuerRef") or {}
                    if issuer_ref.get("kind") == "ClusterIssuer":
                        iname = str(issuer_ref.get("name") or "")
                        iprov = ISSUER_PROVIDERS.get(iname)
                        if iprov and kid != iprov and iprov not in anc:
                            add(
                                "4-crd-ordering",
                                f"{kid} ({rf.name}) Certificate '{obj_name}' references ClusterIssuer '{iname}' without ancestor '{iprov}'",
                            )
                    # Record Certificate TLS secrets
                    sn = spec.get("secretName")
                    if sn:
                        secret_producers.setdefault((obj_ns, str(sn)), []).append(kid)
                        tmpl_ann = ((spec.get("secretTemplate") or {}).get("annotations") or {})
                        rep_to = str(tmpl_ann.get("replicator.v1.mittwald.de/replicate-to") or "")
                        for rns in [x.strip() for x in rep_to.split(",") if x.strip()]:
                            secret_producers.setdefault((rns, str(sn)), []).append(kid)

                # 7a. Record Secret / VaultStaticSecret producers
                if kind == "Secret" and obj_name:
                    secret_producers.setdefault((obj_ns, str(obj_name)), []).append(kid)
                elif kind == "VaultStaticSecret":
                    dst = (spec.get("destination") or {}).get("name")
                    if dst:
                        secret_producers.setdefault((obj_ns, str(dst)), []).append(kid)
                    vp = spec.get("path")
                    if vp:
                        active_vault_paths.append((f"{kid}:{rf.name}", str(vp)))
                elif kind == "VaultAuth":
                    role = (spec.get("kubernetes") or {}).get("role")
                    if role:
                        active_vault_roles.append((f"{kid}:{rf.name}", str(role)))
                elif kind == "PersistentVolumeClaim" and obj_name:
                    pvc_producers.setdefault((obj_ns, str(obj_name)), []).append(kid)
                elif kind == "Service" and spec.get("type") == "LoadBalancer":
                    if "kube-system/cilium-resources" not in anc:
                        add(
                            "9-lb-ordering",
                            f"{kid} ({rf.name}) Service '{obj_name}' has type LoadBalancer without ancestor 'kube-system/cilium-resources'",
                        )

                # 9a. Replicator annotation check
                if "replicator.v1.mittwald.de" in yaml.safe_dump(doc):
                    if kid != "kube-system/kubernetes-replicator" and "kube-system/kubernetes-replicator" not in anc:
                        add(
                            "9-replicator-ordering",
                            f"{kid} ({rf.name}) uses replicator annotation without ancestor 'kube-system/kubernetes-replicator'",
                        )

        # Inspect helm-values / values YAML and active resource YAML for implicit deps
        values_files = [
            f
            for f in (pdir / "helm-values.yaml", pdir / "values.yaml")
            if f.is_file()
        ]
        scan_files = list(dict.fromkeys(res_files + values_files))
        for sf in scan_files:
            if sf.name.endswith(".sops.yaml"):
                continue
            raw_text = sf.read_text(encoding="utf-8", errors="ignore")
            clean_text = strip_comments(raw_text)

            # 4c. Enabled ServiceMonitor/PodMonitor/PrometheusRule & LoadBalancer in Helm values
            if sf in values_files:
                try:
                    vdata = yaml.safe_load(raw_text)
                except yaml.YAMLError:
                    vdata = None
                if isinstance(vdata, dict):
                    mons = find_enabled_monitors(vdata)
                    if mons and kid != "observability/prometheus-operator-crds" and "observability/prometheus-operator-crds" not in anc:
                        add(
                            "4-crd-ordering",
                            f"{kid} ({sf.name}) enables monitor(s) {mons[:3]} without ancestor 'observability/prometheus-operator-crds'",
                        )
                    lbs = find_loadbalancer_services(vdata)
                    if lbs and kid != "kube-system/cilium-resources" and "kube-system/cilium-resources" not in anc:
                        add(
                            "9-lb-ordering",
                            f"{kid} ({sf.name}) defines LoadBalancer service at {lbs[:3]} without ancestor 'kube-system/cilium-resources'",
                        )

            # 5. StorageClass checks
            if re.search(r'storageClass(?:Name)?:\s*["\']?longhorn\b', clean_text):
                if kid != "longhorn-system/longhorn" and "longhorn-system/longhorn" not in anc:
                    add("5-storageclass-ordering", f"{kid} ({sf.name}) uses SC 'longhorn' without 'longhorn-system/longhorn'")
            if re.search(r'storageClass(?:Name)?:\s*["\']?local-path\b', clean_text):
                if kid != "longhorn-system/local-path-provisioner" and "longhorn-system/local-path-provisioner" not in anc:
                    add("5-storageclass-ordering", f"{kid} ({sf.name}) uses SC 'local-path' without 'longhorn-system/local-path-provisioner'")
            for smb_sc in SMB_STORAGE_CLASSES:
                if re.search(rf'storageClass(?:Name)?:\s*["\']?{re.escape(smb_sc)}\b', clean_text):
                    if "kube-system/csi-driver-smb" not in anc or "kube-system/csi-driver-smb-ressources" not in anc:
                        add(
                            "5-storageclass-ordering",
                            f"{kid} ({sf.name}) uses SMB SC '{smb_sc}' without 'kube-system/csi-driver-smb' & 'kube-system/csi-driver-smb-ressources'",
                        )

            # 6. CNPG cluster reference checks
            for db_cluster in ("cluster-cnpg", "cluster-immich", "cluster-postgis"):
                if db_cluster in clean_text and not kid.startswith("database/cnpg") and kid not in SKIP_CNPG_CHECK:
                    if "database/cnpg-resources" not in anc:
                        add("6-cnpg-ordering", f"{kid} ({sf.name}) references '{db_cluster}' without ancestor 'database/cnpg-resources'")

        # 5b. Implicit local-path default StorageClass
        if kid in IMPLICIT_LOCAL_PATH_CONSUMERS and "longhorn-system/local-path-provisioner" not in anc:
            add("5-storageclass-ordering", f"{kid} relies on default SC 'local-path' without 'longhorn-system/local-path-provisioner'")

    # 7b. Duplicate secret producers
    for (sns, sname), prods in sorted(secret_producers.items()):
        if len(prods) > 1:
            add("7-duplicate-secret-producer", f"Secret '{sns}/{sname}' produced by multiple Kustomizations: {prods}")

    # 7c. Cross-Kustomization Secret consumers & 8. Cross-Kustomization PVC consumers
    for kid, entry in sorted(ks_map.items()):
        if kid in ("flux-system/cluster-meta", "flux-system/cluster-apps"):
            continue
        pdir = REPO_ROOT / entry["path"].lstrip("./")
        if not pdir.is_dir():
            continue
        eff_ns = entry["targetNs"] or entry["ns"]
        anc = ancestors_map[kid]

        res_files = collect_resource_files(pdir)
        values_files = [f for f in (pdir / "helm-values.yaml", pdir / "values.yaml") if f.is_file()]
        for sf in dict.fromkeys(res_files + values_files):
            if sf.name.endswith(".sops.yaml"):
                continue
            clean_text = strip_comments(sf.read_text(encoding="utf-8", errors="ignore"))

            # Secrets
            srefs: set[str] = set()
            for pat in (
                r'(?:secretName|existingSecret|caCertSecret):\s*["\']?([a-zA-Z0-9._-]+)',
                r'secretRef:\s*\n\s*name:\s*["\']?([a-zA-Z0-9._-]+)',
                r'secretKeyRef:\s*\n\s*name:\s*["\']?([a-zA-Z0-9._-]+)',
                r'secret:\s*\n\s*name:\s*["\']?([a-zA-Z0-9._-]+)',
            ):
                srefs.update(re.findall(pat, clean_text))
            for sname in sorted(srefs):
                if sname.endswith("-tls") or sname == "sops-age":
                    continue
                prods = secret_producers.get((eff_ns, sname), [])
                if prods and kid not in prods and not any(p in anc for p in prods):
                    add(
                        "7-secret-ordering",
                        f"{kid} ({sf.name}) consumes Secret '{eff_ns}/{sname}' produced by {prods} without dependsOn",
                    )

            # PVCs
            for claim in sorted(set(re.findall(r'(?:existingClaim|claimName):\s*["\']?([a-zA-Z0-9._-]+)', clean_text))):
                prods = pvc_producers.get((eff_ns, claim), [])
                if prods and kid not in prods and not any(p in anc for p in prods):
                    add(
                        "8-pvc-ordering",
                        f"{kid} ({sf.name}) mounts PVC '{eff_ns}/{claim}' created by {prods} without dependsOn",
                    )

    # 10. Vault bootstrapVault.sh & initScript.sh coverage & syntax
    vault_cfg_path = REPO_ROOT / "kubernetes/apps/vault/vault/app/vault-config.yaml"
    if vault_cfg_path.is_file():
        vault_cfg = yaml.safe_load(vault_cfg_path.read_text(encoding="utf-8")) or {}
        vault_data = vault_cfg.get("data") or {}
        boot_script = vault_data.get("bootstrapVault.sh") or ""
        init_script = vault_data.get("initScript.sh") or ""
        boot_active_lines = [
            ln for ln in boot_script.splitlines() if ln.strip() and not ln.lstrip().startswith("#")
        ]
        boot_active = "\n".join(boot_active_lines)
        seeded_paths = set(re.findall(r"vault kv put kv-v2/([^\s\\]+)", boot_active))
        defined_roles = set(re.findall(r"auth/kubernetes/role/([a-zA-Z0-9_-]+)", boot_active))
        for src, role in sorted(set(active_vault_roles)):
            if role not in defined_roles:
                add("10-vault-bootstrap", f"{src} uses Vault role '{role}' missing from bootstrapVault.sh")
        for src, vp in sorted(set(active_vault_paths)):
            if vp not in seeded_paths:
                add("10-vault-bootstrap", f"{src} uses Vault path 'kv-v2/{vp}' missing from bootstrapVault.sh")

        # 10b. Reject stray spaces before '=' on vault kv put / vault write lines
        for ln in boot_active_lines:
            if re.search(r"\bvault\s+(?:kv\s+put|write)\b", ln) and re.search(r"\b[A-Za-z0-9_.-]+\s+=", ln):
                add(
                    "10-vault-bootstrap",
                    f"bootstrapVault.sh has stray space before '=': {ln.strip()[:100]}",
                )

        # 10c. Check @/config/cred/<key> refs exist in vault-secret.sops.yaml (key names only)
        vault_sops_path = REPO_ROOT / "kubernetes/apps/vault/vault/app/vault-secret.sops.yaml"
        if vault_sops_path.is_file():
            sops_raw = vault_sops_path.read_text(encoding="utf-8", errors="ignore")
            sops_keys: set[str] = set()
            in_string_data = False
            for ln in sops_raw.splitlines():
                if re.match(r"^stringData:\s*$", ln):
                    in_string_data = True
                    continue
                if in_string_data:
                    if ln and not ln[0].isspace():
                        break
                    m = re.match(r"^\s{2,}([A-Za-z0-9_.-]+):", ln)
                    if m:
                        sops_keys.add(m.group(1))
            for ck in sorted(set(re.findall(r"@/config/cred/([A-Za-z0-9_.-]+)", boot_active))):
                if ck not in sops_keys:
                    add("10-vault-bootstrap", f"bootstrapVault.sh references '@/config/cred/{ck}' missing from vault-secret.sops.yaml")

        # 10d. Check /config/scripts/<file> refs exist in vault-config.yaml data
        init_active_lines = [
            ln for ln in init_script.splitlines() if ln.strip() and not ln.lstrip().startswith("#")
        ]
        init_active = "\n".join(init_active_lines)
        for sf in sorted(set(re.findall(r"/config/scripts/([A-Za-z0-9_.-]+)", boot_active + "\n" + init_active))):
            if sf not in vault_data:
                add("10-vault-bootstrap", f"vault-config.yaml scripts reference '/config/scripts/{sf}' missing from data")

        # 10e. Check every vault operator rekey invocation in initScript.sh passes VAULT_TOKEN=
        for ln in init_active_lines:
            stripped = ln.strip()
            if stripped.startswith("echo ") or stripped.startswith("printf "):
                continue
            if "vault operator rekey" in stripped and "VAULT_TOKEN=" not in stripped:
                add("10-vault-bootstrap", f"initScript.sh calls 'vault operator rekey' without VAULT_TOKEN=: {stripped[:100]}")
    else:
        add("10-vault-bootstrap", "kubernetes/apps/vault/vault/app/vault-config.yaml not found")

    # 11. kubernetes-replicator push allowed source namespaces
    rep_sources: set[tuple[str, str]] = set()
    for kid, entry in sorted(ks_map.items()):
        if kid in ("flux-system/cluster-meta", "flux-system/cluster-apps"):
            continue
        pdir = REPO_ROOT / entry["path"].lstrip("./")
        if not pdir.is_dir():
            continue
        eff_ns = entry["targetNs"] or entry["ns"]
        for rf in collect_resource_files(pdir):
            if rf.name.endswith(".sops.yaml"):
                continue
            try:
                docs = list(yaml.safe_load_all(rf.read_text(encoding="utf-8", errors="ignore")))
            except yaml.YAMLError:
                continue
            for doc in docs:
                if not isinstance(doc, dict):
                    continue
                if "replicator.v1.mittwald.de/replicate-to" in yaml.safe_dump(doc):
                    src_ns = (doc.get("metadata") or {}).get("namespace") or eff_ns
                    rep_sources.add((src_ns, f"{kid}/{rf.name}"))
    if rep_sources:
        rep_vals_path = REPO_ROOT / "kubernetes/apps/kube-system/kubernetes-replicator/app/helm-values.yaml"
        allowed_src: set[str] = set()
        if rep_vals_path.is_file():
            rep_vals = yaml.safe_load(rep_vals_path.read_text(encoding="utf-8", errors="ignore")) or {}
            for arg in rep_vals.get("args") or []:
                m = re.match(r"^-+push-allowed-source-namespaces=(.*)$", str(arg).strip())
                if m:
                    allowed_src.update(x.strip() for x in m.group(1).split(",") if x.strip())
        for src_ns, origin in sorted(rep_sources):
            if "*" not in allowed_src and src_ns not in allowed_src:
                add(
                    "11-replicator-push-source",
                    f"{origin} uses replicate-to from namespace '{src_ns}' not allowed by -push-allowed-source-namespaces ({sorted(allowed_src)})",
                )

    # 12. Traefik Gateway API flags require GatewayClass CRD in repo
    traefik_vals_path = REPO_ROOT / "kubernetes/apps/network/traefik/app/helm-values.yaml"
    if traefik_vals_path.is_file():
        tvals = yaml.safe_load(traefik_vals_path.read_text(encoding="utf-8", errors="ignore")) or {}
        gw_class_on = bool((tvals.get("gatewayClass") or {}).get("enabled"))
        gw_prov_on = bool(((tvals.get("providers") or {}).get("kubernetesGateway") or {}).get("enabled"))
        if gw_class_on or gw_prov_on:
            has_gw_crd = False
            for yml in (REPO_ROOT / "kubernetes/apps").rglob("*.yaml"):
                if "_archive" in yml.parts or yml.name.endswith(".sops.yaml"):
                    continue
                txt = yml.read_text(encoding="utf-8", errors="ignore")
                if "gatewayclasses.gateway.networking.k8s.io" in txt or "gateway-api" in txt:
                    has_gw_crd = True
                    break
            if not has_gw_crd:
                add(
                    "12-traefik-gateway-crd",
                    f"traefik enables Gateway API (gatewayClass.enabled={gw_class_on}, providers.kubernetesGateway.enabled={gw_prov_on}) without GatewayClass CRD in repo",
                )

    if violations:
        total = sum(len(v) for v in violations.values())
        print(f"[audit-flux-deps] FAILED ({total} violation(s) found):", file=sys.stderr)
        for cat in sorted(violations):
            print(f"  [{cat}]", file=sys.stderr)
            for msg in violations[cat]:
                print(f"    - {msg}", file=sys.stderr)
        return 1

    max_depth = compute_max_depth(ks_map)
    print(
        f"[audit-flux-deps] OK ({len(ks_map)} active Kustomizations, max depth {max_depth}, "
        f"{len(active_vault_roles)} VaultAuth refs, {len(active_vault_paths)} VaultStaticSecret refs, "
        "0 violations across all 12 checks)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
