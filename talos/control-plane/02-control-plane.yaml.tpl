{{- $talosVer := default .TalosVersion .Node.RuntimeData.TalosVersion -}}
{{- if semverCompare ">= 1.14.0-0" $talosVer }}
apiVersion: v1alpha1
kind: KubeAPIServerConfig
certExtraSANs:
  - klusterfox.dartus.fr
  - talos.dartus.fr
  - 192.168.1.3
  - 192.168.1.21
---
apiVersion: v1alpha1
kind: KubeControllerManagerConfig
extraArgs:
  bind-address: 0.0.0.0
---
apiVersion: v1alpha1
kind: KubeSchedulerConfig
extraArgs:
  bind-address: 0.0.0.0
{{- else }}
cluster:
  apiServer:
    certSANs:
      - klusterfox.dartus.fr
      - talos.dartus.fr
      - 192.168.1.3
      - 192.168.1.21
  controllerManager:
    extraArgs:
      bind-address: 0.0.0.0
  scheduler:
    extraArgs:
      bind-address: 0.0.0.0
{{- end }}
