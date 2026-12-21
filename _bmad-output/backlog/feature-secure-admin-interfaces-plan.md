---
ticket: 6
title: 'Restrict administrative interface access'
type: 'feature'
created: '2026-11-30'
status: done
route: 'dispatch'
review_loop_iteration: 0
baseline_revision: 'e3ded3cc8c76f6d8609084461b49c9cbdf58f222'
context: []
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Longhorn and several administrative dashboards are reachable through public Traefik routes without the intended access controls. This exposes infrastructure management surfaces beyond the LAN/tailnet and Authentik boundary.

**Approach:** Restrict Longhorn to the existing LAN and Headscale address ranges. Attach the existing Authentik forward-auth middleware to the Traefik dashboard, Prometheus, Alertmanager, Hajimari, Tor, and Pi-hole (`piege.dartus.fr`) routes, with higher-priority `ClientIP` routes that allow LAN/tailnet clients to reach those same backends without SSO.

## Boundaries & Constraints

**Always:** Reuse the existing `authentik-forward-auth` middleware. Use only repository-defined LAN/tailnet ranges (`192.168.1.0/24` and `100.64.0.0/10`). Keep Longhorn available from the LAN and tailnet. Public requests to the named dashboards must pass Authentik; matching LAN/tailnet requests may bypass SSO, including during an Authentik outage. Preserve route hosts, TLS settings, and service backends.

**Never:** Change the CNI, router forwarding, MetalLB allocations, Authentik provider configuration, or unrelated routes in this stage. Do not expose Pi-hole publicly without Authentik or allow unauthenticated access from outside the configured LAN/tailnet ranges.

</frozen-after-approval>

## Code Map

- `kubernetes/apps/network/traefik/resources/traefik-authentik-middleware.yaml` -- Existing forward-auth middleware and Authentik outpost endpoint; reuse unchanged.
- `kubernetes/apps/network/traefik/resources/dashboard-ingress.yaml` -- Public Traefik dashboard IngressRoute; middleware reference is currently commented out.
- `kubernetes/apps/network/traefik/resources/traefik-externalingress.yaml` -- `tor.dartus.fr` and `piege.dartus.fr` Ingresses and their ExternalName Services; `piege.lan` resolves to `192.168.1.24` and port 80 responds.
- `kubernetes/apps/network/traefik/resources/kustomization.yaml` -- Registers network-scoped Traefik resources; add the Longhorn IP allowlist Middleware here.
- `kubernetes/apps/longhorn-system/longhorn/app/helm-values.yaml` -- Longhorn ingress for `longhorn.dartus.fr`; supports annotations and currently has the Authentik middleware annotation commented out. LAN range is `192.168.1.0/24`; Headscale uses `100.64.0.0/10`.
- `kubernetes/apps/observability/kube-prometheus-stack/app/helm-values.yaml` -- Alertmanager and Prometheus ingress annotations; their Services are `kube-prometheus-stack-alertmanager:9093` and `kube-prometheus-stack-prometheus:9090` in `observability`.
- `kubernetes/apps/observability/kube-prometheus-stack/app/kustomization.yaml` -- Register local `IngressRoute` resources for the LAN/tailnet SSO bypass routes.
- `kubernetes/apps/default/hajimari/app/ingress.yaml` and `kubernetes/apps/default/hajimari/app/kustomization.yaml` -- Hajimari ingress and app resources; add Authentik annotation and register its local bypass route.
- `kubernetes/apps/network/headscale/app/helm-values.yaml` and `kubernetes/apps/network/tailscale/app/helm-values.yaml` -- Source of the tailnet CIDR and LAN subnet route; do not modify.
- `kubernetes/apps/default/prowlarr/app/helm-values.yaml` -- Existing higher-priority `ClientIP` IngressRoute pattern for local bypass; adapt to the approved CIDRs and target services.
- `kubernetes/apps/network/traefik/resources/traefik-externalservice.yaml` -- Existing off-cluster Service pattern; Pi-hole's existing `piege` ExternalName route already resolves to the stated server.
- `_bmad-output/initiative-home-ops/deferred-work.md` -- Source for the staged security remediation scope.

## Tasks & Acceptance

**Execution:**
- [x] Add a Traefik IPAllowList middleware for Longhorn using the LAN and tailnet CIDRs, and attach it to the Longhorn ingress.
- [x] Attach `network-authentik-forward-auth@kubernetescrd` to the dashboard, Prometheus, Alertmanager, Hajimari, Tor, and Pi-hole routes without changing their hosts or public backends.
- [x] Add higher-priority `ClientIP` bypass routes for those dashboards from the LAN and tailnet, reusing existing backend Services and TLS secrets.
- [x] Render/validate the affected Kustomizations and run repository Kustomize and Flux preflight validation.

