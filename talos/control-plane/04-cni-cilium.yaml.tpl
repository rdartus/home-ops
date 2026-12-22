{{- $talosVer := default .TalosVersion .Node.RuntimeData.TalosVersion -}}
{{- $ciliumBootstrap := `apiVersion: v1
kind: ServiceAccount
metadata:
  name: cilium-bootstrap
  namespace: kube-system
---
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRoleBinding
metadata:
  name: cilium-bootstrap
roleRef:
  apiGroup: rbac.authorization.k8s.io
  kind: ClusterRole
  name: cluster-admin
subjects:
  - kind: ServiceAccount
    name: cilium-bootstrap
    namespace: kube-system
---
apiVersion: batch/v1
kind: Job
metadata:
  name: cilium-bootstrap
  namespace: kube-system
spec:
  backoffLimit: 10
  ttlSecondsAfterFinished: 300
  template:
    metadata:
      labels:
        app.kubernetes.io/name: cilium-bootstrap
    spec:
      restartPolicy: OnFailure
      hostNetwork: true
      dnsPolicy: Default
      serviceAccountName: cilium-bootstrap
      nodeSelector:
        node-role.kubernetes.io/control-plane: ""
      tolerations:
        - operator: Exists
      containers:
        - name: cilium-bootstrap
          # renovate: datasource=docker depName=alpine/k8s
          image: alpine/k8s:1.38.0
          env:
            - name: KUBERNETES_SERVICE_HOST
              value: "127.0.0.1"
            - name: KUBERNETES_SERVICE_PORT
              value: "7445"
            - name: HELM_CACHE_HOME
              value: /tmp/.cache/helm
            - name: HELM_CONFIG_HOME
              value: /tmp/.config/helm
            - name: HELM_DATA_HOME
              value: /tmp/.local/share/helm
            - name: CILIUM_VERSION
              # renovate: datasource=docker depName=quay.io/cilium/charts/cilium
              value: "1.20.6"
          command:
            - /bin/sh
            - -c
          args:
            - |
              set -eu

              until kubectl get --raw=/readyz >/dev/null 2>&1; do
                echo "Waiting for Kubernetes API via KubePrism (127.0.0.1:7445)..."
                sleep 3
              done

              if kubectl -n kube-system get daemonset cilium >/dev/null 2>&1; then
                echo "Cilium DaemonSet already present; skipping bootstrap."
                kubectl delete clusterrolebinding cilium-bootstrap --ignore-not-found
                exit 0
              fi

              cat <<'VALUES' > /tmp/cilium-bootstrap-values.yaml
              ipam:
                mode: kubernetes
              kubeProxyReplacement: true
              k8sServiceHost: localhost
              k8sServicePort: 7445
              rollOutCiliumPods: true
              cgroup:
                autoMount:
                  enabled: false
                hostRoot: /sys/fs/cgroup
              bpf:
                hostLegacyRouting: true
              securityContext:
                capabilities:
                  ciliumAgent:
                    - CHOWN
                    - KILL
                    - NET_ADMIN
                    - NET_RAW
                    - IPC_LOCK
                    - SYS_ADMIN
                    - SYS_RESOURCE
                    - DAC_OVERRIDE
                    - FOWNER
                    - SETGID
                    - SETUID
                  cleanCiliumState:
                    - NET_ADMIN
                    - SYS_ADMIN
                    - SYS_RESOURCE
              operator:
                replicas: 1
                rollOutPods: true
                prometheus:
                  enabled: false
              envoy:
                enabled: false
              prometheus:
                enabled: false
              hubble:
                enabled: false
              l2announcements:
                enabled: true
              k8sClientRateLimit:
                qps: 20
                burst: 40
              VALUES

              helm template cilium oci://quay.io/cilium/charts/cilium \
                --version "${CILIUM_VERSION}" \
                --namespace kube-system \
                --include-crds \
                --no-hooks \
                -f /tmp/cilium-bootstrap-values.yaml \
                > /tmp/cilium-bootstrap.yaml

              kubectl apply --server-side --force-conflicts -f /tmp/cilium-bootstrap.yaml
              kubectl delete clusterrolebinding cilium-bootstrap --ignore-not-found` -}}
{{- if semverCompare ">= 1.14.0-0" $talosVer }}
apiVersion: v1alpha1
kind: KubeFlannelCNIConfig
$patch: delete
---
apiVersion: v1alpha1
kind: KubeProxyConfig
enabled: false
---
apiVersion: v1alpha1
kind: KubeInlineManifestConfig
name: cilium-bootstrap
manifest: |
{{ $ciliumBootstrap | indent 2 }}
{{- else }}
cluster:
  network:
    cni:
      name: none
  proxy:
    disabled: true
  inlineManifests:
    - name: cilium-bootstrap
      contents: |
{{ $ciliumBootstrap | indent 8 }}
{{- end }}
