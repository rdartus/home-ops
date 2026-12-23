{{- $talosVer := default .TalosVersion .Node.RuntimeData.TalosVersion -}}
{{- if semverCompare ">= 1.15.0-0" $talosVer }}
apiVersion: v1alpha1
kind: EtcdMemberConfig
extraArgs:
  listen-metrics-urls: http://0.0.0.0:2381
advertisedSubnets:
  - 192.168.1.0/24
{{- else }}
cluster:
  etcd:
    extraArgs:
      listen-metrics-urls: http://0.0.0.0:2381
    advertisedSubnets:
      - 192.168.1.0/24
{{- end }}
