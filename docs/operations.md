# Procédures d'exploitation

## Pré-requis locaux

Les scripts de validation nécessitent `bash`, `git`, `uv`, `kubectl`, `flux` et, selon l'audit, `ssh`, `psql`, `jq` et les utilitaires POSIX. Les versions exactes des binaires locaux ne sont pas centralisées dans le dépôt.

## Activer les hooks

```bash
git config core.hooksPath .githooks
```

Le hook pre-commit valide les références Kustomize staged, régénère le graphe Flux et stage `README.md`. Le hook pre-push lance le dry-run Flux.

## Hooks Git et intégrité documentaire

Le hook `pre-commit` est bloquant : il exige `scripts/validate-kustomization-paths.sh` et `uv`, valide les Kustomizations staged, puis exécute `uv run scripts/flux-graph.py --update-readme` et ajoute `README.md` au commit. Le graphe Mermaid de `README.md` ne doit donc pas être modifié manuellement.

Le hook `pre-push` est bloquant : il exige `scripts/flux-preflight.sh` et lance le build Flux dry-run sur les Kustomizations actives. Les deux hooks utilisent `set -euo pipefail` ; une dépendance manquante ou une validation en échec arrête l'opération.

## Valider les manifests

```bash
bash scripts/validate-kustomization-paths.sh --all
bash scripts/flux-preflight.sh
```

Le premier script vérifie les références locales puis exécute `kubectl kustomize`. Le second construit chaque Flux Kustomization active avec `flux build kustomization --dry-run` et ignore `_archive/` par défaut.

Pour inclure l'archive :

```bash
bash scripts/flux-preflight.sh --include-archive
```

## Mettre à jour le graphe

```bash
uv run scripts/flux-graph.py --update-readme
```

Le script lit les `ks.yaml`, extrait les `dependsOn` et remplace le bloc Mermaid de la section `Cluster layout` dans `README.md`.

## Modifier Talos

Après modification de `talos/topf.yaml`, de `talos/schematics/` ou d'un patch (`talos/all/`, `talos/control-plane/`, `talos/node/`) :

```bash
cd talos
topf schematic-ids
topf render -o output
talosctl validate --config output/nucoumouk.yaml --mode metal
talosctl validate --config output/nucsamere.yaml --mode metal
topf apply --dry-run
```

Comparer ensuite le diff affiché par `topf apply --dry-run` (code de sortie `2` si un diff est présent) avec la configuration déployée avant application. Pour un changement day-2, utiliser `topf apply` (ou `topf upgrade --nodes-filter '^<host>$'` pour un upgrade Talos nœud par nœud). Pour une reconstruction complète, vérifier l'endpoint control plane avant toute commande de reset, confirmer explicitement qu'un wipe est voulu, puis appliquer la configuration et le bootstrap dans l'ordre décrit dans `docs/runbooks/upgrade-talos.md`.

Ne pas régénérer `talos/talsecret.sops.yaml` sur le cluster existant ; cette opération est réservée à une reconstruction complète volontaire.

## Gérer les secrets

- Ne jamais produire ou committer de secret déchiffré.
- Vérifier `.sops.yaml` avant d'ajouter un fichier sensible.
- Pour les secrets runtime, suivre le circuit Vault `VaultAuth`/`VaultStaticSecret` existant dans le namespace concerné.
- Ne pas contourner Flux par une modification impérative durable ; une opération manuelle doit être suivie de la correction de l'état Git si elle doit persister.

## Bases et restauration

Les ressources CNPG, `pg-dump`, `pg-restore` et `pg-restore-test` sont regroupées sous `kubernetes/apps/database/`. `scripts/immich-audit.sh` peut comparer les fichiers NAS avec la base Immich et utilise soit l'IP MetalLB PostgreSQL, soit un fallback `kubectl exec` vers le pod primaire.

### Sauvegardes PostgreSQL via restic (NAS + kDrive)

Le CronJob `pg-dump` s'exécute chaque jour à `03:00` (`schedule: "0 3 * * *"`). Son `initContainer` `dump` génère les dumps `pg_dump -Fc -Z 0` des bases des 3 clusters CNPG (`cluster-cnpg-rw`, `cluster-immich-rw`, `cluster-postgis-rw`) dans `/db`, puis le conteneur `main` (`restic-rclone`) les pousse dans deux dépôts `restic` (NAS SMB et kDrive `rclone:kdrive:backups-cnpg`, host `cnpg`) avec rétention (`keep 7 daily, 4 weekly, 6 monthly`).

