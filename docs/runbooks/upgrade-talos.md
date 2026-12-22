# Runbook — Upgrade Talos OS & Kubernetes (`klusterfox`)

Procédure de référence pour mettre à jour Talos Linux et Kubernetes sur le cluster `klusterfox` via [TOPF](https://github.com/postfinance/topf).

## Contexte du cluster

- **Source unique de vérité** : [`talos/topf.yaml`](../../talos/topf.yaml) (`talosVersion`, `kubernetesVersion`, `schematicId` par nœud pointant vers `talos/schematics/`) et les patchs en couches :
  - `talos/all/` (tous les nœuds)
  - `talos/control-plane/` (control-plane uniquement)
  - `talos/node/<host>/` (spécifique à un nœud)
- **Control-plane** : `nucoumouk` (`192.168.1.21`) — VIP endpoint API : `192.168.1.3:6443`
- **Worker** : `nucsamere` (`192.168.1.20`)
- **Stockage** : Longhorn avec `default-replica-count = 1` (`/var/mnt/extra` exposé via `UserVolumeConfig` en Talos >= 1.14) — volumes sensibles aux reboots.
- **Secrets** : `talos/talsecret.sops.yaml` (réutilisé tel quel via `secretsPath: talsecret.sops.yaml`).

## Règles impératives

- **Ne jamais** upgrader tous les nœuds d'un seul coup : procéder **nœud par nœud** avec `--nodes-filter`.
- **Ne jamais** sauter une version mineure Kubernetes (`1.36 → 1.37 → 1.38`).
- **Ne pas** passer `--preserve` sur `talosctl upgrade` (supprimé en Talos 1.14 ; la préservation d'`EPHEMERAL`/`/var` est le comportement par défaut depuis Talos 1.8).
- Vérifier systématiquement la matrice de compatibilité **Talos ↔ Kubernetes ↔ Longhorn** avant de monter de mineure.

## Transition multi-doc Talos 1.13 ↔ 1.14

Les templates `.yaml.tpl` évaluent la version Talos **en cours d'exécution** sur chaque nœud en mode online (`.Node.RuntimeData.TalosVersion`, repli sur `.TalosVersion` en mode offline) :

- **`SecurityProfileConfig`** (`talos/all/02-machine.yaml.tpl`) : `workloadIsolation: false` en Talos >= 1.14 afin que Longhorn/iSCSI puisse accéder au namespace PID/mount hôte (`iscsid`).
- **`UserVolumeConfig` `extra`** (`talos/all/03-kubelet.yaml.tpl`) : remplace `machine.kubelet.extraMounts` (retiré en Talos 1.14) en exposant `/var/mnt/extra` (`volumeType: directory`) sans toucher aux données existantes sur `EPHEMERAL` (`local-path-provisioner` : CNPG, Vault, Redis).
- **`UnattendedInstallConfig`** (`talos/node/<host>/01-install-disk.yaml.tpl`) : remplace `machine.install` en Talos >= 1.14 avec `provisioning.diskSelector.match` sur le modèle du SSD et `wipe: false`.
- **`KubeInlineManifestConfig` `cilium-bootstrap`** (`talos/control-plane/04-cni-cilium.yaml.tpl`) : remplace `cluster.inlineManifests` en Talos >= 1.14 pour amorcer Cilium dès le bootstrap control-plane (sans Flannel ni `kube-proxy`), avant le démarrage de Flux.

## Bootstrap Cilium lors d'une reconstruction complète

Lors d'une réinstallation Talos from scratch, `04-cni-cilium.yaml.tpl` injecte un Job idempotent `kube-system/cilium-bootstrap` en `hostNetwork: true` (`dnsPolicy: Default`) qui parle directement à Talos KubePrism (`127.0.0.1:7445`) :

1. **Si `daemonset/cilium` existe déjà** (ex. lors d'un `talosctl upgrade-k8s` sur cluster vivant), le Job supprime son `ClusterRoleBinding` temporaire et quitte immédiatement en `0` sans toucher au dataplane ; `ttlSecondsAfterFinished: 300` nettoie le Job au bout de 5 min pour éviter tout conflit de champ immuable sur un futur upgrade.
2. **Sur cluster vierge**, le Job rend le chart `oci://quay.io/cilium/charts/cilium` (`helm template --include-crds --no-hooks`, sans `ServiceMonitor` ni Hubble) avec les mêmes paramètres dataplane que `kubernetes/apps/kube-system/cilium/app/helm-values.yaml`, applique via `kubectl apply --server-side --force-conflicts`, puis supprime son `ClusterRoleBinding`.
3. Les nœuds passent `Ready`, CoreDNS démarre, puis **Flux** (`kubernetes/apps/kube-system/cilium/app/helmrelease.yaml`, `install.disableTakeOwnership: false`) adopte automatiquement les ressources Cilium et applique la configuration complète (Hubble + métriques) sans recréer le réseau ni rencontrer de conflit `cannot re-use a name`.

---

## 0. Sauvegardes et contrôles préalables

```bash
# Générer un talosconfig temporaire (ignoré par Git) si nécessaire
cd talos && topf talosconfig > talosconfig && cd ..

# Snapshot etcd depuis le control-plane
talosctl --talosconfig talos/talosconfig -n 192.168.1.21 -e 192.168.1.21 etcd snapshot ./etcd-backup-$(date +%F).snapshot

# Santé du cluster et workloads
talosctl --talosconfig talos/talosconfig -n 192.168.1.21 -e 192.168.1.21 health
kubectl get nodes -o wide
kubectl get pods -A --field-selector=status.phase!=Running,status.phase!=Succeeded
kubectl -n longhorn-system get volumes.longhorn.io -o custom-columns='NAME:.metadata.name,STATE:.status.state,ROBUSTNESS:.status.robustness,REPLICAS:.spec.numberOfReplicas'
```

Déclencher un backup des volumes critiques Longhorn (`replica=1`) avant tout reboot.

---

## 1. Upgrade Talos OS (nœud par nœud)

1. Mettre à jour `talosVersion` dans `talos/topf.yaml`.
2. Vérifier les hashes schematic, rendre et valider les configurations générées :

```bash
cd talos
topf schematic-ids
topf render -o output
talosctl validate --config output/nucoumouk.yaml --mode metal
talosctl validate --config output/nucsamere.yaml --mode metal
```

3. Vérifier les dry-runs avant toute action sur le cluster :

```bash
topf apply --dry-run
topf upgrade --dry-run
```

> Note : `topf apply --dry-run` retourne le code de sortie `2` lorsqu'un diff est détecté. Inspecter attentivement le diff avant d'exécuter un `topf apply` réel.

4. Upgrader le **worker (`nucsamere`, `192.168.1.20`) en premier** (valide l'image Factory et les extensions sans exposer l'unique control-plane / `etcd`) :

```bash
topf upgrade --drain=false --nodes-filter '^nucsamere$'
```

> Note : `--drain=false` est requis sur ce cluster 2 nœuds car plusieurs PDBs (`longhorn-system/instance-manager-*`, `database/cluster-cnpg-primary`, `database/cluster-immich-primary`, `database/cluster-postgis-primary`) ont `allowedDisruptions: 0` ; un drain gracieux bloquerait l'upgrade et laisserait le nœud en `SchedulingDisabled`.

   **Gate intermédiaire** : attendre le reboot, puis vérifier `talosctl health`, la nouvelle version sur `192.168.1.20`, et que tous les volumes Longhorn sont revenus `healthy`/`attached`.

5. Upgrader le **control-plane (`nucoumouk`, `192.168.1.21`)** ensuite :

```bash
topf upgrade --drain=false --nodes-filter '^nucoumouk$'
```

6. **Gate finale Talos** :

```bash
talosctl --talosconfig ./talosconfig -n 192.168.1.21 -e 192.168.1.21 health
talosctl --talosconfig ./talosconfig -n 192.168.1.21 -e 192.168.1.21 version
talosctl --talosconfig ./talosconfig -n 192.168.1.20 -e 192.168.1.21 version
kubectl get nodes -o wide
kubectl get pods -A --field-selector=status.phase!=Running,status.phase!=Succeeded
```

7. (Optionnel, après passage des deux nœuds en >= 1.14) Vérifier le diff multi-doc avant éventuelle application :

```bash
topf apply --dry-run
```

---

## 2. Upgrade Kubernetes (`upgrade-k8s`)

1. Vérifier que la version cible est supportée par la version Talos installée et par Longhorn, sans sauter de mineure.
2. Exécuter le **dry-run obligatoire** (vérifie le pruning de manifests et les changements de composants) :

```bash
cd talos
talosctl --talosconfig ./talosconfig -n 192.168.1.21 -e 192.168.1.21 upgrade-k8s --to <VERSION_SANS_V> --dry-run
```

3. Après validation du dry-run, lancer l'upgrade réel (`talosctl upgrade-k8s` gère l'ordre control-plane puis nœuds) :

```bash
talosctl --talosconfig ./talosconfig -n 192.168.1.21 -e 192.168.1.21 upgrade-k8s --to <VERSION_SANS_V>
```

4. Mettre à jour `kubernetesVersion` dans `talos/topf.yaml` pour aligner Git sur l'état live, puis vérifier `topf apply --dry-run`.
5. **Gate finale Kubernetes** :

```bash
kubectl version
kubectl get nodes
kubectl get pods -A --field-selector=status.phase!=Running,status.phase!=Succeeded
talosctl --talosconfig ./talosconfig -n 192.168.1.21 -e 192.168.1.21 health
```
