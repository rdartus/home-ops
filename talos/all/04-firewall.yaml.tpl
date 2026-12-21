{{- $talosVer := default .TalosVersion .Node.RuntimeData.TalosVersion -}}
{{- if semverCompare ">= 1.14.0-0" $talosVer }}
apiVersion: v1alpha1
kind: NetworkDefaultActionConfig
ingress: block
---
apiVersion: v1alpha1
kind: NetworkRuleConfig
name: talos-apid
portSelector:
  ports:
    - 50000
  protocol: tcp
ingress:
  - subnet: 192.168.1.0/24
  - subnet: 100.64.0.0/10
---
apiVersion: v1alpha1
kind: NetworkRuleConfig
name: kubelet-api
portSelector:
  ports:
    - 10250
  protocol: tcp
ingress:
  - subnet: 192.168.1.20/32
  - subnet: 192.168.1.21/32
  - subnet: 10.244.0.0/16
---
apiVersion: v1alpha1
kind: NetworkRuleConfig
name: cilium-vxlan
portSelector:
  ports:
    - 8472
  protocol: udp
ingress:
  - subnet: 192.168.1.20/32
  - subnet: 192.168.1.21/32
---
apiVersion: v1alpha1
kind: NetworkRuleConfig
name: cilium-health-hubble
portSelector:
  ports:
    - 4240
    - 4244
  protocol: tcp
ingress:
  - subnet: 192.168.1.20/32
  - subnet: 192.168.1.21/32
  - subnet: 10.244.0.0/16
---
apiVersion: v1alpha1
kind: NetworkRuleConfig
name: cilium-metrics
portSelector:
  ports:
    - 9234
    - 9879
    - 9962
    - 9963
    - 9964
    - 9965
  protocol: tcp
ingress:
  - subnet: 192.168.1.20/32
  - subnet: 192.168.1.21/32
  - subnet: 10.244.0.0/16
---
apiVersion: v1alpha1
kind: NetworkRuleConfig
name: node-exporter
portSelector:
  ports:
    - 9100
  protocol: tcp
ingress:
  - subnet: 192.168.1.20/32
  - subnet: 192.168.1.21/32
  - subnet: 10.244.0.0/16
---
apiVersion: v1alpha1
kind: NetworkRuleConfig
name: csi-smb-health
portSelector:
  ports:
    - 29644
  protocol: tcp
ingress:
  - subnet: 192.168.1.20/32
  - subnet: 192.168.1.21/32
  - subnet: 10.244.0.0/16
---
apiVersion: v1alpha1
kind: NetworkRuleConfig
name: upsnap-hostnet
portSelector:
  ports:
    - 8095
  protocol: tcp
ingress:
  - subnet: 10.244.0.0/16
  - subnet: 192.168.1.0/24
---
# CoreDNS (10.244.0.0/16) forwards upstream DNS queries to Talos hostDNS (169.254.116.108:53).
apiVersion: v1alpha1
kind: NetworkRuleConfig
name: talos-host-dns-udp
portSelector:
  ports:
    - 53
  protocol: udp
ingress:
  - subnet: 10.244.0.0/16
  - subnet: 192.168.1.20/32
  - subnet: 192.168.1.21/32
---
apiVersion: v1alpha1
kind: NetworkRuleConfig
name: talos-host-dns-tcp
portSelector:
  ports:
    - 53
  protocol: tcp
ingress:
  - subnet: 10.244.0.0/16
  - subnet: 192.168.1.20/32
  - subnet: 192.168.1.21/32
{{- end }}
