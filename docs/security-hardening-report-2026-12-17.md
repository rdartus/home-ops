# Rapport d'audit sécurité, remise en état du cluster et plan d'action (`klusterfox` — 2026-12-17)

Ce document synthétise l'audit complet réalisé sur le cluster **klusterfox** (Talos `v1.13.8`, Kubernetes `v1.36.3`, nœuds `nucoumouk` [control-plane] et `nucsamere` [worker]), le détail de la remise en état opérationnel du cluster, les actions effectuées lors de la **Vague 1** ainsi que leur raisonnement, et le **pourquoi** détaillé des actions proposées pour les **Vagues 2 et 3**.

---

## 1. Synthèse & règles d'architecture respectées

- **Paradigme GitOps (`AD-1` à `AD-10`) :** toute modification durable passe par `kubernetes/`, validée par `validate-kustomization-paths.sh` et `flux-preflight.sh`, et réconciliée par Flux (`1643f594`, `220dae54`, `c6f5f871`).
- **Règle de choix des charts (`AD-9`) :**
  - **Charts officielles** utilisées pour toutes les briques d'infrastructure et applications complexes qui en disposent (`traefik`, `crowdsec`, `authentik`, `coder`, `vault`, `vault-secrets-operator`, `external-secrets`, `cert-manager`, `desec-webhook`, `cloudnative-pg`, `pgadmin4`, `longhorn`, `metallb`, `grafana`, `kube-prometheus-stack`, `valkey`, `flux-operator`, `flux-instance`, `csi-driver-smb`, `kubernetes-replicator`).
  - **`bjw-s/app-template` (`5.3.0`)** utilisé uniformément pour toutes les autres applications et jobs (`pg-dump`, `pg-dump-sync`, `pg-restore-test`, `*arr`, `immich`, `jellyfin`, `paperless`, `dawarich`, `trek`, `headscale`, `headplane`, `tailscale`, `upsnap`, `uptime-kuma`, `kromgo`, `endlessh`, `home-automation/*`, etc.).

---

## 2. État des lieux initial du cluster

### 2.1 Couverture Authentik (base Authentik live + tests Traefik)

| Mode d'authentification | Applications / Hôtes | État & observations |
| --- | --- | --- |
| **OIDC natif (18 apps)** | `pgadmin`, `grafana`, `immich`, `vault`, `jellyfin`, `kavita`, `paperless`, `tor` (`qui`), `mealie`, `tailscale` (`headscale`/`headplane`), `filebrowser`, `coder`, `livres`, `books`, `upsnap` (`wol`), `dawarich`, `trek`, `home-assistant` | Fonctionnel. **Point d'attention :** `trek` a `bindings=[]` (aucune restriction de groupe dans Authentik : tout utilisateur authentifié peut y accéder). |
| **ForwardAuth + provider Embedded Outpost (6 apps)** | `prowlarr`, `radarr`, `sonarr`, `prometheus`, `alertmanager`, `longhorn` | Fonctionnel (`302` vers Authentik hors IPs admin ; `longhorn` cumulé avec `longhorn-ipallowlist` `192.168.1.0/24` + `100.64.0.0/10`). **Point d'attention :** `sonarr` a `external_host=http://sonarr.dartus.fr` au lieu de `https://`. |
| **ForwardAuth Traefik SANS provider sur l'Embedded Outpost (3 apps)** | `traefik.dartus.fr`, `piege.dartus.fr`, `z2m.dartus.fr` | Retournent **`404`** pour tout client hors les deux IPs admin bypass (`192.168.1.14`, `192.168.1.135`). |
| **Ouverts par choix / auth propre (4 apps)** | `hajimari.dartus.fr` (ouvert), `kromgo.dartus.fr` (badges publics), `uptime.dartus.fr` (auth Uptime Kuma), `onlyoffice.dartus.fr` (JWT) | Conforme à l'intention documentée. |

### 2.2 Charge des nœuds & capacité

- `nucoumouk` (`192.168.1.21`, control-plane, interface `enp1s0`) : **94 % de CPU requests** (7400m / 187 % limits) et **45 % de memory requests** (105 % limits).
- `nucsamere` (`192.168.1.20`, worker, interface `enp2s0`) : **27 % de CPU requests** et **30 % de memory requests** (103 % limits).

