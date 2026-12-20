# Procédures d'exploitation

## Pré-requis locaux

Les scripts de validation nécessitent `bash`, `git`, `yq`, `kubectl`, `flux` et, selon l'audit, `ssh`, `psql`, `jq` et les utilitaires POSIX. Les versions exactes des binaires locaux ne sont pas centralisées dans le dépôt.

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

Les ressources CNPG, pg-dump, pg-dump-sync, pg-loader et pg-restore sont regroupées sous `kubernetes/apps/database/`. `scripts/immich-audit.sh` peut comparer les fichiers NAS avec la base Immich et utilise soit l'IP MetalLB PostgreSQL, soit un fallback `kubectl exec` vers le pod primaire.

### Sauvegardes PostgreSQL sur le NAS

`pg-dump` produit les dumps horaires sur `pvc-db-tmp` à la minute 10, en publiant chaque fichier par renommage après la fin de `pg_dump`. `pg-dump-sync` les copie à la minute 20 vers le PVC SMB `pvc-db-backups`, monté depuis `//nascobar.dartus.fr/jeantasse/db-backups` avec le secret `smb-secret` fourni par Vault. Chaque fichier est copié sous un nom temporaire puis renommé atomiquement ; un échec laisse donc le dump local disponible et fait échouer le Job/CronJob pour permettre la reprise. Les fichiers NAS de plus de 30 jours sont supprimés après une copie réussie.

### Publication Git LFS et reconstruction

Le CronJob `pg-dump-sync-publisher` s'exécute chaque jour à 00:30, après le
dump de 00:10. Il clone `main` du dépôt GitLab
`git@gitlab.com:k3s-pi1/dump-k3s.git` avec la clé SSH matérialisée par
`ssh-secret`, remplace les fichiers `dump_*` uniquement après leur copie
complète, puis publie les objets avec Git LFS. Le Job échoue sur toute erreur
Git, SSH ou LFS ; la copie NAS et les dumps locaux ne sont alors pas supprimés.
Un changement est contrôlé explicitement avec `git status`, donc aucun commit
vide n'est créé.

Le premier passage du mois force la branche `previous` à pointer vers le
dernier commit publié de `main`, avant de pousser le nouveau commit sur `main`.
La branche `previous` n'est jamais modifiée si cette rotation échoue. Vérifier
les deux branches et les objets LFS avant de considérer la sauvegarde valide :

```bash
git ls-remote git@gitlab.com:k3s-pi1/dump-k3s.git refs/heads/main refs/heads/previous
git -C /chemin/vers/dump-k3s lfs fsck
kubectl -n database get cronjob pg-dump-sync pg-dump-sync-publisher
kubectl -n database get jobs --sort-by=.status.startTime
```

Lors d'une reconstruction, `pg-restore` utilise le même `ssh-secret` et
`ghcr.io/rdartus/git-sync` épinglé, avec `--ref=main`, `--git-LFS=true` et
`--one-time`. Le conteneur de restauration dépend de ce synchroniseur et ne
lit `/data/dump-k3s` qu'après le téléchargement Git LFS. Vérifier les logs
`git-sync` avant de lancer une restauration ; une clé, une branche ou un objet
LFS manquant doit faire échouer le Job plutôt que restaurer un jeu incomplet.

Vérifier régulièrement le résultat avec :

```bash
kubectl -n database get cronjob pg-dump pg-dump-sync
kubectl -n database get jobs --sort-by=.status.startTime
kubectl -n database get pvc pvc-db-tmp pvc-db-backups
```

### Tester une restauration PostgreSQL isolée

`pg-restore-test` est désactivé par défaut. Pour l'activer, décommenter
temporairement `./pg-restore-test/ks.yaml` dans
`kubernetes/apps/database/kustomization.yaml`, puis valider et pousser le
changement. Le Job utilise le même dépôt Git LFS, `ssh-secret` et
`pvc-db-tmp` que les sauvegardes, mais démarre PostgreSQL sur un `emptyDir` et
ne contacte jamais `cnpg-cluster`.

Le dump sélectionné est la valeur `DUMP_NAME` dans
`kubernetes/apps/database/pg-restore-test/app/helm-values.yaml` (par défaut
`dump_immich`). Modifier cette valeur avant la réconciliation pour tester un
autre fichier `dump_*`. La restauration temporaire ignore les propriétaires et
les ACL afin de rester indépendante des rôles du cluster de production.
Vérifier le Job et ses journaux :

```bash
kubectl -n database get jobs
kubectl -n database logs job/pg-restore-test -c gitsync
kubectl -n database logs job/pg-restore-test -c restore
```

Un dump absent ou un échec de synchronisation doit laisser un Job en échec
avec un message explicite. Après un test terminé, supprimer uniquement le Job
pour permettre une nouvelle exécution :

```bash
kubectl -n database delete job pg-restore-test
```

Après les essais, commenter de nouveau la Kustomization et la réconcilier afin
que ce test reste hors de l'activation normale de la base de données.

Pour restaurer un dump NAS, copier le fichier choisi depuis le partage vers `pvc-db-tmp` (ou un PVC temporaire dans `database`) sans supprimer les autres dumps, puis suivre la procédure `pg-restore` existante. Vérifier le fichier avec `pg_restore --list`, lancer la restauration selon la base cible, puis contrôler les logs du Job et l'état de l'application. Les identifiants NAS restent fournis par Vault ; ils ne doivent pas être extraits du dépôt.

Ce homelab ne définit pas de RPO/RTO formels et accepte de l'indisponibilité. La priorité déclarée est de préserver les données lors d'un teardown complet ; la rétention PostgreSQL est ici limitée à 30 jours sur le NAS. Toute procédure de restauration doit documenter la classe de données, la source choisie entre Longhorn et PostgreSQL, l'impact sur les applications et la vérification post-restore.

## CI

`.github/workflows/gitops-validate.yaml` installe `jq`, `yq`, `kubectl` et Flux, puis exécute la validation Kustomize et le preflight Flux pour les changements sous `kubernetes/`, `scripts/`, `.githooks/` ou le workflow lui-même.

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