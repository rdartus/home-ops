# Runbook — Reconstruction complète & DR (`klusterfox`)

Procédure pas-à-pas pour reconstruire intégralement le cluster `klusterfox` depuis zéro (réinstallation Talos bare-metal + bootstrap Cilium + Flux).

Une fois Talos et Flux (`sops-age`) amorcés, **toute la reconstruction est 100 % automatique (zéro action manuelle)** :
- `cilium-bootstrap` (Job inline Talos) rend les nœuds `Ready` avant Flux ;
- `vault-0` s’initialise, se déverrouille en mémoire, se peuple (`bootstrapVault.sh`), stocke temporairement le root token dans `Secret vault/vault-bootstrap-token` et fait immédiatement un **rekey PGP** de la clé d’unseal permanente dans `/vault/data/unseal-pgp.json` ;
- Flux déploie VSO, CNPG, Traefik, Authentik et toutes les applications ;
- le Job Flux `vault/vault-oidc` configure automatiquement l’authentification OIDC Authentik, **révoque le root token temporaire** et **supprime `Secret vault/vault-bootstrap-token`**.

*(Seules les bascules de restauration de données Longhorn / PostgreSQL restent volontairement opt-in pour ne jamais écraser un cluster en production par erreur.)*

---

## Pré-requis poste opérateur

- Outils CLI : `topf`, `talosctl`, `kubectl`, `flux`, `jq`, `gpg` (avec la clé privée correspondant à l’empreinte **`8A3A BD0A FD67 56A6 D99B 141A 2FBA C0A6 F37A DB59`** — `vault Klusterfox <jeanvoitouh@gmail.com>` — uniquement nécessaire pour archiver la clé d’unseal permanente après le rebuild ou déverrouiller après un futur reboot).
- Clé privée `age` SOPS (`~/.config/sops/age/keys.txt`).
- Clé de déploiement SSH Git (`git-ssh-auth`) pour le dépôt `github.com/rdartus/home-ops`.

---

## Phase 0 — Talos & Cilium bootstrap

1. Rendre et valider les configurations Talos :
   ```bash
   cd talos
   topf render -o output
   talosctl validate --config output/nucoumouk.yaml --mode metal
   talosctl validate --config output/nucsamere.yaml --mode metal
   ```
   > **Note :** Ne régénérer `talos/talsecret.sops.yaml` que pour une reconstruction volontaire totale sans réutilisation des secrets existants.
2. Appliquer la config sur les nœuds en mode maintenance puis amorcer etcd :
   ```bash
   talosctl apply-config --insecure -n 192.168.1.21 --file output/nucoumouk.yaml
   talosctl apply-config --insecure -n 192.168.1.20 --file output/nucsamere.yaml
   talosctl --talosconfig ./talosconfig -n 192.168.1.21 -e 192.168.1.21 bootstrap
   ```
3. Le `KubeInlineManifestConfig` `cilium-bootstrap` ([`talos/control-plane/04-cni-cilium.yaml.tpl`](../../talos/control-plane/04-cni-cilium.yaml.tpl)) lance automatiquement le Job idempotent `kube-system/cilium-bootstrap` via KubePrism (`127.0.0.1:7445`), installe Cilium (sans `ServiceMonitor` ni Hubble), supprime son `ClusterRoleBinding`, puis expire au bout de 5 min.
4. Récupérer le `kubeconfig` et vérifier que les deux nœuds passent `Ready` :
   ```bash
   talosctl --talosconfig ./talosconfig -n 192.168.1.21 -e 192.168.1.21 kubeconfig
   kubectl get nodes -o wide
   ```

---

## Phase 1 — Bootstrap Flux

1. Créer le namespace `flux-system` et injecter le secret `sops-age` (et `git-ssh-auth` si non déchiffré par SOPS avant le premier sync) :
   ```bash
   kubectl create namespace flux-system
   kubectl -n flux-system create secret generic sops-age \
     --from-file=age.agekey="$HOME/.config/sops/age/keys.txt"
   ```
2. Installer `flux-operator` puis `flux-instance` conformément à `kubernetes/apps/flux-system/flux-operator/`.
3. Flux réconcilie automatiquement toutes les couches sans aucune intervention :
   - **L0 :** `prometheus-operator-crds`, `cert-manager`, `local-path-provisioner`, `kubernetes-replicator`
   - **L1 :** `cert-manager-selfsigned`, `cert-manager-webhook`, `cilium` (adopte le bootstrap Talos + active Hubble & métriques)
   - **L2 :** `cilium-resources`, `vault` (init auto, unseal auto, seeding, Secret temporaire `vault-bootstrap-token`, rekey PGP de la clé d’unseal permanente)
   - **L3+ :** `vault-secrets-operator`, `crowdsec`, `traefik`, `longhorn`, `cnpg-resources`, `authentik`, toutes les applications
   - **Post-Authentik :** `vault/vault-oidc` (Job idempotent `vault-oidc-bootstrap`)

---

## Phase 2 — Ce que fait Vault automatiquement (+ archivage PGP non bloquant)

Sur un PVC `/vault/data` vierge, le hook `postStart` (`initScript.sh`) exécute automatiquement :
1. `vault operator init -key-shares=1 -key-threshold=1` **en mémoire uniquement** (aucune clé d’unseal en clair sur disque).
2. `vault operator unseal` immédiat avec la clé temporaire en RAM.
3. Exécution de `bootstrapVault.sh` (moteur `kv-v2`, auth `kubernetes`, tous les secrets, policies dont `plcvault-oidc`, et rôles dont `rlvault-oidc`).
4. Création du Secret temporaire en clair `vault/vault-bootstrap-token` (contenant le root token éphémère, via RBAC minimal `vault-bootstrap-token-writer`).
   - *En cas de diagnostic avant le démarrage d’Authentik uniquement :*
     ```bash
     kubectl -n vault get secret vault-bootstrap-token -o jsonpath='{.data.token}' | base64 -d
     ```
