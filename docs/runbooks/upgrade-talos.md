# Runbook — Upgrade Talos OS & Kubernetes (`klusterfox`)

Procédure de référence pour mettre à jour Talos Linux et Kubernetes sur le cluster `klusterfox`.

## Contexte du cluster

- **Source unique de vérité** : [`talos/talconfig.yaml`](../../talos/talconfig.yaml) (versions `talosVersion`, `kubernetesVersion` et blocs `schematic` par nœud) et `talos/patches/`.
- **Control-plane** : `nucoumouk` (`192.168.1.21`) — VIP endpoint API : `192.168.1.3:6443`
- **Worker** : `nucsamere` (`192.168.1.20`)
- **Stockage** : Longhorn avec `default-replica-count = 1` (`/var/mnt/extra`) — volumes sensibles aux reboots.

## Règles impératives

- **Ne jamais** lancer `talhelper gencommand upgrade | bash` d'un seul coup : procéder **nœud par nœud**.
- **Ne jamais** sauter une version mineure Kubernetes (`1.36 → 1.37 → 1.38`).
- **Ne pas** passer `--preserve` sur `talosctl upgrade` (supprimé en Talos 1.14 ; la préservation d'`EPHEMERAL`/`/var` est le comportement par défaut depuis Talos 1.8).
- Vérifier systématiquement la matrice de compatibilité **Talos ↔ Kubernetes ↔ Longhorn** avant de monter de mineure.

---

## 0. Sauvegardes et contrôles préalables

```bash
# Snapshot etcd depuis le control-plane
talosctl --talosconfig talos/clusterconfig/talosconfig -n 192.168.1.21 -e 192.168.1.21 etcd snapshot ./etcd-backup-$(date +%F).snapshot

# Santé du cluster et workloads
talosctl --talosconfig talos/clusterconfig/talosconfig -n 192.168.1.21 -e 192.168.1.21 health
kubectl get nodes -o wide
kubectl get pods -A --field-selector=status.phase!=Running,status.phase!=Succeeded
kubectl -n longhorn-system get volumes.longhorn.io -o custom-columns='NAME:.metadata.name,STATE:.status.state,ROBUSTNESS:.status.robustness,REPLICAS:.spec.numberOfReplicas'
```

Déclencher un backup des volumes critiques Longhorn (`replica=1`) avant tout reboot.

---

## 1. Upgrade Talos OS (nœud par nœud)

1. Mettre à jour `talosVersion` dans `talos/talconfig.yaml`.
2. Régénérer et valider les configurations :

```bash
cd talos
talhelper genconfig
talosctl validate --config clusterconfig/klusterfox-nucoumouk.yaml --mode metal
talosctl validate --config clusterconfig/klusterfox-nucsamere.yaml --mode metal
```

3. Relever les images Factory générées (avec leurs hashes `schematic`) :

```bash
grep "image: factory.talos.dev" clusterconfig/klusterfox-nucoumouk.yaml clusterconfig/klusterfox-nucsamere.yaml
```

4. Comparer la configuration générée avec la config live avant tout `apply-config` :

```bash
talhelper gencommand apply-config --extra-flags="--dry-run"
```

5. Upgrader le **worker (`nucsamere`, `192.168.1.20`) en premier** (valide l'image Factory et les extensions sans exposer l'unique control-plane / `etcd`) :

```bash
talosctl --talosconfig ./clusterconfig/talosconfig -n 192.168.1.20 -e 192.168.1.21 upgrade \
  --image <IMAGE_FACTORY_NUCSAMERE>
```

   **Gate intermédiaire** : attendre le reboot, puis vérifier `talosctl health`, la nouvelle version sur `192.168.1.20`, et que tous les volumes Longhorn sont revenus `healthy`/`attached`.

6. Upgrader le **control-plane (`nucoumouk`, `192.168.1.21`)** ensuite :

```bash
talosctl --talosconfig ./clusterconfig/talosconfig -n 192.168.1.21 -e 192.168.1.21 upgrade \
  --image <IMAGE_FACTORY_NUCOUMOUK>
```

7. **Gate finale Talos** :

```bash
talosctl --talosconfig ./clusterconfig/talosconfig -n 192.168.1.21 -e 192.168.1.21 health
talosctl --talosconfig ./clusterconfig/talosconfig -n 192.168.1.21 -e 192.168.1.21 version
talosctl --talosconfig ./clusterconfig/talosconfig -n 192.168.1.20 -e 192.168.1.21 version
kubectl get nodes -o wide
kubectl get pods -A --field-selector=status.phase!=Running,status.phase!=Succeeded
```

---

## 2. Upgrade Kubernetes (`upgrade-k8s`)

1. Vérifier que la version cible est supportée par la version Talos installée et par Longhorn, sans sauter de mineure.
2. Mettre à jour `kubernetesVersion` dans `talos/talconfig.yaml` puis lancer `cd talos && talhelper genconfig`.
3. Exécuter le **dry-run obligatoire** (vérifie le pruning de manifests et les changements de composants) :

```bash
talosctl --talosconfig ./clusterconfig/talosconfig -n 192.168.1.21 -e 192.168.1.21 upgrade-k8s --to <VERSION_SANS_V> --dry-run
```

4. Après validation du dry-run, lancer l'upgrade réel (`talosctl upgrade-k8s` gère l'ordre control-plane puis nœuds) :

```bash
talosctl --talosconfig ./clusterconfig/talosconfig -n 192.168.1.21 -e 192.168.1.21 upgrade-k8s --to <VERSION_SANS_V>
```

5. **Gate finale Kubernetes** :

```bash
kubectl version
kubectl get nodes
kubectl get pods -A --field-selector=status.phase!=Running,status.phase!=Succeeded
talosctl --talosconfig ./clusterconfig/talosconfig -n 192.168.1.21 -e 192.168.1.21 health
```