---

## 3. Remise en état opérationnel du cluster (problèmes existants résolus)

Avant d'aller plus loin sur la Vague 2, tous les blocages actifs sur le cluster ont été diagnostiqués et corrigés :

| Problème constaté | Cause racine | Correction appliquée | Vérification live |
| --- | --- | --- | --- |
| **Cascade Flux bloquée (~20 Kustomizations)** | `OCIRepository/flux-system/desec-webhook` bumpé à `0.1.3` (`d2e98c7c`) échouait avec `gzip: invalid header`, bloquant `cert-manager-webhook` → `issuers` → `cnpg` → `authentik`. | Retour à `0.1.2` dans `kubernetes/flux/meta/repositories/oci/desec-webhook.yaml` et redémarrage de `kustomize-controller` pour interrompre le healthcheck bloqué sur l'ancienne révision. | `desec-webhook`, `cert-manager-*`, `cnpg`, `authentik` : `Ready: True`. |
| **CrowdSec aveugle depuis 41 jours** | Les 2 pods `crowdsec-agent` bouclaient sur `cscli lapi register` HTTP `403 user already exist` face à 28 anciennes machines en base SQLite. | Purge des 28 machines `crowdsec-agent-*` obsolètes dans `crowdsec-lapi`, suppression des 2 pods bloqués, ajout de `db_config.flush.agents_autodelete.login_password: 1h` dans `crowdsec/app/helm-values.yaml`. | `crowdsec-agent` `2/2 Running`, heartbeats actifs, logs Traefik lus dans `cscli metrics`. |
| **`default/immich` en `UpgradeFailed`/`Stalled` (bloquait 12 Kustomizations dont `coder`)** | `pvc-ml-cache` (Longhorn) et `pvc-photo` sont en `ReadWriteOnce` (`RWO`), alors que `immich-server` et `immich-machine-learning` avaient `strategy: RollingUpdate` : le nouveau pod restait bloqué sur le montage du PVC détenu par l'ancien pod jusqu'au timeout de 5 min. | Passage à `strategy: Recreate` pour `server` et `machine-learning` dans `kubernetes/apps/default/immich/app/helm-values.yaml`, et `timeout: 10m` dans `helmrelease.yaml`. | `immich.v36` `Ready: True`, pods `1/1 Running`, toute la chaîne `default/*` (`flaresolverr`, `*arr`, `coder`, `jellyfin`, `books`, `livres`, `endlessh`, `paperless`, `kavita`, `mealie`) passée `Ready: True`. |
| **CronJob `pg-dump-sync-publisher` en échec depuis 2+ jours** | 1) `GIT_SSH_COMMAND` exigeait `StrictHostKeyChecking=yes` avec `/config/known_hosts` alors que `ssh-secret` ne contenait pas `known_hosts`. 2) `/config/key` monté en `0644` était rejeté par OpenSSH (`UNPROTECTED PRIVATE KEY FILE`). | Ajout d'un ConfigMap `known-hosts` (clés RSA/ECDSA/ED25519 officielles de `gitlab.com`) monté en `/etc/ssh/gitlab/known_hosts` et copie temporaire de `/config/key` en `0600` (`install -m 0600 /config/key /work/ssh_key` avec nettoyage `EXIT`) dans `pg-dump-sync/app/helm-values.yaml`. | Job de test `pg-dump-sync-verify` terminé avec succès : push Git LFS de 122 Mo (12/12 objets) sur `git@gitlab.com:k3s-pi1/dump-k3s.git` (`6424be3..24b979b`), anciens jobs en erreur nettoyés. |
| **`home-automation/matter-server` en `CrashLoopBackOff` (1226 restarts)** | `PRIMARY_INTERFACE: eth0` et `LISTEN_ADDRESS: eth0` alors que `nucsamere` utilise l'interface **`enp2s0`** (`eth0` n'existe pas sur Talos). | Affinité stricte sur `nucsamere` et remplacement de `eth0` par `enp2s0` dans `matter-server/app/helm-values.yaml` (et `OT_INFRA_IF: enp2s0` anticipé dans `otbr/app/helm-values.yaml`). | `matter-server.v2` `Ready: True`, pod `1/1 Running`. |
| **Redirection HTTP→HTTPS contournée par les Ingresses sans `router.entrypoints: websecure`** | `priority: 1` sur `ports.web.http.redirections.entryPoint` était inférieure aux règles `Host(...)` (~30–40 caractères). | Passage à `priority: 60` dans `network/traefik/app/helm-values.yaml` (supérieur aux `Host(...)` simples, inférieur aux challenges ACME HTTP-01 ~100+). | `http://` sur `hajimari.dartus.fr`, `prowlarr.dartus.fr`, `unknown.dartus.fr` → **`301` vers `https://`** ; challenge ACME sur `z2m.dartus.fr` → **`200`**. |

