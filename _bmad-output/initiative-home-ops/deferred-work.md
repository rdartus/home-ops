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
  summary: Restrict Longhorn UI to LAN/tailnet and put Authentik forward-auth in front of the Traefik dashboard, Prometheus, Alertmanager, Hajimari, Pi-hole and tor routes.
  evidence: Security audit 2026-11-30 split the remediation plan into validated stages; endlessh repair was selected first.
- source_spec: none
  summary: Harden Vault bootstrap (remove the wildcard rlall role, stop writing unseal keys and root token inside the pod, rekey and revoke root token).
  evidence: Security audit 2026-11-30 staged remediation; independent shippable change.
- source_spec: none
  summary: Stop pg-dump from printing .pgpass to logs and rotate the Postgres superuser password.
  evidence: Security audit 2026-11-30 staged remediation; independent shippable change.
- source_spec: none
  summary: Harden Traefik logging (drop request headers from access logs, lower log level from DEBUG).
  evidence: Security audit 2026-11-30 staged remediation; independent shippable change.
- source_spec: none
  summary: Fix the Prometheus OOM crash loop by resizing its resources and retention.
  evidence: Security audit 2026-11-30 found 1106 restarts; independent shippable change.
- source_spec: none
  summary: Harden Coder (OIDC domains, email verification, path app sharing) and replace the world-readable system:masters kubeconfig in the workspace.
  evidence: Security audit 2026-11-30 staged remediation; independent shippable change.
- source_spec: none
  summary: Rotate credentials leaked in public Git history, remove the unused talos/secrets.yaml and fix .sops.yaml encrypted_regex gaps.
  evidence: Security audit 2026-11-30 staged remediation; independent shippable change.
- source_spec: none
  summary: Redesign the CrowdSec integration (stream mode, fail-open, AppSec virtual patching, local plugin, trusted IPs, entrypoint middleware).
  evidence: Security audit 2026-11-30 staged remediation; independent shippable change.
- source_spec: none
  summary: Make Authentik resilient (replicas spread across nodes, PDB, requests, break-glass access without bypass routes).
  evidence: Security audit 2026-11-30 staged remediation; independent shippable change.
- source_spec: none
  summary: Add Traefik TLSOption, security headers, rate limiting and an ACME-compatible HTTP to HTTPS redirect.
  evidence: Security audit 2026-11-30 staged remediation; independent shippable change.
- source_spec: none
  summary: Harden Talos (ingress firewall, control-plane metrics binds, kube/system reserved resources, control-plane taint and workload rebalancing).
  evidence: Security audit 2026-11-30 staged remediation; independent shippable change.
- source_spec: none
  summary: Resolve the 192.168.1.5 conflict between the Talos VIP and the MetalLB pool used by the CNPG LoadBalancer.
  evidence: Security audit 2026-11-30 confirmed the VIP no longer answers on 6443 from pods.
- source_spec: none
  summary: Harden the CI and supply chain (workflow permissions, SHA pinning, scanners, Renovate release age and vulnerability alerts, pre-commit secret checks, Flux drift detection).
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
  summary: Create Authentik providers and applications (access limited to an admins group) for the Traefik dashboard, Prometheus, Alertmanager, Hajimari, Pi-hole and tor.dartus.fr, either as a GitOps blueprint or in the UI, and add them to the embedded outpost.
  evidence: The embedded outpost serves only five forward_single providers; the forward-auth answers 404 for the six new hosts, so they are reachable only from the two admin IPs until providers exist.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Fix the misplaced `ingressClassName` under metadata in the qui and piege Ingresses, and reconcile the stale `Provider for tor` pointing at tor2.dartus.fr.
  evidence: Server-side dry-run reports `.metadata.ingressClassName: field not declared in schema` before and after this change; the live Ingresses have an empty spec.ingressClassName.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Alert on CNPG replica crash loops and on HelmReleases stuck in RollbackFailed, and avoid rollback-to-broken-revision loops (headscale was failing since 2026-11-27, cnpg-cluster-2 diverged for 13 days, blocking about 15 Flux Kustomizations).
  evidence: Incident of 2026-12-01: pods restarted 3710 and 5517 times without any alert; fixed by recloning the replica and pinning headscale v0.29.8.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Add a dev-machine check that `yq` is the Python jq wrapper expected by scripts/, since the mikefarah yq in ~/.local/bin makes the validation scripts fail.
  evidence: The scripts failed with `invalid input text "def arr(x)..."` until a Python yq wrapper was put first in PATH.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Finish the Authentik forward-auth providers for the Traefik dashboard, Pi-hole (piege.dartus.fr) and tor.dartus.fr; Prometheus and Alertmanager are done and Hajimari stays open on purpose.
  evidence: On 2026-12-02 the forward-auth answers 404 for traefik, piege and tor (no provider on the embedded outpost), so those three hosts are closed to everyone except 192.168.1.14 and 192.168.1.135; the previous `Provider for tor` (tor2.dartus.fr) no longer exists.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Repair the CrowdSec agents (DaemonSet 0/2 ready for 26 days) by removing the stale machines `crowdsec-agent-gs2k2` and `crowdsec-agent-snm8k` from the LAPI and recreating the pods, and make registration idempotent.
  evidence: The init container fails with `cscli lapi register ... user already exist` (http 403) after 5749 restarts, so no log is parsed and no scenario can ever fire.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Reduce Prometheus cardinality by dropping heavy apiserver and kubelet series (126k head series, 49k from the API server and 44k from kubelet) to cut load on the control-plane node.
  evidence: nucoumouk runs at 29 percent CPU against 7 percent on nucsamere in steady state; the API server and kubelet jobs account for about 73 percent of the series.
- source_spec: `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`
  summary: Remove the dead kube-rbac-proxy image block from the vault-secrets-operator values and let Renovate bump the chart together with the operator image.
  evidence: Chart 2.0.0 serves metrics directly on 8443 and no longer ships kube-rbac-proxy; the image-only Renovate bump (commit 2ebe781d) left the chart on 1.6.2 and caused 3784 crash-loop restarts through missing RBAC.
- source_spec: none
  summary: Triage the backlog of 24 manual Renovate PRs (oldest from 2026-10-17), merging the platform and Java-related ones first (traefik chart, tika 3.4.0.0, longhorn 1.13, flux-operator 0.64, kubernetes 1.37.3 and talos 1.14.7 through their upgrade procedures) and closing the obsolete ones.
  evidence: The dashboard showed 25 open PRs against prConcurrentLimit 25, which rate-limited the coder 2.40.0, vault 0.35.0 and kube-prometheus-stack 94 chart updates; the cap is now lifted but the backlog still delays security fixes.
- source_spec: none
  summary: Decide whether Renovate may automerge digest-only refreshes of pinned images (postgres, prowlarr, kavita, uptime-kuma), which carry base-image security patches but are currently manual.
  evidence: PRs 488, 564, 566 and 579 are digest refreshes waiting since 2026-10-20 to 2026-11-25; digest updates are never automerged by the current rules.
