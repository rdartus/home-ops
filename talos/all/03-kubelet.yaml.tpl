{{- $talosVer := default .TalosVersion .Node.RuntimeData.TalosVersion -}}
{{- if semverCompare ">= 1.14.0-0" $talosVer }}
apiVersion: v1alpha1
kind: KubeletConfig
defaultRuntimeSeccompProfileEnabled: true
config:
  imageGCHighThresholdPercent: 50
  imageGCLowThresholdPercent: 40
extraArgs:
  allowed-unsafe-sysctls: net.ipv4.ip_forward,net.ipv6.conf.all.forwarding
---
# Expose /var/mnt/extra (local-path-provisioner : CNPG, Vault, Redis) dans kubelet en Talos >= 1.14
# sans toucher aux données existantes sur EPHEMERAL.
apiVersion: v1alpha1
kind: UserVolumeConfig
name: extra
volumeType: directory
{{- else }}
machine:
  kubelet:
    defaultRuntimeSeccompProfileEnabled: true
    disableManifestsDirectory: true
    extraConfig:
      imageGCHighThresholdPercent: 50
      imageGCLowThresholdPercent: 40
    extraArgs:
      allowed-unsafe-sysctls: net.ipv4.ip_forward,net.ipv6.conf.all.forwarding
    extraMounts:
      - destination: /var/mnt/extra
        type: bind
        source: /var/mnt/extra
        options:
          - bind
          - rshared
          - rw
{{- end }}
