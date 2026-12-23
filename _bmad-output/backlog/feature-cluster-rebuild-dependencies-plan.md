---
ticket: 7
title: 'Harden cluster rebuild bootstrap and Flux dependency graph'
type: 'feature'
created: '2026-12-22'
status: done
route: 'phased'
review_loop_iteration: 0
baseline_revision: '586383b5'
context: []
---

## Intent

**Problem:** Although the declared Flux `dependsOn` graph in `README.md` is syntactically acyclic, a cold-start rebuild of `klusterfox` (fresh Talos reinstall + Flux bootstrap) currently fails on **6 blocking deadlocks** and multiple missing/inverted runtime dependencies introduced while evolving a live cluster where CRDs, secrets, and storage already existed.

**Approach:** Remediate the bootstrap sequence and dependency graph in strict bottom-up phases (Axes 1 → 6), starting with declarative Talos-native Cilium bootstrapping so nodes reach `Ready` before Flux starts and Flux seamlessly adopts the Cilium release, followed by breaking all remaining CRD/certificate/secret/storage deadlocks and locking invariants into CI/pre-push validation.

## Audit Findings (2026-12-22, baseline `586383b5`)

### Blocking Cold-Start Deadlocks (6)

1. **Talos ↔ Flux ↔ Cilium bootstrap chicken-and-egg (pre-Flux)**
   - `talos/control-plane/04-cni-cilium.yaml.tpl` removes Flannel (`KubeFlannelCNIConfig $patch: delete` / `cni: none`) and disables `kube-proxy` (`KubeProxyConfig enabled: false`), with no inline/external manifest installing Cilium.
   - Cilium is only defined as a Flux Kustomization (`kubernetes/apps/kube-system/cilium/ks.yaml`), downstream of `flux-operator` → `flux-instance` → `cluster-meta` → `cluster-apps`.
   - On a virgin cluster, nodes remain `NotReady`, CoreDNS cannot run, ClusterIP `10.96.0.1` has no backend (`kube-proxy` disabled), and Flux cannot start to install Cilium.

2. **Cilium ↔ `kube-prometheus-stack` circular CRD deadlock**
   - `kubernetes/apps/kube-system/cilium/app/helm-values.yaml` enables `prometheus.serviceMonitor`, `operator.prometheus.serviceMonitor`, and `hubble.metrics.serviceMonitor`.
   - Cilium's chart (`templates/validate.yaml`) fails hard when `monitoring.coreos.com/v1` CRDs do not exist.
   - `observability/kube-prometheus-stack` sits at layer 6 downstream of `cilium` (L0) → `cilium-resources` (L1) → `traefik-resources` (L3) → `longhorn` (L4) → `longhorn-resources` (L5).

3. **`vault` ↔ `cert-manager` ↔ `traefik` ↔ `observability` circular deadlock**
   - `kubernetes/apps/vault/vault/ks.yaml` (L0, `dependsOn: []`) applies `vault-tls.yaml` (`Certificate`, `Issuer`, `ClusterIssuer/selfsigned`, `ServersTransport`) and `cilium-network-policy.yaml` (`CiliumNetworkPolicy`) in a single atomic Kustomization.
   - On a fresh cluster, `kustomize-controller` rejects `vault` at dry-run (`no matches for kind "Certificate"` / `"ServersTransport"` / `"CiliumNetworkPolicy"`).
   - Even if the `HelmRelease` were created, `vault` (`tls_disable = 0`) and `vault-secrets-operator` (`caCertSecret: vault-internal-tls`) require `secret/vault-internal-tls` from `cert-manager` + `selfsigned` (L10), while `cert-manager` (L8) depends on `vault-secrets-operator` (L1) → `vault` (L0) and on `grafana`/`kromgo` (L7).

4. **`traefik-resources` (L3) ↔ `cert-manager` (L8) circular CRD deadlock**
   - `kubernetes/apps/network/traefik/resources/traefik-certificate.yaml` creates a `cert-manager.io/v1/Certificate` before `cert-manager` CRDs exist.
   - `traefik-resources` blocks `longhorn` → `longhorn-resources` → `kube-prometheus-stack` → `grafana`/`kromgo` → `cert-manager`.

5. **Self-deadlock in `kube-prometheus-stack` (and failure of `flux-instance`) on `PrometheusRule`**
   - `kubernetes/apps/observability/kube-prometheus-stack/app/kustomization.yaml` applies `homelab-alerts.yaml` (`kind: PrometheusRule`) in the same Kustomization as the `HelmRelease` that installs the `PrometheusRule` CRD.
   - `kubernetes/apps/flux-system/flux-operator/instance/kustomization.yaml` applies `prometheusrule.yaml` (`kind: PrometheusRule`) at L0 before `monitoring.coreos.com/v1` exists.
   - `crowdsec` (L2) and `flux-operator` (L0) enable `ServiceMonitor` via chart `.Capabilities.APIVersions.Has`, so their `ServiceMonitor` resources are silently skipped on initial install.

