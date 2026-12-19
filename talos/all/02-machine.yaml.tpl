{{- $talosVer := default .TalosVersion .Node.RuntimeData.TalosVersion -}}
machine:
  certSANs:
    - klusterfox.dartus.fr
    - talos.dartus.fr
    - 192.168.1.3
    - 192.168.1.21
{{- if semverCompare "< 1.14.0-0" $talosVer }}
  features:
    rbac: true
    apidCheckExtKeyUsage: true
    diskQuotaSupport: true
  nodeLabels:
    node.kubernetes.io/exclude-from-external-load-balancers: ""
{{- end }}
{{- if semverCompare ">= 1.14.0-0" $talosVer }}
---
apiVersion: v1alpha1
kind: KubeNodeConfig
labels:
  node.kubernetes.io/exclude-from-external-load-balancers: ""
---
# Longhorn/iSCSI requiert l'accès au namespace PID/mount hôte (iscsid) :
# désactiver explicitement workloadIsolation (activé par défaut sur un gen config Talos 1.14 neuf).
apiVersion: v1alpha1
kind: SecurityProfileConfig
workloadIsolation: false
{{- end }}