**Acceptance Criteria:**
- Given a client outside the configured LAN/tailnet CIDRs, when it requests `longhorn.dartus.fr`, then Traefik denies the request before it reaches Longhorn.
- Given a client in the LAN or tailnet, when it requests `longhorn.dartus.fr`, then the Longhorn UI remains reachable.
- Given an unauthenticated public client, when it requests any in-scope Authentik-protected route, then it is denied or redirected by the existing forward-auth middleware.
- Given an unauthenticated client in the LAN or tailnet, when it requests an in-scope dashboard, then the higher-priority `ClientIP` route reaches the original backend without relying on Authentik availability.
- Given an authenticated client, when it requests an in-scope route, then the original backend remains reachable.
- Given the repository validation commands run against the changes, when all manifests are rendered, then Kustomize and Flux preflight complete successfully.

## Implementation Notes

- Added LAN/tailnet `ClientIP` bypass routes for the Traefik dashboard, Tor, Pi-hole, Prometheus, Alertmanager, and Hajimari. Public routes continue to use the existing Authentik forward-auth middleware.
- Added a dedicated Traefik IPAllowList middleware for Longhorn with `192.168.1.0/24` and `100.64.0.0/10`.
- Live routing and Authentik behavior require post-Flux verification from the LAN, tailnet, and public network.
- `bash scripts/validate-kustomization-paths.sh --all` passes, including focused admin-route contract assertions.
- `bash scripts/flux-preflight.sh` now passes and builds 63 Flux Kustomization objects after replacing the incompatible parser expression.
- Focused `kubectl kustomize` renders pass for Traefik resources, Longhorn, Hajimari, and kube-prometheus-stack.
- Correction pass (2026-12-01, human-directed): SSO bypass routes now match only `192.168.1.14` and `192.168.1.135` instead of the LAN/tailnet CIDRs. Longhorn keeps the LAN/tailnet IPAllowList and now chains the existing Authentik forward-auth after it.
- `acme.cert-manager.io/http01-edit-in-place` set to `"false"` on Hajimari, Prometheus and Alertmanager so ACME HTTP-01 challenges do not traverse the forward-auth middleware (Longhorn, tor and piege already used `"false"`).
- Reverted the changes to `scripts/validate-kustomization-paths.sh` and `scripts/flux-preflight.sh`: the hardcoded admin-route assertions failed on `dashboard-ingress.yaml` (an IngressRoute lists middlewares by name, not by annotation) and the preflight edit was a workaround for an incompatible local `yq`. The earlier notes about those two scripts are superseded.
- Live Authentik state (read-only): the embedded outpost serves five `forward_single` providers (prowlarr, sonarr, radarr, tor -> `tor2.dartus.fr`, longhorn). No provider covers the Traefik dashboard, Prometheus, Alertmanager, Hajimari, Pi-hole or `tor.dartus.fr`, so the forward-auth answers 404 for those hosts until providers are added.
- Follow-up (2026-12-02): Authentik providers now exist for Prometheus and Alertmanager (verified: forward-auth returns a 302 to the login flow); Hajimari is intentionally left open, so its forward-auth annotation and bypass route were removed and its original ACME setting restored. Traefik dashboard, Pi-hole and tor.dartus.fr still have no provider and answer 404 outside the two admin IPs.
- Live checks through Traefik from a non-admin source: Prometheus and Alertmanager 302 to Authentik, Longhorn 403 (IPAllowList), Hajimari 200, Prowlarr 302.
- Prometheus was crash-looping (1345 restarts) because its 600Mi limit was below its 642MB steady-state RSS and its 30Gi volume was 97.6 percent full of un-truncated WAL. Raised resources (1Gi request, 3Gi limit, CPU limit 2), `maximumStartupDurationSeconds` 3600, `retentionSize` 35GB and the volume to 50Gi; the operator did not resize the existing PVC, so it was patched to 50Gi by hand to match Git. WAL replay then finished in about two minutes and the pod became Ready.
- vault-secrets-operator: chart aligned from 1.6.2 to 2.0.0 to match the 2.0.0 image; the pod went from 3784 restarts to a single Ready container.

## Spec Change Log

- 2026-12-01 -- Human renegotiation: the SSO bypass is limited to two admin hosts (`192.168.1.14`, `192.168.1.135`) instead of the LAN/tailnet CIDRs stated in the frozen Intent; this supersedes the frozen Boundaries for the bypass routes only. The Longhorn allowlist keeps the stated CIDRs. Avoids: any LAN device or guest reaching unauthenticated dashboards. KEEP: higher-priority `ClientIP` IngressRoutes so admin access survives an Authentik outage.

## Review Triage Log

- **low / false** - Grafana omission: Grafana is absent by intent; the approved scope names Traefik, Prometheus, Alertmanager, Hajimari, Tor, and Pi-hole only.
- **false** - Forwarded-header spoof: Traefik `forwardedHeaders.insecure` is false and trustedIPs are private/LAN ranges, so public direct clients cannot set trusted forwarded state.
- **low / false** - Manual live checks are not a static code defect; live LAN/tailnet/public behavior remains a post-Flux rollout check, recorded below and in Implementation Notes.
- **maybe-false** - Rollback procedure: useful operationally, but no demonstrated outage or bad request is established; live route testing would settle whether a disable procedure is needed immediately.
- **low** - Manifest assertions: fixed by adding focused checks to `validate-kustomization-paths.sh` for the Authentik and IPAllowList contracts.
- **medium** - Flux preflight parser: fixed by replacing the incompatible `startswith()` expression with the exact Kustomize v1 apiVersion and rerunning all 63 Flux builds successfully.