Le token OAuth Infomaniak kDrive est lu dynamiquement depuis Vault (`kv-v2/data/backup/kdrive`) et, en cas de rotation par `rclone`, réécrit dans Vault à la fin du Job. Avant un rebuild complet depuis zéro, penser à vérifier que `vault-secret.sops.yaml` (`stringData.infomaniak_token`) est à jour par rapport au secret live `backup-kdrive-secret` (voir [`docs/runbooks/rebuild-cluster.md`](runbooks/rebuild-cluster.md)).

Vérifier régulièrement le résultat avec :

```bash
kubectl -n database get cronjob pg-dump pg-restore-test
kubectl -n database get jobs --sort-by=.status.startTime
kubectl -n database logs job/<nom-du-job> -c main
```

### Restauration et test isolé (`pg-restore` / `pg-restore-test`)

- `pg-restore` est désactivé par défaut (commenté dans `kubernetes/apps/database/kustomization.yaml`). Lors d'une reconstruction, son `initContainer` `fetch` exécute `restic restore latest --host cnpg --target /data` depuis kDrive (avec fallback sur `backup-kdrive-secret`), puis `main` restaure les 12 dumps via `pg_restore --clean --create --if-exists`. La procédure complète (suspension de `pg-dump`, timeouts à `60m`, dépendances des 10 consommateurs CNPG) est décrite dans [`docs/runbooks/rebuild-cluster.md`](runbooks/rebuild-cluster.md).
- `pg-restore-test` est un CronJob hebdomadaire (`0 4 * * 0`) qui restaure et valide automatiquement un dump sur une instance PostgreSQL éphémère sans contacter les clusters de production.

Ce homelab ne définit pas de RPO/RTO formels et accepte de l'indisponibilité. La priorité déclarée est de préserver les données lors d'un teardown complet. Toute procédure de restauration doit documenter la classe de données, la source choisie entre Longhorn et PostgreSQL, l'impact sur les applications et la vérification post-restore.

## CI

`.github/workflows/gitops-validate.yaml` installe `uv`, `kubectl` et Flux, puis exécute la validation Kustomize et le preflight Flux pour les changements sous `kubernetes/`, `scripts/`, `.githooks/` ou le workflow lui-même.

## Renovate et mises à jour

Renovate est configuré par `renovate.json` et `.renovate/packageRules.json`.

- Managers actifs : `flux`, `kubernetes`, `helm-values`, `dockerfile` et `custom.regex`.
- Les fichiers Kubernetes suivis sont sous `kubernetes/**/*.yaml` ou `kubernetes/**/*.yml`.
- `_archive/` et `.vscode/` sont ignorés.
- Les mises à jour majeures et mineures restent visibles dans le flux normal Renovate.
- Les patchs applicatifs sont auto-mergés comme PR ; Flux applique ensuite le changement après merge.
- Les patchs Talos et Kubernetes restent sans auto-merge et doivent être fusionnés manuellement.
- Les mises à jour majeures de `kube-prometheus-stack` restent autorisées, tandis que ses mises à jour mineures, patch, pin et digest sont désactivées.
- La règle historique `mysql` sous `kubotheque` limite la version à `>=8.0 <8.1`.
- Les limites Renovate sont désactivées par heure, avec au plus 25 PR et 25 branches concurrentes ; la création des PR est immédiate.

Les managers regex suivent aussi les versions Talos et Kubernetes dans `talos/topf.yaml`.

### Upgrade Talos via PR Renovate

Une PR Talos doit suivre la procédure décrite dans `docs/runbooks/upgrade-talos.md` : vérifier les hashes et les rendus (`topf render`), exécuter `topf apply --dry-run` et `topf upgrade --dry-run`, puis upgrader nœud par nœud (`topf upgrade --nodes-filter '^nucsamere$'` puis `'^nucoumouk$'`) sans `--preserve` (supprimé en Talos 1.14).

### Upgrade Kubernetes via PR Renovate

Une PR Kubernetes doit exécuter `talosctl upgrade-k8s --to <VERSION_SANS_V> --dry-run`, puis lancer l'upgrade réel, aligner `kubernetesVersion` dans `talos/topf.yaml` et contrôler `kubectl version`, `talosctl health` ainsi que les pods non-Running.