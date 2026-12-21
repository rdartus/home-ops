{{- $talosVer := default .TalosVersion .Node.RuntimeData.TalosVersion -}}
{{- if semverCompare ">= 1.14.0-0" $talosVer }}
apiVersion: v1alpha1
kind: NetworkRuleConfig
name: kube-apiserver
portSelector:
  ports:
    - 6443
  protocol: tcp
ingress:
  - subnet: 192.168.1.0/24
  - subnet: 100.64.0.0/10
  - subnet: 10.244.0.0/16
---
apiVersion: v1alpha1
kind: NetworkRuleConfig
name: talos-trustd
portSelector:
  ports:
    - 50001
  protocol: tcp
ingress:
  - subnet: 192.168.1.20/32
  - subnet: 192.168.1.21/32
---
apiVersion: v1alpha1
kind: NetworkRuleConfig
name: etcd
portSelector:
  ports:
    - 2379-2380
  protocol: tcp
ingress:
  - subnet: 192.168.1.21/32
---
# Les métriques control-plane (etcd 2381, controller-manager 10257, scheduler 10259)
# restent écoutées sur 0.0.0.0 pour le scraping Prometheus (pod non-hostNetwork),
# mais le pare-feu hôte bloque tout accès LAN/externe.
apiVersion: v1alpha1
kind: NetworkRuleConfig
name: control-plane-metrics
portSelector:
  ports:
    - 2381
    - 10257
    - 10259
  protocol: tcp
ingress:
  - subnet: 10.244.0.0/16
  - subnet: 192.168.1.20/32
  - subnet: 192.168.1.21/32
{{- end }}
