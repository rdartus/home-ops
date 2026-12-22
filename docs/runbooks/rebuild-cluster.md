# Runbook — Reconstruction complète & DR (`klusterfox`)

Procédure pas-à-pas pour reconstruire intégralement le cluster `klusterfox` depuis zéro (réinstallation Talos bare-metal + bootstrap Cilium + Flux + Vault PGP + restauration optionnelle des données).

---

## Pré-requis poste opérateur

- Outils CLI : `topf`, `talosctl`, `kubectl`, `flux`, `jq`, `gpg` (avec la clé privée correspondant à l’empreinte **`8A3A BD0A FD67 56A6 D99B 141A 2FBA C0A6 F37A DB59`** — `vault Klusterfox <jeanvoitouh@gmail.com>`).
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
2. Installer `flux-operator` puis `flux-instance` (ou `flux install` / `helm install`) conformément à `kubernetes/apps/flux-system/flux-operator/`.
3. Flux réconcilie automatiquement les couches de fondation dans l’ordre strict :
   - **L0 :** `prometheus-operator-crds`, `cert-manager`, `local-path-provisioner`, `kubernetes-replicator`
   - **L1 :** `cert-manager-selfsigned`, `cert-manager-webhook`, `cilium` (adopte le bootstrap Talos + active Hubble & métriques)
   - **L2 :** `cilium-resources`, `vault` (démarre et exécute `initScript.sh`)

Attendre que `pod/vault-0` soit `Running` (son `readinessProbe` passe au vert même non initialisé/scellé).

---

## Phase 2 — Déchiffrement PGP, unseal et seeding Vault

Lors du premier démarrage sur un PVC `/vault/data` vierge, `initScript.sh` exécute automatiquement `vault operator init` avec **3 parts Shamir (seuil 2)** et le **root token** chiffrés avec la clé publique PGP **`vault-pgp.b64`** (`8A3A BD0A FD67 56A6 D99B 141A 2FBA C0A6 F37A DB59`). Aucune clé en clair n’est écrite sur disque ni dans les logs.

1. Récupérer le JSON chiffré (depuis le PVC ou les logs du pod) :
   ```bash
   kubectl -n vault exec vault-0 -- cat /vault/data/init-pgp.json > /tmp/vault-init-pgp.json
   # Fallback si besoin : kubectl -n vault logs vault-0
   ```
2. Déchiffrer localement avec `gpg` (sans jamais envoyer la clé privée dans le cluster) :
   ```bash
   for i in 0 1 2; do
     echo "=== UNSEAL KEY $((i+1)) ==="
     jq -r ".unseal_keys_b64[$i]" /tmp/vault-init-pgp.json | base64 -d | gpg --decrypt
     echo ""
   done

   echo "=== ROOT TOKEN ==="
   jq -r '.root_token' /tmp/vault-init-pgp.json | base64 -d | gpg --decrypt
   echo ""
   ```
   > **Stocker immédiatement les 3 clés d’unseal déchiffrées dans Bitwarden** (en entrées séparées).
3. Déverrouiller Vault avec 2 des 3 parts Shamir :
   ```bash
   kubectl -n vault exec -it vault-0 -- vault operator unseal
   kubectl -n vault exec -it vault-0 -- vault operator unseal
   ```
4. Exécuter le script idempotent de seeding (le root token est transmis par **stdin**, jamais en argument CLI ni dans `~/.vault-token`) :
   ```bash
   jq -r '.root_token' /tmp/vault-init-pgp.json | base64 -d | gpg --decrypt | \
     kubectl -n vault exec -i vault-0 -- /bin/sh /config/scripts/bootstrapVault.sh
   ```
5. Vérifier que `vault-secrets-operator` passe au vert :
   ```bash
   kubectl -n vault get vaultconnection default
   flux get ks -A
   ```

> **Astuce — Migrer le Vault live existant vers la clé PGP (sans reconstruire) :**
> ```bash
> kubectl -n vault exec -it vault-0 -- vault operator rekey -init \
>   -key-shares=3 -key-threshold=2 \
>   -pgp-keys=/config/scripts/vault-pgp.b64,/config/scripts/vault-pgp.b64,/config/scripts/vault-pgp.b64
> # Puis exécuter 2x `vault operator rekey` avec 2/3 anciennes clés Bitwarden,
> # et déchiffrer les nouvelles parts retournées avec `base64 -d | gpg --decrypt`.
> ```

---

## Phase 3 — Bascules DR (restauration des données)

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

## Phase 4 — Configuration OIDC Vault (post-Authentik) & nettoyage

Une fois `default/authentik` et `https://authentik.dartus.fr/application/o/vault/` prêts :

1. Configurer l’authentification OIDC et le mapping du groupe `authentik Admins` → policy `admin` (script idempotent, token lu par stdin) :
   ```bash
   jq -r '.root_token' /tmp/vault-init-pgp.json | base64 -d | gpg --decrypt | \
     kubectl -n vault exec -i vault-0 -- /bin/sh /config/scripts/configureOidc.sh
   ```
2. Vérifier la connexion OIDC sur `https://vault.dartus.fr` avec un compte membre de `authentik Admins`.
3. **Révoquer le root token** et supprimer les artefacts chiffrés temporaires :
   ```bash
   jq -r '.root_token' /tmp/vault-init-pgp.json | base64 -d | gpg --decrypt | \
     kubectl -n vault exec -i vault-0 -- sh -c 'IFS= read -r VAULT_TOKEN && export VAULT_TOKEN && vault token revoke -self'
   kubectl -n vault exec vault-0 -- rm -f /vault/data/init-pgp.json
   rm -f /tmp/vault-init-pgp.json
   ```
   *(En cas d’urgence future sans OIDC, un root token temporaire peut être régénéré avec 2/3 clés d’unseal via `vault operator generate-root`.)*

---

## Vérification finale

```bash
flux get sources all -A
flux get ks -A
flux get hr -A
kubectl get pods -A --field-selector=status.phase!=Running,status.phase!=Succeeded
kubectl get clusterissuer,certificate -A
```
