- source_spec: none
  summary: Add CI validation that renders bjw-s HelmRelease values and asserts generated workload and Service contracts.
  evidence: Existing repository checks validate Kustomize and Flux objects but do not render remote Helm charts; this requires a Helm repository/chart rendering step.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Establish verified SSH host keys for the remaining Git LFS synchronization jobs (`pg-dump-sync/sync`, `pg-restore-test`, `pg-restore`).
  evidence: `pg-dump-sync/publisher` already uses verified gitlab.com known_hosts (commit `220dae54`); remaining jobs are tracked in Δ3.
- source_spec: none
  summary: Add live-cluster runtime coverage for pg-restore-test success and failure scenarios.
  evidence: The scenarios require the live cluster, Vault-backed SSH secret, Git LFS repository, and real dump data; static repository validation cannot execute them.
- source_spec: none
  summary: Automate verification of the production pg-restore git-sync image upgrade.
  evidence: The requested test is intentionally opt-in to avoid production mutation, so runtime proof must be run manually against an operator-controlled cluster.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Complete Authentik ForwardAuth providers and policies (create ProxyProviders + Applications restricted to `authentik Admins` for `traefik.dartus.fr`, `piege.dartus.fr`, and `z2m.dartus.fr` on the embedded outpost; fix `sonarr` `external_host` to `https://sonarr.dartus.fr`; add group policy binding to `trek`; Hajimari stays open on purpose).
  evidence: 2026-12-17 live check: `traefik`, `piege`, and `z2m` have `network-authentik-forward-auth` attached in Traefik but return 404 outside the two admin IPs because no Embedded Outpost provider exists yet.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Run interactive Vault operator rekey with 2/3 Bitwarden unseal shares (Wave 2 2026-12-17 deleted live role/rlall and policy/plcall, verified OIDC admin access, and revoked the persistent root token on vault-0).
  evidence: Interactive rekey requires operator unseal shares from Bitwarden and cannot run non-interactively without storing new shares on pod/agent disk.
- source_spec: none
  summary: Rotate external credentials historically leaked in public Git history and audit .sops.yaml encrypted_regex gaps (Wave 1 removed talos/secrets.yaml and added CI SOPS check; Wave 2 rotated Postgres superuser password and synced it into vault-secret.sops.yaml in `51346b86`).
  evidence: External tokens/passwords (deSEC, ZeroSSL, SMTP, GitHub/GitLab, etc.) still require rotation in their upstream consoles if ever committed unencrypted in past history.
- source_spec: none
  summary: Add break-glass admin access without bypass routes for Authentik outages (Wave 1 2026-12-17 increased Authentik server replicas to 2, enabled PDB, and added resource requests/limits).
  evidence: Security audit 2026-11-30 staged remediation; break-glass design remains open.
- source_spec: none
  summary: Harden Talos (ingress firewall, control-plane metrics binds, kube/system reserved resources, control-plane taint and workload rebalancing).
  evidence: Security audit 2026-11-30 staged remediation; independent shippable change.
- source_spec: none
  summary: Apply the Talos VIP migration from `192.168.1.5` to `192.168.1.3` to complete resolving the conflict with the MetalLB pool used by the CNPG LoadBalancer.
  evidence: MetalLB pools were split and Talos VIP `192.168.1.3` was prepared in `talos/` (commit `a66e60a0`); pending operator `talhelper genconfig` + `talosctl apply-config`.
- source_spec: none
  summary: Add CI/observability drift detection and vulnerability scanning.
  evidence: Wave 1 CI hardening (permissions, SHA pinning, SOPS encryption check, Renovate minimumReleaseAge) and Wave 2 Prometheus alerts are done; drift detection and vulnerability scanning remain.
- source_spec: none
  summary: Migrate the CNI from flannel to Cilium with kube-proxy replacement.
  evidence: Security audit 2026-11-30 staged remediation; approved by the user, requires a maintenance window.
- source_spec: none
  summary: Roll out Cilium network policies with default-deny and egress restricted to 80/443.
  evidence: Security audit 2026-11-30 staged remediation; depends on the Cilium migration.
- source_spec: none
  summary: Replace the deprecated linuxserver/endlessh image (unmaintained since 2024-03-20) with a maintained tarpit such as shizunge/endlessh-go and adapt the CrowdSec parser/acquisition.
  evidence: The upstream README states "This image is deprecated"; the switch changes log format and therefore CrowdSec parsing, which is beyond this repair.
- source_spec: none
  summary: Add container securityContext hardening (no privilege escalation, minimal capabilities) to endlessh compatible with its s6-overlay entrypoint.
  evidence: The rendered Deployment has no container securityContext; s6-overlay needs some root capabilities, so the safe set must be tested live.
- source_spec: none
  summary: Review the unexplained Flux dependencies endlessh -> books and paperless-ngx -> endlessh.
  evidence: Pre-existing dependency edges with no functional link to an SSH tarpit.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Add a dev-machine check that `yq` is the Python jq wrapper expected by scripts/, since the mikefarah yq in ~/.local/bin makes the validation scripts fail.
  evidence: The scripts failed with `invalid input text "def arr(x)..."` until a Python yq wrapper was put first in PATH.
- source_spec: none
  summary: Finish remaining manual Renovate upgrades (Longhorn, Kubernetes from `v1.36.3`, and Talos from `v1.13.8` through their upgrade procedures) and close any obsolete PRs.
  evidence: `traefik`, `tika`, `flux-operator`, `coder`, `vault`, and `kube-prometheus-stack` have already been updated; Longhorn, Kubernetes, and Talos remain.
