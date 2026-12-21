{{- $talosVer := default .TalosVersion .Node.RuntimeData.TalosVersion -}}
{{- if semverCompare ">= 1.14.0-0" $talosVer }}
apiVersion: v1alpha1
kind: NetworkRuleConfig
name: home-automation-tcp
portSelector:
  ports:
    - 5580
    - 8081
    - 8123
  protocol: tcp
ingress:
  - subnet: 10.244.0.0/16
  - subnet: 192.168.1.0/24
---
apiVersion: v1alpha1
kind: NetworkRuleConfig
name: home-automation-udp
portSelector:
  ports:
    - 5353
    - 5540
  protocol: udp
ingress:
  - subnet: 192.168.1.0/24
  - subnet: fe80::/10
  - subnet: fd00::/8
{{- end }}