### État matériel encore en attente dans `home-automation` (normal)

Après remise en état complète, **les seules ressources non prêtes sur l'ensemble du cluster** sont liées à du matériel/DNS non encore branché dans `home-automation` :
- `otbr` et `zigbee2mqtt` attendent les chemins réels des dongles USB (`hostPath: /dev/serial/by-id/usb-REPLACE_ME_*`).
- `home-assistant` dépend de `otbr`.
- Le certificat `zigbee2mqtt-tls` attend que l'enregistrement DNS `z2m.dartus.fr` existe et que le provider Authentik soit créé.
- *Note pour la Vague 3 :* `talos/patches/nucsamere.yaml` référence encore `net.ipv6.conf.eth0.accept_ra` ; à aligner sur `enp2s0` lors du prochain passage Talos.

---

## 4. Vague 1 — Raisonnement, actions effectuées et pourquoi

### 4.1 Durcissement Traefik & Bouncer CrowdSec (`network`)
- **Constat :** Traefik tournait en `log.level: DEBUG` et `accessLog.fields.headers.defaultMode: keep` (journalisant les headers `Authorization` et `Cookie` en clair). Aucun `TLSOption` ne restreignait les suites de chiffrement, aucun middleware global de sécurité ou de rate-limit n'était appliqué sur `websecure`, et le bouncer CrowdSec (`v1.3.5`, mode `live`) n'était pas raccordé à `websecure` et contenait deux IPs externes inconnues (`134.209.137.94`, `2a03:b0c0:2:f0::f557:a001`).
- **Pourquoi agir ainsi :**
  - Passer `accessLog.fields.headers.defaultMode` à `drop` avec une allowlist stricte (`User-Agent`, `Referer`, `X-Forwarded-For`, `X-Real-Ip`, `Host`, `Content-Type`) élimine la fuite de jetons/sessions dans les logs tout en conservant les champs nécessaires à CrowdSec et au diagnostic.
  - `TLSOption/default` (`minVersion: VersionTLS12`, suites AEAD uniquement) interdit TLS 1.0/1.1 et les chiffrements faibles sur toutes les routes TLS.
  - Les middlewares `security-headers` (HSTS 1 an, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, suppression `Server`/`X-Powered-By`, sans `X-Frame-Options: DENY` global pour ne pas casser OnlyOffice/Coder/Grafana) et `rate-limit` (`100 req/s`, `burst: 200`) posent une hygiène de base uniforme sans modifier chaque application.
  - Le passage du bouncer en mode `stream` (`v1.8.5`) met en cache local les décisions LAPI au lieu de bloquer chaque requête HTTP sur un appel synchrone à LAPI, et son attachement sur `websecure` protège effectivement toutes les applications exposées.
  - La correction de `spec.ingressClassName: traefik-ingresses` sur `qui` (`tor.dartus.fr`) et `piege` (`piege.dartus.fr`) supprime l'anomalie de schéma qui laissait `CLASS: <none>` sur le cluster, et `http01-edit-in-place: "false"` sur `zigbee2mqtt` évite que le challenge ACME ne passe par ForwardAuth.
- **Fichiers modifiés/créés :**
  - `kubernetes/apps/network/traefik/app/helm-values.yaml`
  - `kubernetes/apps/network/traefik/resources/tls-option-default.yaml`
  - `kubernetes/apps/network/traefik/resources/security-headers-middleware.yaml`
  - `kubernetes/apps/network/traefik/resources/rate-limit-middleware.yaml`
  - `kubernetes/apps/network/traefik/resources/traefik-plugin-crowdsec.yaml`
  - `kubernetes/apps/network/traefik/resources/traefik-externalingress.yaml`
  - `kubernetes/apps/network/traefik/resources/kustomization.yaml`
  - `kubernetes/apps/home-automation/zigbee2mqtt/app/helm-values.yaml`

