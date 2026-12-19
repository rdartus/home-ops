{{- $talosVer := default .TalosVersion .Node.RuntimeData.TalosVersion -}}
{{- if semverCompare ">= 1.14.0-0" $talosVer }}
apiVersion: v1alpha1
kind: UnattendedInstallConfig
provisioning:
  diskSelector:
    match: disk.model == "RS256GSSD310"
  wipe: false
{{- else }}
machine:
  install:
    disk: /dev/sda
    diskSelector:
      model: RS256GSSD310
{{- end }}