## Verification

**Commands:**
- `bash scripts/validate-kustomization-paths.sh --all` -- expected: all Kustomizations render and references resolve.
- `bash scripts/flux-preflight.sh` -- expected: all active Flux Kustomizations build successfully.

**Manual checks (if no CLI):**
- Confirm rendered Longhorn ingress includes the IPAllowList middleware and each protected route references the Authentik middleware.

---

## 2026-12-17 Live Cluster Security Audit & Updated Remediation Plan

### État des lieux (vérifié sur `klusterfox`, Talos v1.13.8, Kubernetes v1.36.3)

#### 1. Couverture Authentik (base live Authentik + probes Traefik)
- **Authentification OIDC native (18 apps actives) :** `pgadmin`, `grafana`, `immich`, `vault`, `jellyfin`, `kavita`, `paperless`, `tor` (`qui`), `mealie`, `tailscale` (`headscale`/`headplane`), `filebrowser`, `coder`, `livres`, `books`, `upsnap` (`wol`), `dawarich`, `trek` (**attention :** `bindings=[]`, aucune restriction de groupe configurée), `home-assistant`.
- **ForwardAuth + provider présent sur l'Embedded Outpost (6 apps) :** `prowlarr`, `radarr`, `sonarr` (**note :** `external_host` configuré en `http://sonarr.dartus.fr` au lieu de `https://`), `prometheus`, `alertmanager`, `longhorn` (protégé en plus par `longhorn-ipallowlist` `192.168.1.0/24` + `100.64.0.0/10`).
- **ForwardAuth attaché dans Traefik mais SANS provider sur l'Embedded Outpost (retourne 404 hors IP admin `192.168.1.14` / `192.168.1.135`) :**
  - `traefik.dartus.fr` (IngressRoute + bypass IP admin)
  - `piege.dartus.fr` (Ingress + bypass IP admin)
  - `z2m.dartus.fr` (Zigbee2MQTT — bloqué également sur le solver ACME `cm-acme-http-solver-4bqs4` depuis 12j faute de `acme.cert-manager.io/http01-edit-in-place: "false"`)
- **Volontairement ouverts ou auth applicative :** `hajimari.dartus.fr` (ouvert par choix), `kromgo.dartus.fr` (badges publics), `uptime.dartus.fr` (auth Uptime Kuma), `onlyoffice.dartus.fr` (JWT).

#### 2. Respect de la règle d'architecture AD-9 (chart officielle ou `bjw-s/app-template`)
- **Charts officielles :** `cert-manager`, `desec-webhook`, `cloudnative-pg`, `pgadmin4`, `authentik`, `coder`, `valkey`, `flux-operator`, `flux-instance`, `csi-driver-smb`, `kubernetes-replicator`, `longhorn`, `crowdsec`, `metallb`, `traefik`, `grafana`, `kube-prometheus-stack`, `external-secrets`, `vault`, `vault-secrets-operator`.
- **`bjw-s/app-template` (`5.3.0`) :** utilisé pour toutes les autres applications sans chart officielle (`pg-dump`, `pg-dump-sync`, `pg-restore-test`, `books`, `dawarich`, `endlessh`, `filebrowser`, `flaresolverr`, `hajimari`, `immich`, `jellyfin`, `kavita`, `livres`, `mealie`, `onlyoffice`, `paperless`, `prowlarr`, `radarr`, `sonarr`, `trek`, `automate-wx`, `matter-server`, `mosquitto`, `otbr`, `zigbee2mqtt`, `ddns-updater`, `headplane`, `headscale`, `tailscale`, `upsnap`, `uptime-kuma`, `kromgo`).

