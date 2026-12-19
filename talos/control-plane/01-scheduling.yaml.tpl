{{- $talosVer := default .TalosVersion .Node.RuntimeData.TalosVersion -}}
{{- if semverCompare ">= 1.14.0-0" $talosVer }}
apiVersion: v1alpha1
kind: KubeNodeConfig
taints:
  node-role.kubernetes.io/control-plane:
    $patch: delete
{{- else }}
cluster:
  allowSchedulingOnControlPlanes: true
{{- end }}