5. `vault operator rekey -init -key-shares=1 -key-threshold=1 -pgp-keys=/config/scripts/vault-pgp.b64` puis completion via la clé temporaire en RAM : **la clé temporaire est invalidée définitivement** et la clé d’unseal permanente chiffrée PGP (`8A3A BD0A FD67 56A6 D99B 141A 2FBA C0A6 F37A DB59`) est écrite dans `/vault/data/unseal-pgp.json` (et affichée dans les logs du pod).

### Archivage post-rebuild de la clé d’unseal permanente (non bloquant)

Une fois le cluster revenu (sans urgence, le Vault tourne déjà déverrouillé) :
```bash
kubectl -n vault exec vault-0 -- cat /vault/data/unseal-pgp.json > /tmp/vault-unseal-pgp.json
jq -r '.keys_base64[0]' /tmp/vault-unseal-pgp.json | base64 -d | gpg --decrypt
```
1. Enregistrer la clé d’unseal déchiffrée dans **Bitwarden**.
2. Supprimer les artefacts temporaires :
   ```bash
   kubectl -n vault exec vault-0 -- rm -f /vault/data/unseal-pgp.json
   rm -f /tmp/vault-unseal-pgp.json
   ```

> **Astuce — Migrer le Vault live existant vers 1 part Shamir + clé PGP (sans reconstruire) :**
> ```bash
> kubectl -n vault exec -it vault-0 -- vault operator rekey -init \
>   -key-shares=1 -key-threshold=1 \
>   -pgp-keys=/config/scripts/vault-pgp.b64
> # Puis exécuter `vault operator rekey` avec le quorum actuel (ex: 2/3 anciennes clés Bitwarden),
> # et déchiffrer la nouvelle part retournée avec `base64 -d | gpg --decrypt`.
> ```

---

## Phase 3 — Bascules DR (restauration des données, opt-in)

Par défaut, les ressources de restauration sont commentées afin qu’un cluster normal ne réécrase jamais ses données live. Pour une reconstruction **avec restauration de données** :

1. **Volumes Longhorn (`longhorn-restore`) :**
   - Une fois `longhorn-resources` prêt, décommenter et ajuster `spec.systemBackup` dans [`kubernetes/apps/longhorn-system/longhorn/restore/sytemRestore.yaml`](../../kubernetes/apps/longhorn-system/longhorn/restore/sytemRestore.yaml).
   - Pousser et attendre que `longhorn-restore` atteigne `Completed`.
2. **Bases PostgreSQL (`pg-restore`) :**
   - Vérifier les sauvegardes (`restic`/kDrive ou dépôt Git LFS `dump-k3s`).
   - Décommenter `- ./pg-restore/ks.yaml` dans [`kubernetes/apps/database/kustomization.yaml`](../../kubernetes/apps/database/kustomization.yaml).
   - Si nécessaire, décommenter temporairement `- name: pg-restore` dans les `ks.yaml` des applications consommatrices (`authentik`, `immich`, `mealie`, `sonarr`, `radarr`, `prowlarr`, `onlyoffice`) avant leur premier démarrage.
   - Suivre les logs du Job `pg-restore`, puis **re-commenter** `pg-restore` dans Git une fois la restauration terminée.

---

## Phase 4 — Configuration OIDC Vault (automatique via Flux `vault/vault-oidc`)

Dès que `vault/vault`, `default/authentik` et `network/traefik-resources` sont `Ready`, la Kustomization Flux `vault/vault-oidc` lance automatiquement le Job idempotent `vault/vault-oidc-bootstrap` :
1. Attend que Vault soit initialisé/déverrouillé/actif et que `https://authentik.dartus.fr/application/o/vault/.well-known/openid-configuration` réponde.
2. S’authentifie via son `ServiceAccount` (`vault-oidc-bootstrap`) et le rôle Kubernetes **`rlvault-oidc`** (policy minimale `plcvault-oidc`).
3. Active `auth/oidc` si absent, configure le rôle `reader`, `auth/oidc/config`, le groupe externe `admin` (policy `admin`) et l’alias `authentik Admins`.
4. Si le Secret `vault/vault-bootstrap-token` existe : **révoque le root token temporaire dans Vault** (`POST /v1/auth/token/revoke-self`) puis **supprime le Secret**.

### Provisionnement initial unique sur le Vault live déjà initialisé

Sur le cluster live existant (où `initScript.sh` ne repasse pas car `Initialized=true`), créer une seule fois la policy et le rôle Kubernetes pour que `vault/vault-oidc` passe immédiatement au vert :
```bash
kubectl -n vault exec -it vault-0 -- sh -c '
  vault login
  vault policy write plcvault-oidc /config/scripts/vault-oidc-policy.json
  vault write auth/kubernetes/role/rlvault-oidc \
    bound_service_account_names=vault-oidc-bootstrap \
    bound_service_account_namespaces=vault \
    policies=plcvault-oidc \
    audience=vault \
    ttl=15m
'
```
*(Fallback break-glass manuel : `/config/scripts/configureOidc.sh` reste conservé dans `ConfigMap/vault-scripts` en cas d’urgence.)*

---

## Vérification finale

```bash
flux get sources all -A
flux get ks -A
flux get hr -A
kubectl -n vault get job vault-oidc-bootstrap
kubectl get pods -A --field-selector=status.phase!=Running,status.phase!=Succeeded
kubectl get clusterissuer,certificate -A
```