### 4.2 Suppression de la fuite de mot de passe dans `pg-dump` (`database`)
- **Constat :** Le CronJob `pg-dump` écrivait `/.pgpass`, exécutait `cat .pgpass` (affichant le mot de passe superuser PostgreSQL en clair dans les logs Kubernetes à chaque exécution horaire) et passait `postgres://$SUPERUSER:$PASSWORD@...` en argument CLI (visible via `/proc/*/cmdline`).
- **Pourquoi agir ainsi :** Remplacer par `/tmp/.pgpass` créé sous `umask 077`, supprimer `cat .pgpass`, appeler `pg_dump -h ... -U "$SUPERUSER" -d ...` (supportant `cnpg-cluster-rw` et `postgis-cluster-rw`), nettoyer le fichier sur `EXIT` et désactiver `automountServiceAccountToken` coupe immédiatement la fuite de secret dans les logs et les métadonnées de processus.
- **Fichier modifié :** `kubernetes/apps/database/pg-dump/app/helm-values.yaml`.

### 4.3 Durcissement du bootstrap Vault & nettoyage VSO (`vault`, `default`)
- **Constat :** `vault-config.yaml` définissait encore le rôle wildcard `rlall` (`*/*` → `plcall` donnant accès en lecture à tout `kv-v2/data/*`) et écrivait les clés d'unseal ainsi que le root token dans `/var/tmp/vault*`. Par ailleurs, `vault-secrets-operator` conservait un bloc `kubeRbacProxy` mort depuis la chart `2.0.0`.
- **Pourquoi agir ainsi :** Aucun `VaultAuth` actif n'utilisait `rlall` (seul `rabbitmq` commenté le référençait), et `/var/tmp` sur le pod live ne contenait plus les fichiers de clés. Supprimer `rlall`/`plcall` et garder les clés d'unseal en mémoire uniquement pendant l'init protège les futurs bootstraps/reconstructions, tout en préparant le terrain pour la suppression live de `rlall` en Vague 2.
- **Fichiers modifiés :** `kubernetes/apps/vault/vault/app/vault-config.yaml`, `kubernetes/apps/default/rabbitmq/resources/rabbitmq-auth.yaml`, `kubernetes/apps/vault/vault-secrets-operator/app/helm-values.yaml`.

### 4.4 Durcissement Coder, kubeconfig & haute disponibilité Authentik (`default`)
- **Constat :** `CODER_DANGEROUS_ALLOW_PATH_APP_SHARING` était à `"true"` malgré un certificat wildcard `*.code.dartus.fr` prêt ; `/home/coder/.kube/config` était en `0664` (lisible par tout utilisateur du système) ; `authentik-server` tournait avec 1 seul réplica sans PDB (point de défaillance unique bloquant le ForwardAuth et l'OIDC de tout le cluster lors d'un reboot ou d'une mise à jour).
- **Pourquoi agir ainsi :** Désactiver le partage d'apps par chemin supprime les risques de partage de cookies/origine entre apps de workspace sur le domaine principal `code.dartus.fr` (en conservant `CODER_OIDC_EMAIL_DOMAIN: gmail.com,dartus.fr` car l'admin utilise `@gmail.com`). Passer `.kube/config` en `0600` applique l'hygiène UNIX minimale. Passer Authentik à **2 réplicas** + **PDB `minAvailable: 1`** + requests adaptées (`50m` CPU / `512Mi` RAM) assure la continuité du SSO pendant les maintenances tout en respectant la capacité CPU de `nucoumouk`.
- **Fichiers modifiés :** `kubernetes/apps/default/coder/app/helm-values.yaml`, `kubernetes/apps/default/authentik/app/helm-values.yaml`, `/home/coder/.kube/config` (`chmod 600`).