6. **`traefik` (L0) ↔ `crowdsec` (L2) secret race & `wait: false` on platform parents**
   - `kubernetes/apps/network/traefik/app/helm-values.yaml` mounts mandatory secret `crowdsec-secret` (created by `network/crowdsec` at L2 via VSO) and references middlewares from `traefik-resources` on `websecure`.
   - `wait: false` on `network/traefik` and `vault/vault` causes dependent Kustomizations (`traefik-resources`, `vault-secrets-operator`) to reconcile before parent CRDs or pods are ready.

### Missing Dependencies, Races & Rebuild Traps

- **Longhorn StorageClass used before Longhorn (L4):** `default/valkey`, `network/upsnap`, and `network/uptime-kuma` are at L2 with `storageClassName: longhorn`.
- **Implicit `local-path` default StorageClass:** `vault/vault` and `database/cnpg-resources` (`cluster-cnpg`, `cluster-immich`, `cluster-postgis`) rely on `local-path` without `dependsOn: local-path-provisioner` (which also pulls an unpinned `master` manifest from GitHub).
- **CSI SMB ordering & misplaced `smb-secret`:** `csi-driver-smb-ressources` does not depend on `csi-driver-smb`. All 6 SMB StorageClasses (`all`, `conf`, `db-backups`, `jeanstock`, `jeanstock-loisir`, `jeantasse-loisir`) reference `default/smb-secret`, which is only created by `default/filebrowser` (L13) — racing with `database/pg-dump` (L13, `pvc-db-backups`) and hiding an implicit dependency for `sonarr`/`immich`.
- **CNPG operator vs clusters (`cnpg` vs `cnpg-resources`):** `default/authentik` depends on `database/cnpg` instead of `database/cnpg-resources` (races with `cluster-cnpg` creation under 5m timeout). `default/dawarich` uses `cluster-postgis` without depending on `database/cnpg-resources`. `mealie`, `sonarr`, `radarr`, `prowlarr`, `coder`, and `paperless` only land after `cnpg-resources` accidentally via `#OPTIONAL` chains.
- **Cross-app secret dependency:** `default/filebrowser` mounts `default/onlyoffice-secret` produced by `default/onlyoffice` (both L13 in parallel); a failure in `filebrowser` blocks 14 downstream apps.
- **Replicator & certificate consumers:** `cert-manager-issuers` uses `replicator.v1.mittwald.de/replicate-to` without `dependsOn: kubernetes-replicator`. `network/piege-cert-sync` (L4) consumes `piege-tls` issued at L10.
- **Vault fresh-init traps (`kubernetes/apps/vault/vault/app/vault-config.yaml`):**
  1. `initScript.sh` runs `vault operator init`, unseals once, then `unset`s all unseal keys and root token without storing or outputting them — making Vault permanently unrecoverable after the first `vault-0` restart.
  2. `vault write -f auth/oidc/config` runs at L0 before Authentik (L12) or TLS certificates exist, causing OIDC bootstrap to fail silently.
  3. `network/uptime-kuma` uses Vault role `rluptime-kuma` and secret path `kv-v2/uptime-kuma/config`, neither of which is provisioned by `vault-config.yaml`.
- **DR restore toggles & `#OPTIONAL` blast radius:** `longhorn/restore/sytemRestore.yaml` and `database/pg-restore` are commented out (cold rebuild boots empty volumes/DBs unless explicitly toggled). The 22-layer `#OPTIONAL` daisy chain couples unrelated apps (`books → endlessh → paperless`, `filebrowser → immich → flaresolverr → sonarr → ...`).

## Remediation Axes (Phased Execution Plan)

