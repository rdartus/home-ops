{{- $talosVer := default .TalosVersion .Node.RuntimeData.TalosVersion -}}
# User namespaces requis pour Docker rootless dans les workspaces Coder.
{{- if semverCompare ">= 1.14.0-0" $talosVer }}
apiVersion: v1alpha1
kind: SysctlConfig
params:
  user.max_user_namespaces: "11255"
{{- else }}
machine:
  sysctls:
    user.max_user_namespaces: "11255"
{{- end }}