### 4.5 CI, SOPS, Renovate & hygiène Talos
- **Constat :** Le workflow `.github/workflows/gitops-validate.yaml` n'avait pas de `permissions:` minimales ni d'épinglage par SHA (il utilisait `fluxcd/flux2/action@main`), Renovate automergeait les patchs sans `minimumReleaseAge`, et `talos/secrets.yaml` restait un doublon inutilisé de `talos/talsecret.sops.yaml`.
- **Pourquoi agir ainsi :** Réduire `GITHUB_TOKEN` à `contents: read`, épingler toutes les actions GitHub par commit SHA, vérifier automatiquement en CI que chaque `?*.sops.yaml` est chiffré, imposer 3 jours d'ancienneté avant automerge des patchs et supprimer `talos/secrets.yaml` réduisent la surface supply-chain et les risques de fuite accidentelle en Git.
- **Fichiers modifiés/supprimés :** `.github/workflows/gitops-validate.yaml`, `.renovate/packageRules.json`, suppression de `talos/secrets.yaml`.

---

## 5. Vague 2 — Pourquoi chaque action est recommandée

1. **Compléter les providers & policies Authentik (`traefik`, `piege`, `z2m`, `sonarr`, `trek`)**
   - *Pourquoi :* Sans provider sur l'`Embedded Outpost`, `traefik.dartus.fr`, `piege.dartus.fr` et `z2m.dartus.fr` renvoient `404` hors des 2 IPs admin (impossibles à utiliser via Tailscale ou depuis l'extérieur via SSO). Passer `sonarr` sur `https://` évite les erreurs de callback/cookie mixtes. Restreindre `trek` à un groupe empêche tout compte non-admin Authentik d'y accéder.
2. **Supprimer `rlall` / `plcall` dans Vault live + `rekey` + révocation du root token**
   - *Pourquoi :* Avoir retiré `rlall` de `vault-config.yaml` ne touche que les *nouvelles* initialisations : **dans l'instance Vault en production, `auth/kubernetes/role/rlall` et `plcall` existent toujours**. Aujourd'hui, n'importe quel pod de n'importe quel namespace peut obtenir un token Vault via `rlall` et lire **tous les secrets de `kv-v2/data/*`**. Le `rekey` et la révocation du root token invalident définitivement les clés qui avaient été écrites dans `/var/tmp` à l'initialisation historique.
3. **Rotation du mot de passe superuser PostgreSQL et des secrets historiques Git**
   - *Pourquoi :* Tant que ces identifiants ne sont pas renouvelés, les anciennes valeurs déjà émises dans les logs de `pg-dump` ou présentes dans l'historique Git public restent théoriquement exploitables.
4. **Remplacer le kubeconfig `system:masters` du workspace Coder par un RBAC scopé**
   - *Pourquoi :* `system:masters` contourne tout RBAC Kubernetes et ne peut être révoqué qu'en changeant la CA du cluster. En cas de compromission d'une extension ou d'un projet dans le workspace Coder, l'attaquant obtient un accès admin total immédiat sur tout le cluster. Un `ServiceAccount` dédié (ou OIDC) limite les droits et permet une révocation instantanée.
5. **Résoudre le conflit IP `192.168.1.5` (VIP Talos vs MetalLB `cnpg-cluster-rw-lb`) et créer des pools MetalLB dédiés (`autoAssign: false`)**
   - *Pourquoi :* Talos utilise `192.168.1.5` comme VIP de l'API Kubernetes (`:6443`) tandis que MetalLB annonce la même IP `192.168.1.5` pour PostgreSQL (`cnpg-cluster-rw-lb`), créant une collision ARP L2. Isoler la VIP Talos et attribuer des pools dédiés (`autoAssign: false`) pour `192.168.1.4` (Traefik), `192.168.1.6` (`endlessh`) et CNPG supprime ce conflit et empêche tout vol d'IP lors de créations de services.
6. **Activer CrowdSec AppSec (WAF / virtual patching en mode `fail-open`)**
   - *Pourquoi :* Les agents CrowdSec actuels ne bannissent qu'*après* écriture des logs. AppSec (intégré à la chart officielle CrowdSec + bouncer Traefik `v1.8.5`) inspecte les requêtes HTTP **avant** qu'elles n'atteignent les applications exposées (SQLi, XSS, CVE connues), tout en restant en `fail-open` pour ne jamais provoquer d'indisponibilité.