### Axe 1 — Talos & Cilium Declarative Bootstrap (done — ready for `topf apply --dry-run` / commit)
- [x] Add an idempotent `KubeInlineManifestConfig` (`cilium-bootstrap`, with `< 1.14` `cluster.inlineManifests` fallback) to `talos/control-plane/04-cni-cilium.yaml.tpl` that renders and server-side-applies minimal Cilium (matching `kubernetes/apps/kube-system/cilium/app/helm-values.yaml`, without `ServiceMonitor` or Hubble) via a `hostNetwork` Job talking to Talos KubePrism (`127.0.0.1:7445`), skips cleanly if `daemonset/cilium` already exists, removes its temporary `ClusterRoleBinding` on success, and auto-expires via `ttlSecondsAfterFinished: 300` so `talosctl upgrade-k8s` remains conflict-free.
- [x] Configure `kubernetes/apps/kube-system/cilium/app/helmrelease.yaml` explicitly for clean Flux v2 adoption (`releaseName: cilium`, `install.disableTakeOwnership: false`, `upgrade.disableTakeOwnership: false`).
- [x] Track the Talos Cilium bootstrap chart version and `alpine/k8s` image in `renovate.json` (and group `quay.io/cilium/charts/cilium` in `.renovate/packageRules.json`) so bootstrap stays aligned with `kubernetes/flux/meta/repositories/oci/cilium.yaml`.
- [x] Update `docs/runbooks/upgrade-talos.md` with the Talos → Cilium → Flux bootstrap sequence and validate with `topf render -o output` + `talosctl validate` (`nucoumouk.yaml` and `nucsamere.yaml` valid for metal mode) + `flux -n kube-system build kustomization cilium --dry-run`.

### Axe 2 — Decouple Prometheus Operator CRDs (done)
- [x] Introduce a dedicated Layer-0 `observability/prometheus-operator-crds` Kustomization/HelmRelease (`kubernetes/flux/meta/repositories/oci/prometheus-operator-crds.yaml` pinned to `34.0.0`, `appVersion: v0.96.0`, `prune: false`, `crds.annotations["helm.sh/resource-policy"]: keep`, `disableTakeOwnership: false` for seamless live adoption), and decouple `kube-prometheus-stack` (`crds.enabled: false`, `crds.upgradeJob.enabled: false`, `install.crds: Skip`, `upgrade.crds: Skip`).
- [x] Add `dependsOn: observability/prometheus-operator-crds` to `kube-system/cilium`, `network/crowdsec`, `flux-system/flux-operator`, `flux-system/flux-instance`, and `observability/kube-prometheus-stack` so no HelmRelease or `PrometheusRule` fails on missing `monitoring.coreos.com/v1` CRDs.

### Axe 3 — Break the `cert-manager` ↔ `vault` ↔ `traefik` Cycle (done)
- [x] Remove `#OPTIONAL` dependencies on `observability/grafana` and `observability/kromgo` from `cert-manager/cert-manager`.
- [x] Split `cert-manager` into:
  - `cert-manager` (controller + CRDs only, Layer 0, zero Vault/Traefik dependency) → `cert-manager-selfsigned` (`ClusterIssuer/selfsigned` only, Layer 1)
  - `cert-manager-webhook` (`dependsOn: [cert-manager]`, Layer 1)
  - `cert-manager-issuers` (`zerossl-auth`, `zerossl-secret-key`, `issuer-staging`, `issuer-zerossl`, `cnpg-*-cert`, depending on `cert-manager`, `cert-manager-selfsigned`, `cert-manager-webhook`, `vault-secrets-operator`, `traefik`, and `kubernetes-replicator`; removed immediate `failed:` healthCheckExpr).
- [x] Move Traefik `ServersTransport` out of `vault/vault/app/vault-tls.yaml` into `vault/vault-resources` (`dependsOn: [vault, traefik]`), and make `vault` depend on `[cilium, local-path-provisioner, cert-manager-selfsigned]` with `wait: true` and `timeout: 15m`.
- [x] Make `network/traefik` depend on `[cilium-resources, crowdsec]` with `wait: true` and `timeout: 15m`, and make `network/traefik-resources` depend on `cert-manager-issuers`.

### Axe 4 — Fix Storage, Database & Cross-App Secret Dependencies (done)
- [x] Pin `local-path-provisioner` to `v0.0.39` (matching the live cluster image, instead of `refs/heads/master`) in `kubernetes/apps/longhorn-system/local-path-provisioner/app/kustomization.yaml` and `kubernetes/flux/meta/repositories/git/local-path-provisioner.yaml`, add a Renovate regex rule in `renovate.json`, and add it to `dependsOn` for `vault` (Axe 3) and `cnpg-resources`.
- [x] Add `dependsOn: longhorn-system/longhorn-restore` to `default/valkey`, `network/upsnap`, `network/uptime-kuma`, and `network/headscale` (replacing `longhorn-resources`).
- [x] Make `csi-driver-smb` depend only on `kube-system/cilium`, make `csi-driver-smb-ressources` depend on `[csi-driver-smb, vault-secrets-operator]`, drop `targetNamespace` on `csi-driver-smb-ressources`, and move `smb-auth` / `smb-secret` from `default/filebrowser` into `csi-driver-smb-ressources` keeping `metadata.namespace: default` (preserving immutable SMB StorageClasses, existing PVs, and live Vault `rldefault` bindings).
- [x] Replace `database/cnpg` with `database/cnpg-resources` (and add missing `longhorn-restore`, `csi-driver-smb-ressources`, `authentik`, `traefik-resources` deps) across `default/authentik`, `default/dawarich`, `default/mealie`, `default/sonarr`, `default/radarr`, `default/prowlarr`, `default/coder`, `default/immich`, `default/jellyfin`, `default/onlyoffice`, `default/filebrowser`, and `default/paperless` (removing unused `cnpg` from `default/kavita`).
- [x] Add `dependsOn: default/onlyoffice` (+ `longhorn-restore`) to `default/filebrowser`, `dependsOn: kube-system/kubernetes-replicator` to `cert-manager-issuers` (Axe 3), and `dependsOn: cert-manager/cert-manager-issuers` to `network/piege-cert-sync`.