- source_spec: none
  summary: Decide whether Renovate may automerge digest-only refreshes of pinned images (postgres, prowlarr, kavita, uptime-kuma), which carry base-image security patches but are currently manual.
  evidence: PRs 488, 564, 566 and 579 are digest refreshes waiting since 2026-10-20 to 2026-11-25; digest updates are never automerged by the current rules.

- source_plan: `_bmad-output/initiative-home-ops/plan-authentik-blueprints.md`
  summary: Remove the malformed `https//grafana.dartus.fr/login/generic_oauth` redirect URI from Authentik `Provider for grafana`.
  evidence: Pre-existing typo in live Authentik preserved 1:1 during blueprint migration (`30-providers-oauth2.yaml:319`); the valid `https://` entry on line 317 keeps SSO working.
- source_plan: `_bmad-output/initiative-home-ops/plan-authentik-blueprints.md`
  summary: Reconcile Authentik `Provider for grafana` `property_mappings` with Grafana Helm `scopes` (`offline_access` and `roles`).
  evidence: Pre-existing drift between live Authentik (`email`, `openid`, `profile`) and `kubernetes/apps/observability/grafana/app/helm-values.yaml:41`.
- source_plan: `_bmad-output/initiative-home-ops/plan-authentik-blueprints.md`
  summary: Deduplicate overlapping `email` scope mappings (`OIDC-Email-Verified` vs default `email` mapping) on Authentik `Provider for kavita` and `Provider for upsnap`.
  evidence: Pre-existing overlap in live Authentik preserved 1:1 in `30-providers-oauth2.yaml:478-484,743-747`; claim evaluation depends on ordering.
- source_plan: `_bmad-output/initiative-home-ops/plan-authentik-blueprints.md`
  summary: Restrict empty `redirect_uris: []` on Authentik `Provider for autobrr` and `Provider for home assistant` to explicit callback URLs.
  evidence: Pre-existing permissive config in live Authentik preserved 1:1 (`30-providers-oauth2.yaml:67,355`); `home-assistant/app/helm-values.yaml:155` documents strict callback `https://ha.dartus.fr/auth/oidc/callback`.
- source_plan: `_bmad-output/initiative-home-ops/plan-authentik-blueprints.md`
  summary: Add the `Group Membership` scope mapping to Authentik `Provider for trek` to match `OIDC_SCOPE: openid email profile groups`.
  evidence: Pre-existing drift between live Authentik (`30-providers-oauth2.yaml:707-710`) and `kubernetes/apps/default/trek/app/helm-values.yaml:45`.
- source_plan: `_bmad-output/initiative-home-ops/plan-authentik-blueprints.md`
  summary: Update stale `meta_launch_url` on Authentik `tailscale` application from `https://headscale.dartus.fr/admin/` to `https://tailscale.dartus.fr`.
  evidence: Pre-existing stale URL in live Authentik preserved 1:1 (`40-applications.yaml:532`); Headplane uses `https://tailscale.dartus.fr`.
- source_plan: `_bmad-output/initiative-home-ops/plan-authentik-blueprints.md`
  summary: Clean up `authentik Embedded Outpost` config (`kubernetes_namespace: authentik` vs `default`, `log_level: debug` vs `info`).
  evidence: Pre-existing live outpost config preserved 1:1 (`20-providers-proxy.yaml:146,153`); `kubernetes_namespace` is unused while `service_connection` is null.
- source_plan: `_bmad-output/initiative-home-ops/plan-authentik-blueprints.md`
  summary: Handle DR rebuild for `authentik_sources_oauth.useroauthsourceconnection` entries and `authentik Admins` parent group `Pirates`.
  evidence: `UserSourceConnectionSerializer.user` is read-only in Authentik `2026.11.0` (fresh DB insert fails on `user_id` NOT NULL while existing DB reconciles cleanly); `authentik Admins` system group has `parents: [Pirates]` live and was excluded from blueprints.
- source_plan: `_bmad-output/initiative-home-ops/plan-vault-oidc-standardization.md`
  summary: Add the 4 missing OIDC key pairs (`paperlessOIDCClient`/`Secret`, `grafanaOIDCClient`/`Secret`, `jellyfinOIDCClient`/`Secret`, `torOIDCClient`/`Secret`) to `kubernetes/apps/vault/vault/app/vault-secret.sops.yaml` for Vault DR bootstrap parity.
  evidence: `vault-config.yaml:413,418,445-446` references these 4 pairs in `initScript.sh`, while only `vaultOIDC*`, `kavitaOIDC*`, `immichOIDC*`, and `pgadminOIDC*` currently exist in `vault-secret.sops.yaml`.
- source_plan: `_bmad-output/initiative-home-ops/plan-authentik-blueprints-vault-direct.md`
  summary: Anchor and escape regex `redirect_uris` (or switch to `strict`) on Authentik `Provider for books2`, `Provider for jellyfin`, and `Provider for livres2`.
  evidence: Pre-existing live Authentik regex URIs (`30-providers-oauth2.yaml:101-102,428-429,506-507`) leave `.` unescaped and omit `^`/`$` anchors; preserved 1:1 during migration.
- source_plan: `_bmad-output/initiative-home-ops/plan-authentik-blueprints-vault-direct.md`
  summary: Remove plaintext `http://vault.dartus.fr/...` redirect URIs from Authentik `Provider for vault` if no longer needed.
  evidence: Pre-existing live Authentik config (`30-providers-oauth2.yaml:771-774`) mirrors `vault-config.yaml` OIDC role redirect URIs; preserved 1:1 during migration.
