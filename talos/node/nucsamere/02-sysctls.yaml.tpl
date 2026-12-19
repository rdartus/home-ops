{{- $talosVer := default .TalosVersion .Node.RuntimeData.TalosVersion -}}
# Thread Border Router (OTBR en hostNetwork, namespace home-automation) : le forwarding IPv6 désactive
# l'acceptation des Router Advertisements par défaut -> accept_ra=2 la rétablit sur l'interface LAN.
# Vérifier le nom d'interface : talosctl -n 192.168.1.20 get links
{{- if semverCompare ">= 1.14.0-0" $talosVer }}
apiVersion: v1alpha1
kind: SysctlConfig
params:
  net.ipv6.conf.all.forwarding: "1"
  net.ipv6.conf.enp2s0.accept_ra: "2"
  net.ipv6.conf.enp2s0.accept_ra_rt_info_max_plen: "64"
{{- else }}
machine:
  sysctls:
    net.ipv6.conf.all.forwarding: "1"
    net.ipv6.conf.enp2s0.accept_ra: "2"
    net.ipv6.conf.enp2s0.accept_ra_rt_info_max_plen: "64"
{{- end }}