### Axe 5 — Harden Vault Cold-Start & DR Procedure (done)
- [x] Replace silent key-discarding auto-init in `kubernetes/apps/vault/vault/app/vault-config.yaml` with a **100% zero-touch automatic cold-start flow**: in-memory `vault operator init -key-shares=1 -key-threshold=1` + immediate unseal + `bootstrapVault.sh` seeding + temporary plaintext root token stored in Kubernetes Secret `vault/vault-bootstrap-token` (via least-privilege RBAC `vault-bootstrap-token-writer`) + immediate `vault operator rekey` of the permanent unseal key with PGP (`vault-pgp.b64`, RSA-4096 fingerprint `8A3ABD0AFD6756A6D99B141A2FBAC0A6F37ADB59`) written to `/vault/data/unseal-pgp.json` (invalidating the temporary RAM key).
- [x] Automate post-Authentik OIDC configuration & temporary root token revocation/deletion via a Flux-managed Kustomization `vault/vault-oidc` (`kubernetes/apps/vault/vault/oidc/`, `dependsOn: [vault/vault, default/authentik, network/traefik-resources]`) authenticating through dedicated least-privilege Vault role `rlvault-oidc` (`plcvault-oidc`) and allowed in `vault-server-isolation` CiliumNetworkPolicy. Keep `configureOidc.sh` as a manual break-glass fallback.
- [x] Remove orphaned unused `network/uptime-kuma/app/ddns-updater-{auth,secret}.yaml` (`rluptime-kuma` / `kv-v2/uptime-kuma/config`), clean `uptime-kuma/app/kustomization.yaml`, and drop unused `vault-secrets-operator` dependency from `uptime-kuma/ks.yaml`.
- [x] Document the end-to-end zero-touch cold-rebuild & DR procedure (Talos → Cilium → Flux → automatic Vault init/rekey → automatic `vault-oidc` & root token revocation → optional `longhorn-restore`/`pg-restore` toggles → non-blocking Bitwarden archival) in `docs/runbooks/rebuild-cluster.md` and link it from `docs/README.md`.

### Axe 6 — Automated Guardrails & Graph Simplification (done)
- [x] Add `scripts/audit-flux-deps.py` checking all 10 cold-start invariants: missing/inactive targets, cycles, `wait: true` on platform parents, CRD-before-provider (including enabled `ServiceMonitor`/`PodMonitor`/`PrometheusRule`), StorageClass ordering (`local-path`, `longhorn`, SMB), CNPG cluster ordering, cross-Kustomization Secret ordering & duplicates, cross-Kustomization PVC ordering, Replicator/LoadBalancer ordering, and Vault `bootstrapVault.sh` role/path coverage.
- [x] Wire `scripts/audit-flux-deps.py` into `.githooks/pre-push` and `.github/workflows/gitops-validate.yaml`.
- [x] Prune fragile `#OPTIONAL` daisy-chaining across `kubernetes/apps/default/` (and stale `# OPTIONAL` comments in `cnpg`, `longhorn`, `kube-prometheus-stack`), preserving all real shared-PVC/shared-Secret dependencies (`sonarr` → `books`/`jellyfin`/`kavita`/`livres`/`radarr`/`prowlarr`, `onlyoffice` → `filebrowser`, `authentik`, `valkey`, `cnpg-resources`, `longhorn-restore`). Max DAG depth reduced from **22 → 13**.

## Verification

- `python3 _bmad/method/scripts/tickets.py status _bmad-output/backlog`
- `cd talos && topf render -o output && talosctl validate --config output/nucoumouk.yaml --mode metal && talosctl validate --config output/nucsamere.yaml --mode metal`
- `bash scripts/validate-kustomization-paths.sh --all`
- `bash scripts/flux-preflight.sh`
- `uv run scripts/audit-flux-deps.py` (once Axe 6 is implemented)