7. **Réduire la cardinalité Prometheus et ajouter des alertes CNPG / Flux / CrowdSec**
   - *Pourquoi :* `nucoumouk` est à 94 % de CPU requests et ~73 % des séries Prometheus proviennent de métriques verbeuses `apiserver`/`kubelet`. Filtrer ces séries soulage le control-plane, tandis que des alertes sur les `HelmRelease`/`Kustomization` bloqués ou les `DaemonSet` dégradés évitent que des pannes silencieuses ne durent plusieurs jours ou semaines.

---

## 6. Vague 2 — Actions implémentées (points 2, 3, 4, 6, 7)

Les points **2, 3, 4, 6 et 7** de la Vague 2 ont été déployés, puis le point **5** (MetalLB + préparation VIP Talos) a été traité ensuite (seul le point **1** Authentik reste en attente côté UI opérateur) :

- **Point 5 — Pools MetalLB dédiés & préparation VIP Talos `192.168.1.3` :**
  - Découpage du pool `192.168.1.4-192.168.1.7` en 4 `IPAddressPool` `/32` (`autoAssign: false`) dans `kubernetes/apps/network/metallb/resources/` : `traefik-pool` (`192.168.1.4`, namespace `network`), `cnpg-pool` (`192.168.1.5`, namespace `database`), `endlessh-pool` (`192.168.1.6`, namespace `default`) et `metallb-pool` (`192.168.1.7`, réserve).
  - Préparation de la bascule VIP Talos vers `192.168.1.3` dans `talos/talconfig.yaml` (`enp1s0` + `dhcp: true` sur `nucoumouk`) et `talos/patches/global.yaml`, ainsi que l'alignement `eth0` → `enp2s0` dans `talos/patches/nucsamere.yaml` (application à exécuter par l'opérateur avec les upgrades Talos/Kubernetes).

- **Point 2 — Nettoyage Vault live :**
  - Vérification de l'accès OIDC admin (`identity/group/name/admin` → policy `admin`, alias `authentik Admins`).
  - Suppression sur l'instance Vault live de `auth/kubernetes/role/rlall` et de la policy `plcall`.
  - Révocation du root token persistant (`vault token revoke -self`) et suppression de `/home/vault/.vault-token` (`vault token lookup` retourne désormais `403 permission denied`).
  - *Action opérateur restante :* exécuter `vault operator rekey` depuis le poste admin avec 2 des 3 clés d'unseal Bitwarden pour renouveler les parts Shamir sans jamais les exposer dans un pod.
- **Point 3 — Rotation du mot de passe superuser PostgreSQL :**
  - Nouveau mot de passe 32 caractères généré en mémoire et poussé dans `kv-v2/postgresql/superuser` (version 2).
  - Ajout du label `cnpg.io/reload: "true"` dans `kubernetes/apps/database/cnpg/resources/cnpg-superuser-secret.yaml` pour que CloudNativePG propage automatiquement les futures rotations VSO.
  - Rechargement vérifié sur `cnpg-cluster` et `postgis-cluster` (`superuserSecretVersion: 326248378`) et validé de bout en bout par un job `pg-dump-rotate-verify` (`done`, sans fuite de mot de passe).
  - *Action opérateur restante :* mettre à jour `DB-superuser-password` dans `kubernetes/apps/vault/vault/app/vault-secret.sops.yaml` depuis un poste disposant de `sops` + clé `age` pour une éventuelle reconstruction complète, et planifier la rotation des identifiants externes historiquement exposés dans l'historique Git.
