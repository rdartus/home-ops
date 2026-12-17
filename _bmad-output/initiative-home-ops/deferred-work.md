- source_spec: `_bmad-output/backlog/feature-dawarich-gitops-integration-plan.md`
  summary: Add CI validation that renders bjw-s HelmRelease values and asserts generated workload and Service contracts.
  evidence: Existing repository checks validate Kustomize and Flux objects but do not render remote Helm charts; this requires a Helm repository/chart rendering step.
- source_spec: `_bmad-output/backlog/feature-test-pg-restore-gitsync-plan.md`
  summary: Establish verified SSH host keys for all Git LFS synchronization jobs.
  evidence: The isolated test preserves the existing ssh-known-hosts=false configuration; deciding and distributing known_hosts data requires a repository-wide change.
- source_spec: `_bmad-output/backlog/feature-test-pg-restore-gitsync-plan.md`
  summary: Reconcile the pre-existing pg-dump-sync CronJob schedule changes.
  evidence: The reviewer finding concerns dirty-tree changes outside the isolated restore test and is not caused by this story.
- source_spec: `_bmad-output/backlog/feature-test-pg-restore-gitsync-plan.md`
  summary: Add live-cluster runtime coverage for pg-restore-test success and failure scenarios.
  evidence: The scenarios require the live cluster, Vault-backed SSH secret, Git LFS repository, and real dump data; static repository validation cannot execute them.
- source_spec: `_bmad-output/backlog/feature-test-pg-restore-gitsync-plan.md`
  summary: Automate verification of the production pg-restore git-sync image upgrade.
  evidence: The requested test is intentionally opt-in to avoid production mutation, so runtime proof must be run manually against an operator-controlled cluster.
