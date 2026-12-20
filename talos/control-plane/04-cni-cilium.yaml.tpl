{{- $talosVer := default .TalosVersion .Node.RuntimeData.TalosVersion -}}
{{- if semverCompare ">= 1.14.0-0" $talosVer }}
apiVersion: v1alpha1
kind: KubeFlannelCNIConfig
$patch: delete
---
apiVersion: v1alpha1
kind: KubeProxyConfig
enabled: false
{{- else }}
cluster:
  network:
    cni:
      name: none
  proxy:
    disabled: true
{{- end }}