- **Point 4 — RBAC scopé pour le workspace Coder :**
  - Création de `kubernetes/apps/default/coder/app/workspace-rbac.yaml` (`ServiceAccount`, `Secret` token, `ClusterRole` et `ClusterRoleBinding` `coder-workspace-operator` : exploitation workloads/Flux/CRDs autorisée, lecture seule sur `secrets`/`rbac`/`nodes`/`CRDs`, aucun droit d'écriture sur `secrets` ou `rbac`, aucun `impersonate`/`escalate`, aucun `system:masters`).
  - Remplacement du kubeconfig `/home/coder/.kube/config` (`chmod 600`) par le token révocable `coder-workspace-operator`.
- **Point 6 — CrowdSec AppSec (WAF en ligne fail-open) :**
  - Activation d'`appsec.enabled: true` (`crowdsecurity/appsec-virtual-patching`, `crowdsecurity/appsec-generic-rules`) et des `ServiceMonitor` (`release: kube-prometheus-stack`) dans `kubernetes/apps/network/crowdsec/app/helm-values.yaml`.
  - Configuration côté Traefik dans `kubernetes/apps/network/traefik/resources/traefik-plugin-crowdsec.yaml` avec `crowdsecAppsecEnabled: true` et paramètres fail-open (`crowdsecAppsecFailureBlock: false`, `crowdsecAppsecUnreachableBlock: false`, `crowdsecAppsecUnreadableBodyBlock: false`).
- **Point 7 — Cardinalité Prometheus & alertes plateforme :**
  - Passage de `cAdvisorInterval` à `30s` et filtrage `metricRelabelings` des buckets d'histogrammes bruyants (`apiserver`, `kubelet`, `csi`, `workqueue`, `rest_client`, `etcd`) et métriques `go_gc_duration_seconds`/`go_memstats_*` et `container_*` dans `kubernetes/apps/observability/kube-prometheus-stack/app/helm-values.yaml`.
  - Création de `kubernetes/apps/observability/kube-prometheus-stack/app/homelab-alerts.yaml` (`PrometheusRule/homelab-platform-alerts`) couvrant Flux (`FluxResourceNotReady`, `FluxHelmReleaseUpgradeOrRollbackFailed`), CNPG & sauvegardes (`CNPGPodCrashLooping`, `CNPGPodNotReady`, `DatabaseBackupJobFailed`) et sécurité (`CrowdSecAgentDaemonSetUnavailable`, `CrowdSecAppSecDown`, `AuthentikServerDegraded`).

---

## 7. Bonnes pratiques Vault init & stockage dans Bitwarden

Pour récupérer les clés d'unseal et le root token lors d'une initialisation (ou d'un `rekey`) sans jamais les écrire dans `/var/tmp` ni dans les logs du pod :

1. **Ne plus automatiser `vault operator init` dans `postStart` :** démarrer `vault-0` puis initialiser **en interactif depuis le poste admin** (`kubectl -n vault exec -it vault-0 -- vault operator init -key-shares=3 -key-threshold=2`) : les clés ne s'affichent que dans le terminal local pour être copiées directement dans Bitwarden.
2. **Option encore plus sûre — chiffrement PGP (`-pgp-keys`) :** passer les clés publiques GPG/PGP des opérateurs à `vault operator init -pgp-keys=...` ou `vault operator rekey -pgp-keys=...`. Même en cas de capture d'écran ou de buffer terminal, les parts Shamir restent chiffrées et déchiffrables uniquement sur le poste de l'opérateur.
3. **Auto-Unseal (Zéro manipulation régulière) :** en homelab, utiliser le mode Transit (ou KMS externe) permet d'éviter de saisir les clés d'unseal après chaque redémarrage de nœud tout en conservant la clé de récupération au coffre Bitwarden.
4. **Root token à usage unique :** ne jamais conserver le root token dans Bitwarden pour l'usage courant ni dans `/home/vault/.vault-token`. S'en servir uniquement pour configurer l'auth OIDC (`authentik Admins` → policy `admin`) et les rôles Kubernetes, puis le révoquer (`vault token revoke -self`). En cas d'urgence absolue sans OIDC, un root token temporaire peut être régénéré à la demande via `vault operator generate-root` avec 2/3 clés d'unseal.

---

## 8. Vague 3 — Fenêtre de maintenance (aperçu)

- **Durcissement Talos** (avec `talhelper genconfig` + `talosctl validate` + diff avant apply) : correction de `eth0` → `enp2s0` dans `talos/patches/nucsamere.yaml`, pare-feu ingress Talos, bind localhost des métriques control-plane, `kubeReserved`/`systemReserved`, taint control-plane et rééquilibrage des workloads hors `nucoumouk`.
- **Migration CNI Flannel → Cilium (chart officielle)** avec remplacement de `kube-proxy`, puis déploiement progressif de `CiliumNetworkPolicy` (default-deny + egress restreint).
- **Pod Security Admission (PSA) :** vérification et resserrement progressif des labels par namespace (`enforce=baseline` partout où les workloads le permettent).