- source_spec: none
  summary: Protect remaining Traefik ForwardAuth routes in Authentik (create ProxyProviders + Applications for traefik.dartus.fr, piege.dartus.fr, z2m.dartus.fr on the embedded outpost, fix sonarr external_host to https://, add group policy binding to trek).
  evidence: 2026-12-17 live check: traefik, piege, and z2m have network-authentik-forward-auth attached in Traefik but return 404 outside admin IPs because no Embedded Outpost provider exists yet.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Run interactive Vault operator rekey with 2/3 Bitwarden unseal shares (Wave 2 2026-12-17 deleted live role/rlall and policy/plcall, verified OIDC admin access, and revoked the persistent root token on vault-0).
  evidence: Interactive rekey requires operator unseal shares from Bitwarden and cannot run non-interactively without storing new shares on pod/agent disk.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Sync rotated DB-superuser-password into vault-secret.sops.yaml via sops from operator workstation (Wave 2 2026-12-17 rotated kv-v2/postgresql/superuser in Vault, added cnpg.io/reload=true, and verified pg-dump against both CNPG clusters).
  evidence: Workspace has no age private key (~/.config/sops/age); live cluster and backups already use the rotated password.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Harden Traefik logging (completed in Wave 1 2026-12-17: lowered log.level to INFO and dropped sensitive headers from access logs, keeping only safe headers).
  evidence: Resolved in Wave 1 of 2026-12-17 audit.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Fix the Prometheus OOM crash loop (completed on 2026-12-02: resized resources to 1Gi/3Gi, retentionSize 35GB, PVC 50Gi).
  evidence: Verified Ready on 2026-12-02 and confirmed healthy on 2026-12-17.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Replace the system:masters kubeconfig in the Coder workspace with scoped RBAC ServiceAccount coder-workspace-operator (completed in Wave 2 2026-12-17).
  evidence: Resolved in Wave 2 2026-12-17 via kubernetes/apps/default/coder/app/workspace-rbac.yaml.
- source_spec: none
  summary: Rotate external credentials historically leaked in public Git history and audit .sops.yaml encrypted_regex gaps (Wave 1 removed talos/secrets.yaml and added CI SOPS check; Wave 2 rotated Postgres superuser password).
  evidence: External tokens/passwords (deSEC, ZeroSSL, SMTP, GitHub/GitLab, etc.) still require rotation in their upstream consoles if ever committed unencrypted in past history.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Enable CrowdSec AppSec virtual patching in the official CrowdSec chart and Traefik bouncer fail-open (completed in Wave 2 2026-12-17).
  evidence: Resolved in Wave 2 2026-12-17.
- source_spec: none
  summary: Add break-glass admin access without bypass routes for Authentik outages (Wave 1 2026-12-17 increased Authentik server replicas to 2, enabled PDB, and added resource requests/limits).
  evidence: Security audit 2026-11-30 staged remediation; break-glass design remains open.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Add Traefik TLSOption, security headers, rate limiting and an ACME-compatible HTTP to HTTPS redirect (completed in Wave 1 2026-12-17).
  evidence: Resolved in Wave 1 of 2026-12-17 audit.
- source_spec: none
  summary: Harden Talos (ingress firewall, control-plane metrics binds, kube/system reserved resources, control-plane taint and workload rebalancing).
  evidence: Security audit 2026-11-30 staged remediation; independent shippable change.
- source_spec: none
  summary: Resolve the 192.168.1.5 conflict between the Talos VIP and the MetalLB pool used by the CNPG LoadBalancer.
  evidence: Security audit 2026-11-30 confirmed the VIP no longer answers on 6443 from pods.
- source_spec: none
  summary: Add Prometheus/Alertmanager/Grafana/CI drift detection and vulnerability scanning (Wave 1 2026-12-17 added CI permissions, SHA pinning, SOPS encryption check, and Renovate minimumReleaseAge on patch automerge).
  evidence: Security audit 2026-11-30 staged remediation; independent shippable change.
- source_spec: none
  summary: Migrate the CNI from flannel to Cilium with kube-proxy replacement.
  evidence: Security audit 2026-11-30 staged remediation; approved by the user, requires a maintenance window.
- source_spec: none
  summary: Roll out Cilium network policies with default-deny and egress restricted to 80/443.
  evidence: Security audit 2026-11-30 staged remediation; depends on the Cilium migration.
- source_spec: `_bmad-output/backlog/bugfix-endlessh-direct-loadbalancer-plan.md`
  summary: Replace the deprecated linuxserver/endlessh image (unmaintained since 2024-03-20) with a maintained tarpit such as shizunge/endlessh-go and adapt the CrowdSec parser/acquisition.
  evidence: The upstream README states "This image is deprecated"; the switch changes log format and therefore CrowdSec parsing, which is beyond this repair.
- source_spec: `_bmad-output/backlog/bugfix-endlessh-direct-loadbalancer-plan.md`
  summary: Add container securityContext hardening (no privilege escalation, minimal capabilities) to endlessh compatible with its s6-overlay entrypoint.
  evidence: The rendered Deployment has no container securityContext; s6-overlay needs some root capabilities, so the safe set must be tested live.
- source_spec: `_bmad-output/backlog/bugfix-endlessh-direct-loadbalancer-plan.md`
  summary: Reserve fixed MetalLB addresses (dedicated pools with autoAssign false) for router-forwarded services such as endlessh 192.168.1.6, as part of the 192.168.1.5 VIP conflict fix.
  evidence: 192.168.1.6 is pinned only by a Service annotation inside the auto-assign pool 192.168.1.4-192.168.1.7.
- source_spec: `_bmad-output/backlog/bugfix-endlessh-direct-loadbalancer-plan.md`
  summary: Review the unexplained Flux dependencies endlessh -> books and paperless-ngx -> endlessh.
  evidence: Pre-existing dependency edges with no functional link to an SSH tarpit.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Create Authentik providers and applications (access limited to an admins group) for the Traefik dashboard, Pi-hole (piege.dartus.fr) and Zigbee2MQTT (z2m.dartus.fr), and add them to the embedded outpost (Prometheus, Alertmanager, and tor.dartus.fr OIDC are already done; Hajimari stays open on purpose).
  evidence: Updated 2026-12-17: traefik, piege, and z2m remain without providers on the embedded outpost and return 404 outside the two admin IPs.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Fix the misplaced `ingressClassName` under metadata in the qui and piege Ingresses (completed in Wave 1 2026-12-17; stale `Provider for tor` already removed).
  evidence: Resolved in Wave 1 of 2026-12-17 audit.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Alert on CNPG replica crash loops and on HelmReleases stuck in RollbackFailed, and avoid rollback-to-broken-revision loops (headscale was failing since 2026-11-27, cnpg-cluster-2 diverged for 13 days, blocking about 15 Flux Kustomizations).
  evidence: Incident of 2026-12-01: pods restarted 3710 and 5517 times without any alert; fixed by recloning the replica and pinning headscale v0.29.8.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Add a dev-machine check that `yq` is the Python jq wrapper expected by scripts/, since the mikefarah yq in ~/.local/bin makes the validation scripts fail.
  evidence: The scripts failed with `invalid input text "def arr(x)..."` until a Python yq wrapper was put first in PATH.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Finish the Authentik forward-auth providers for the Traefik dashboard, Pi-hole (piege.dartus.fr) and Zigbee2MQTT (z2m.dartus.fr).
  evidence: On 2026-12-17 forward-auth answers 404 for traefik, piege, and z2m (no provider on the embedded outpost).
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Repair the CrowdSec agents and make registration idempotent (completed in Wave 1 2026-12-17: purged stale LAPI machines, restarted agent pods, added db_config.flush.agents_autodelete.login_password 1h).
  evidence: Resolved in Wave 1 of 2026-12-17 audit.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Reduce Prometheus cardinality by dropping heavy apiserver and kubelet series (126k head series, 49k from the API server and 44k from kubelet) to cut load on the control-plane node.
  evidence: nucoumouk runs at 29 percent CPU against 7 percent on nucsamere in steady state; the API server and kubelet jobs account for about 73 percent of the series.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Remove the dead kube-rbac-proxy image block from the vault-secrets-operator values (completed in Wave 1 2026-12-17).
  evidence: Resolved in Wave 1 of 2026-12-17 audit.
- source_spec: none
  summary: Triage the backlog of 24 manual Renovate PRs (oldest from 2026-10-17), merging the platform and Java-related ones first (traefik chart, tika 3.4.0.0, longhorn 1.13, flux-operator 0.64, kubernetes 1.37.3 and talos 1.14.7 through their upgrade procedures) and closing the obsolete ones.
  evidence: The dashboard showed 25 open PRs against prConcurrentLimit 25, which rate-limited the coder 2.40.0, vault 0.35.0 and kube-prometheus-stack 94 chart updates; the cap is now lifted but the backlog still delays security fixes.
- source_spec: none
  summary: Decide whether Renovate may automerge digest-only refreshes of pinned images (postgres, prowlarr, kavita, uptime-kuma), which carry base-image security patches but are currently manual.
  evidence: PRs 488, 564, 566 and 579 are digest refreshes waiting since 2026-10-20 to 2026-11-25; digest updates are never automerged by the current rules.