#### 3. Bloquants et failles critiques constatés sur le cluster live
1. **Réconciliation Flux bloquée (`desec-webhook`) :** `OCIRepository/flux-system/desec-webhook` sur `0.1.3` échoue (`gzip: invalid header`), bloquant `cert-manager-webhook` -> `cert-manager-issuers` -> `cnpg` -> `authentik` et ~20 Kustomizations dépendantes.
2. **CrowdSec aveugle depuis 41 jours :** les deux pods `crowdsec-agent` sont en `0/1 Unknown` (5400+ restarts) sur `cscli lapi register` HTTP 403 (`user already exist`, 28 machines obsolètes en base SQLite LAPI) ; de plus le middleware `network/crowdsec` est en mode `live`, contient deux IP externes inconnues (`134.209.137.94`, `2a03:b0c0:2:f0::f557:a001`), utilise l'ancien plugin `v1.3.5` et n'est pas attaché à l'entrypoint `websecure` de Traefik.
3. **Traefik — exposition et journalisation :** `log.level: DEBUG`, `accessLog.fields.headers.defaultMode: keep` (journalise `Authorization`/`Cookie` en clair), absence de `TLSOption`, absence de headers de sécurité, de rate-limit et de redirection HTTP -> HTTPS ; `qui` et `piege` ont `ingressClassName` mal placé sous `metadata` (`CLASS: <none>` sur le cluster).
4. **Fuite de mot de passe `pg-dump` :** `cat .pgpass` affiche le mot de passe superuser PostgreSQL dans les logs du CronJob et `pg_dump postgres://$SUPERUSER:$PASSWORD@...` l'expose dans `/proc/*/cmdline`.
5. **Vault bootstrap & VSO :** `vault-config.yaml` conserve le rôle wildcard `rlall` (`*/*` -> `plcall`) et un script d'init écrivant les clés d'unseal et le root token dans `/var/tmp/vault*` (aucun `VaultAuth` actif n'utilise `rlall`, seul `rabbitmq` archivé/commenté le référençait ; `/var/tmp` live ne contient plus que `log.txt`) ; `vault-secrets-operator` garde un bloc `kubeRbacProxy` mort.
6. **Coder & kubeconfig :** `CODER_DANGEROUS_ALLOW_PATH_APP_SHARING: "true"` alors que `coder-wildcard-tls` (`*.code.dartus.fr`) est `Ready` ; `/home/coder/.kube/config` est en mode `0664`. (`CODER_OIDC_EMAIL_DOMAIN: gmail.com,dartus.fr` conservé car l'admin utilise `@gmail.com`.)
7. **Résilience Authentik :** `server.replicas: 1`, `pdb.enabled: false`, sans requests/limits.
8. **CI / SOPS / Supply chain :** workflow GitHub sans `permissions` explicites ni SHA pinning (`fluxcd/flux2/action@main`), doublon inutilisé `talos/secrets.yaml`, automerge Renovate sans `minimumReleaseAge`.

---

### Plan de remédiation actualisé (par vagues)

#### Wave 1 — Implémentée dans ce lot (GitOps + réparation CrowdSec live)
- [x] Débloquer Flux en repassant `desec-webhook` `OCIRepository` à `0.1.2`.
- [x] Corriger `spec.ingressClassName` sur `qui` (`tor.dartus.fr`) et `piege` (`piege.dartus.fr`), et ajouter `acme.cert-manager.io/http01-edit-in-place: "false"` sur `zigbee2mqtt`.
- [x] Supprimer `cat .pgpass` et les URI avec mot de passe dans `pg-dump` (`PGPASSFILE=/tmp/.pgpass` pour `cnpg` et `postgis`, `umask 077`, `automountServiceAccountToken: false`).
- [x] Durcir Traefik (chart officielle) : `TLSOption/default` (TLS 1.2+ AEAD), middlewares `security-headers` et `rate-limit`, redirection HTTP->HTTPS sur `web` (priorité 1 compatible ACME), `log.level: INFO`, `accessLog.fields.headers.defaultMode: drop` (allowlist sûre), attachement global sur `websecure` de `crowdsec`, `security-headers` et `rate-limit`.
- [x] Migrer le bouncer CrowdSec en mode `stream` (`v1.8.5`), nettoyer `forwardedHeadersTrustedIPs`, configurer `db_config.flush.agents_autodelete.login_password: 1h`, purger les anciennes machines `crowdsec-agent-*` en base LAPI et relancer les pods `crowdsec-agent`.
- [x] Supprimer `plcall`/`rlall` et l'écriture sur disque des clés Vault dans `vault-config.yaml`, corriger `rabbitmq-auth.yaml` (`rlrabbitmq`), nettoyer `kubeRbacProxy` de `vault-secrets-operator`.
- [x] Désactiver `CODER_DANGEROUS_ALLOW_PATH_APP_SHARING`, passer `/home/coder/.kube/config` en `0600`, passer Authentik à `server.replicas: 2`, `pdb.enabled: true` (`minAvailable: 1`) et définir les requests/limits adaptées à `nucoumouk`.
- [x] Durcir `.github/workflows/gitops-validate.yaml` (`permissions: contents: read`, actions épinglées par SHA, vérification SOPS), ajouter `minimumReleaseAge: 3 days` aux automerges patch Renovate, supprimer `talos/secrets.yaml`.

#### Wave 2 — État d'avancement (2026-12-17)
- [ ] **Authentik (UI ou Blueprint ConfigMap, reporté par choix utilisateur) :** créer les ProxyProviders (`forward_single`) + Applications (groupe `authentik Admins`) pour `traefik.dartus.fr`, `piege.dartus.fr` et `z2m.dartus.fr`, et les ajouter à `authentik Embedded Outpost` ; corriger `external_host` de `sonarr` en `https://sonarr.dartus.fr` ; restreindre `trek` à un groupe/policy Authentik.
- [x] **Vault live (partiel) :** `auth/kubernetes/role/rlall` et `policy/plcall` supprimés sur l'instance live ; root token persistant révoqué (`vault token revoke -self`) et supprimé de `/home/vault/.vault-token` ; accès OIDC `authentik Admins` vérifié intact. *Reste à faire par l'opérateur avec 2/3 clés Bitwarden :* `vault operator rekey`.
- [x] **Rotation PostgreSQL superuser & RBAC Coder :** mot de passe `kv-v2/postgresql/superuser` tourné en v2 dans Vault, label `cnpg.io/reload: "true"` ajouté dans `cnpg-superuser-secret.yaml`, rechargement CNPG vérifié sur `cnpg-cluster` et `postgis-cluster` via `pg-dump-rotate-verify` ; `ServiceAccount`/`ClusterRole`/`ClusterRoleBinding` `coder-workspace-operator` déployés (remplace `system:masters`) ; `DB-superuser-password` synchronisé dans `vault-secret.sops.yaml` (`51346b86`). *Reste opérateur :* tourner les secrets externes historiquement vus en Git.
- [x] **Réseau / MetalLB & préparation VIP Talos :** pools MetalLB dédiés (`/32`, `autoAssign: false`, scopés par namespace) déployés pour `192.168.1.4` (`traefik-pool`), `192.168.1.5` (`cnpg-pool`), `192.168.1.6` (`endlessh-pool`) et `192.168.1.7` (`metallb-pool` réserve) ; migration de la VIP Talos vers `192.168.1.3` (`enp1s0` + `dhcp: true` sur `nucoumouk`, SANs dans `talos/patches/global.yaml`) et sysctls `enp2s0` sur `nucsamere` préparés dans `talos/` pour application par l'opérateur lors du prochain upgrade Talos/Kubernetes.
- [x] **CrowdSec AppSec (WAF) & Observabilité :** `appsec.enabled: true` (`crowdsecurity/appsec-virtual-patching` + `crowdsecurity/appsec-generic-rules`) + ServiceMonitors activés dans `crowdsec/app/helm-values.yaml`, bouncer Traefik configuré en fail-open (`traefik-plugin-crowdsec.yaml`) ; cardinalité `kubeApiServer` et `kubelet` réduite dans `kube-prometheus-stack/app/helm-values.yaml` + `PrometheusRule/homelab-platform-alerts` ajoutée.

#### Wave 3 — Fenêtre de maintenance (Talos & CNI)
- [x] **Durcissement Talos (appliqué sans reboot et vérifié live le 2026-12-21) :** firewall ingress Talos (`NetworkDefaultActionConfig: block` + `NetworkRuleConfig`, incluant `talos-host-dns-udp`/`tcp` port 53 pour CoreDNS -> `169.254.116.108:53`), `kubeReserved`/`systemReserved` dans `talos/all/03-kubelet.yaml.tpl` (métriques control-plane conservées sur `0.0.0.0` mais filtrées par le firewall pour préserver le scraping Prometheus ; taint `NoSchedule` sur `nucoumouk` reporté tant que le cluster n'a que 2 nœuds).
- [x] **Migration CNI Flannel -> Cilium (chart officielle Cilium) :** remplacement `kube-proxy` effectué (`1d847fac`, `3a2634e1`) ; Tier 1 de `CiliumNetworkPolicy` déployé pour `vault` (`vault-server-isolation`, `vso-isolation`) et `database` (`cnpg-instances-ingress`, `pgadmin-ingress`). *Reste (vagues suivantes) :* policies Cilium pour les autres namespaces.
- [x] **Pod Security Admission :** `enforce=baseline` (+ `warn=restricted`) appliqué sur `cert-manager`, `database` et `vault` (0 violation vérifiée) ; maintien de `enforce=privileged` documenté sur `gpu`, `longhorn-system`, `network`, `observability` (et `home-automation`).

#### Extension du plan — Deltas sécurité validés (2026-12-18)

- [x] **Δ1 — Cloisonnement IP (`IPAllowList` LAN `192.168.1.0/24` + Tailscale `100.64.0.0/10`) sur les interfaces admin retenues :**
  - Créer/réutiliser un middleware Traefik `network/admin-ipallowlist` (`192.168.1.0/24`, `100.64.0.0/10`) et l'attacher à :
    - `database/pgadmin-pgadmin4` (`pgadmin.dartus.fr`)
    - `observability/kube-prometheus-stack-prometheus` (`prometheus.dartus.fr`, chaîné avant `authentik-forward-auth`)
    - `observability/kube-prometheus-stack-alertmanager` (`alertmanager.dartus.fr`, chaîné avant `authentik-forward-auth`)
    - `network/headplane` (`tailscale.dartus.fr/admin` uniquement ; conserver `headscale` `/` accessible depuis Internet pour les clients Tailscale)
  - *Exclusions explicites (conservés accessibles de l'extérieur via OIDC/ForwardAuth) :* `piege.dartus.fr`, `wol.dartus.fr` (`upsnap`), `z2m.dartus.fr`, `*arr` (`prowlarr`, `radarr`, `sonarr`), `tor.dartus.fr` (`qui`). (`longhorn.dartus.fr` est déjà protégé par `longhorn-ipallowlist`.)

- [x] **Δ3 — *(remplacé et satisfait par la migration native Restic + rclone sur la branche `backup-restic`)* :**
  - Remplacement de la chaîne GitLab/SSH (`pg-dump-sync` archivé sous `kubernetes/_archive/database/pg-dump-sync/`) par `restic` + `rclone` (`ghcr.io/tofran/restic-rclone:0.20.0_1.76.1`) avec chiffrement côté client vers le NAS (`/nas/restic`) et Infomaniak kDrive (`rclone:kdrive:`).
  - `backup-auth` et `backup-secret` déplacés dans `kubernetes/apps/database/cnpg/resources/` (propriétaire Flux unique, valeurs `restic_password` et `infomaniak_token` passées dans `trim`).
  - `pg-dump` reprend la propriété de `pvc-db-backups` (`kustomize.toolkit.fluxcd.io/prune: disabled`), abandonne `pvc-db-tmp` (remplacé par `emptyDir`), suit le SHA-256 de `/rclone-bootstrap/rclone.conf` pour préserver le token OAuth rafraîchi par `rclone`, vérifie explicitement le code de sortie `10` de `restic cat config`, scope `restic forget` avec `--host "$RESTIC_HOST"`, et utilise `activeDeadlineSeconds: 3600` + `advancedMounts` + `securityContext` durci.
  - `pg-restore` et `pg-restore-test` migrés vers Restic (suppression de `ssh-auth`, `ssh-secret`, `psql-superuser-secret`, `psqlg-auth`), avec `advancedMounts`, `automountServiceAccountToken: false` et exécution non-root UID 999 sur `pg-restore-test/restore`.

- [x] **Δ4 — Rôles PostgreSQL `cnpg-cluster` & exposition LAN (`database`) :**
  - **Immich (`mich`) :** isolé dans son propre cluster `cluster-immich` (`superuser: true` conservé pour gérer les extensions `vchord`/`earthdistance`).
  - **Paperless-ngx (`paper`) :** `superuser: true` retiré dans `kubernetes/apps/database/cnpg/resources/cluster-cnpg.yaml` (commentaire mis à jour en `paperless user` ; ownership de la base `paperless` vérifié sur le cluster live).
  - **Durcissement `cluster-cnpg-rw-lb` (`192.168.1.5:5432`) :** ajout de `spec.postgresql.pg_hba` imposant `hostssl` (`scram-sha-256`) depuis `192.168.1.0/24` et `100.64.0.0/10`, conservant `host` `scram-sha-256` pour `10.244.0.0/16` (`auth` et `coder` se connectent actuellement sans TLS) et loopback (`127.0.0.1/32`, `::1/128`), et rejetant explicitement `0.0.0.0/0` et `::/0`.

- [x] **Δ5 — Nettoyage opérateurs Vault inutilisés (Lot 5a) & préparation PKI TLS interne Vault (Lot 5b-1) :**
  - [x] **Lot 5a (GitOps sans coupure) :** désactiver `vault-agent-injector` (`injector.enabled: false` dans `kubernetes/apps/vault/vault/app/helm-values.yaml` — 0 annotation `agent-inject` dans le dépôt) et archiver `vault-external-secrets-operator` sous `kubernetes/_archive/vault/vault-external-secrets-operator` et `kubernetes/_archive/flux/meta/repositories/oci/external-secrets.yaml` (retiré de `kubernetes/apps/vault/kustomization.yaml` et `kubernetes/flux/meta/repositories/oci/kustomization.yaml` — 0 `ExternalSecret`/`SecretStore` dans le dépôt, 100 % VSO).
  - [x] **Lot 5b-1 (préparation PKI sans coupure) :** `vault-internal-ca` (`Certificate` + `Issuer`), `vault-internal-tls` (`Certificate`) et `ServersTransport/vault-internal-tls` créés dans `kubernetes/apps/vault/vault/app/vault-tls.yaml`.
  - [x] **Lot 5b-2 (bascule opérateur effectuée et vérifiée live le 2026-12-21) :** `global.tlsDisable: false` + `vault-internal-tls` monté sur `vault-0` (`readinessProbe: HTTPS`, `Sealed: false`), `defaultVaultConnection` VSO sur `https://vault.vault.svc.cluster.local:8200` + `caCertSecretRef: vault-internal-tls` (`Healthy=True, Ready=True`), `Service/vault` -> `ServersTransport/vault-internal-tls` (`rootCAs`), `https://vault.dartus.fr` -> `HTTP/2 307` (`/ui/`) sans erreur ni warning `RootCAsSecrets`.

- [x] **Δ6 — Politique certificats (décision d'architecture) :**
  - **Conserver HTTP-01** pour l'ensemble des Ingresses et **DNS-01 (`desec-webhook`) uniquement pour `code.dartus.fr` / `*.code.dartus.fr`** (pas de migration wildcard globale).
  - [x] *Archivage effectué :* `ClusterIssuer/letsencrypt-prod` archivé sous `kubernetes/_archive/cert-manager/issuer-prod.yaml` (retiré de `kubernetes/apps/cert-manager/cert-manager/issuers/kustomization.yaml` ; pointait vers l'URL *staging* et n'avait aucune référence).

- [ ] **Δ7 — Supply chain, Admission Control & hygiène Pods (découpé par niveau de risque Talos) :**
  - **Lot 7a — Supply chain Flux & Images (0 risque Talos) :** migration des charts OCI-capables vers `OCIRepository` avec vérification Cosign (`app-template`, `external-secrets`) effectuée (`32786060`). *Reste :* épingler l'image `home-automation/otbr` (`docker.io/openthread/border-router:latest` -> tag/digest explicite) ; activer progressivement le pinning par digest `@sha256` via Renovate.
  - **Lot 7b — Hygiène Pods applicatifs (0 risque Talos, progressif par app) :** passer `automountServiceAccountToken: false`, `allowPrivilegeEscalation: false`, `capabilities.drop: ["ALL"]` et `readOnlyRootFilesystem: true` (+ `emptyDir` `/tmp`) sur les apps stateless/compatibles hors namespaces système.
  - **Lot 7c — Admission Control natif K8s 1.36 (`ValidatingAdmissionPolicy`) — démarrage en `Warn`/`Audit` uniquement :** bloquer les régressions (`:latest`, `privileged: true`, `hostPath` imprévus) en mode `Warn`/`Audit` d'abord et en excluant explicitement les namespaces système/Talos (`kube-system`, `longhorn-system`, `home-automation`, `gpu`, `network`) avant tout passage éventuel en `Deny`.
  - **Lot 7d — Durcissement spécifique Talos (rattaché à la fenêtre de maintenance Vague 3) :** vérifier la dépendance réelle de `tailscale`/`otbr` avant de restreindre `allowed-unsafe-sysctls` dans `talos/patches/global.yaml` ; évaluer la collecte/export des logs d'audit `kube-apiserver` (`/var/log/audit/kube/kube-apiserver.log`).

---

### Suivi d'exécution — 2026-12-21 (Wave 3 + Δ1, Δ5, Δ6)

- **Δ1 (IPAllowList) :** création de `network/admin-ipallowlist` (`192.168.1.0/24`, `100.64.0.0/10`) et attachement à `database/pgadmin`, `observability/prometheus` et `observability/alertmanager` (chaîné avant `authentik-forward-auth`), et `network/headplane` (`/admin` uniquement ; `headscale` `/` reste public). `acme.cert-manager.io/http01-edit-in-place: "false"` positionné sur `pgadmin` et `headplane` pour ne pas bloquer le renouvellement ZeroSSL. Routes exclues intactes.
- **Δ5 (Vault) :**
  - **Lot 5a (sans coupure) :** `injector.enabled: false` dans `vault/app/helm-values.yaml` ; archivage de `vault-external-secrets-operator` et de l'OCIRepository `external-secrets` sous `kubernetes/_archive/`.
  - **Lot 5b-1 (PKI sans coupure) :** `vault-internal-ca` (`Certificate` + `Issuer`), `vault-internal-tls` (`Certificate`) et `ServersTransport/vault-internal-tls` ajoutés dans `kubernetes/apps/vault/vault/app/vault-tls.yaml`.
  - **Lot 5b-2 (vérifié live le 2026-12-21, commit `5936f885`) :** `vault-0` `1/1 Running` (`readinessProbe: HTTPS`, `VAULT_ADDR=https://127.0.0.1:8200`, `VAULT_CACERT=/vault/userconfig/vault-internal-tls/ca.crt`, `Sealed: false`), `VaultConnection/default` en `Healthy=True, Ready=True` (`https://vault.vault.svc.cluster.local:8200`, `caCertSecretRef: vault-internal-tls`, `skipTLSVerify: false`), 0 erreur VSO post-unseal, `https://vault.dartus.fr` -> `HTTP/2 307` (`/ui/`), et 0 warning `RootCAsSecrets` dans Traefik.
- **Δ6 (Certificats) :** archivage de `issuer-prod.yaml` sous `kubernetes/_archive/cert-manager/issuer-prod.yaml` (`letsencrypt-prod` pointait vers *staging*, 0 référence).
- **Δ3 & Δ4 :** reportés à la demande de l'utilisateur (branche dédiée en cours).
- **Wave 3A (PSA) :** `enforce=baseline` (`latest`) + `warn=restricted` (`latest`) activés sur `cert-manager`, `database` et `vault` (0 violation sur les pods/CronJobs live). Commentaires justificatifs ajoutés sur `gpu`, `longhorn-system`, `network` et `observability` (maintien `enforce=privileged`).
- **Wave 3B (CiliumNetworkPolicy — Tier 1) :**
  - `vault` : `vault-server-isolation` et `vso-isolation` (ingress/egress restreints).
  - `database` : `cnpg-instances-ingress` (ingress depuis `database`, `default:5432`, `prometheus:9187`, `host:8000`, LAN/tailnet `:5432`) ; `networkPolicy.enabled: false` sur `pgadmin` (la policy Helm par défaut autorisait tout le cluster sur TCP 80) remplacé par `pgadmin-ingress` (`traefik` et `host` uniquement).
- **Wave 3C (Talos — appliqué à chaud sans reboot et vérifié le 2026-12-21) :**
  - `talos/all/03-kubelet.yaml.tpl` : ajout de `systemReserved` (`100m`/`256Mi`/`1Gi`) et `kubeReserved` (`200m`/`512Mi`/`1Gi`) ; `Allocatable` confirmé sur `nucoumouk` (`3700m`) et `nucsamere` (`11700m`).
  - Firewall ingress Talos v1.14 (`talos/all/04-firewall.yaml.tpl`, `talos/control-plane/05-firewall-cp.yaml.tpl`, `talos/node/nucsamere/03-firewall-worker.yaml.tpl`) complété par `talos-host-dns-udp`/`tcp` (port `53` pour CoreDNS -> `169.254.116.108:53`), validé via `topf render` + `talosctl validate --strict` et appliqué avec `--mode=no-reboot` (`nucsamere` puis `nucoumouk`). `NfTablesChain ingress` en `policy=drop` sur les deux nœuds.
  - *Vérifications post-apply :* DNS externe depuis pod sur `nucsamere` OK, Traefik (`hajimari` 200, `vault` 307, `pgadmin` 302), 100 % des cibles Prometheus `up` (`apiserver`, `cilium-agent`, `cilium-operator`, `hubble-metrics`, `kube-controller-manager`, `kube-etcd`, `kube-scheduler`, `kubelet`, `node-exporter`), 0 KS Flux en échec.
  - *Décisions d'architecture :* les métriques control-plane (`2381`, `10257`, `10259`) restent bindées sur `0.0.0.0` (Prometheus est non-`hostNetwork`) mais sont filtrées au pare-feu (`10.244.0.0/16`, `192.168.1.20/32`, `192.168.1.21/32`). Le taint `NoSchedule` sur `nucoumouk` est volontairement reporté (cluster 2 nœuds : le basculement porterait `nucsamere` à ~87% des requests mémoire et bloquerait les workloads HA à 2 réplicas).

---

### Suivi `backup-restic` — 2026-12-21 (Δ3 + Δ4)

- **Branche `backup-restic` :** merge de `main` sans conflit, centralisation de `backup-auth` / `backup-secret` dans `cnpg/resources/`, transfert de `pvc-db-backups` vers `pg-dump` (`prune: disabled`), suppression de `pvc-db-tmp`, archivage de `pg-dump-sync`, migration complète de `pg-restore` et `pg-restore-test` vers Restic + rclone (NAS + kDrive), et durcissement de `cluster-cnpg` (`paper` sans `superuser`, `spec.postgresql.pg_hba`).
- **Checklist de déploiement live après merge dans `main` :**
  1. Avant de merger dans `main`, vérifier sur l'instance Vault live que `kv-v2/backup` (`restic_password`, `infomaniak_token`), `policy/plcbackup` et `auth/kubernetes/role/rlbackup` existent (`vault-config.yaml` ne s'exécute qu'au bootstrap initial).
  2. Après merge dans `main`, vérifier que `VaultAuth/backup-auth` et `VaultStaticSecret/backup-vault-secret` sont `Ready` dans le namespace `database`.
  3. Déclencher un job manuel depuis `CronJob/pg-dump` (`kubectl -n database create job --from=cronjob/pg-dump pg-dump-manual-1`) et confirmer le succès vers `/nas/restic` et `rclone:kdrive:`.
  4. Vérifier que `pg-restore-test` se termine correctement depuis `rclone:kdrive:`.
  5. Noter que le retrait de `pg-dump-sync` prune son inventaire incluant l'ancien objet `pvc-db-backups` (sans perte : la StorageClass `db-backups` est en `onDelete: retain` et `pg-dump` recrée/reprend `pvc-db-backups`) ; une fois validé, nettoyer l'ancien `pvc-db-tmp` ainsi que `rlssh`, `plcssh` et `kv-v2/ssh` dans Vault.
- **Option B retenue — Write-back OAuth kDrive dans Vault (`kv-v2/backup/kdrive`) :**
  - `backup-secret.yaml` scindé en `backup-secret` (`restic_password` depuis `kv-v2/backup`) et `backup-kdrive-secret` (`rclone.conf` depuis `kv-v2/backup/kdrive`, `refreshAfter: 30s`).
  - `vault-config.yaml` complété par `backup-kdrive-write-policy.json` (`plcbackup-kdrive-write` : `create`/`read`/`update` sur `kv-v2/data/backup/kdrive`) et le rôle `rlbackup-kdrive-write` (`bound_service_account_names=pg-dump,pg-restore-test,pg-restore`, `ttl=15m`).
  - `pg-dump`, `pg-restore` et `pg-restore-test` conservent `automountServiceAccountToken: false` et montent un JWT projeté (`audience: vault`) uniquement sur le conteneur `restic-rclone` ; lecture du dernier token au démarrage et write-back du token roté vers `https://vault.dartus.fr/v1/kv-v2/data/backup/kdrive` dans un `trap cleanup EXIT` via BusyBox `wget` + `jq` (aucune modification de `CiliumNetworkPolicy` requise).
