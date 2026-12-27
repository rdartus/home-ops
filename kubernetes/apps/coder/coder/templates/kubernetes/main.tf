terraform {
  required_providers {
    coder = {
      source = "coder/coder"
    }
    kubernetes = {
      source = "hashicorp/kubernetes"
    }
  }
}

provider "coder" {
}

variable "use_kubeconfig" {
  type        = bool
  description = <<-EOF
  Use host kubeconfig? (true/false)

  Set this to false if the Coder host is itself running as a Pod on the same
  Kubernetes cluster as you are deploying workspaces to.

  Set this to true if the Coder host is running outside the Kubernetes cluster
  for workspaces.  A valid "~/.kube/config" must be present on the Coder host.
  EOF
  default     = false
}

variable "namespace" {
  type        = string
  description = "The Kubernetes namespace to create workspaces in (must exist prior to creating workspaces). If the Coder host is itself running as a Pod on the same Kubernetes cluster as you are deploying workspaces to, set this to the same namespace."
}

variable "vscode_extensions" {
  type        = list(string)
  description = "VS Code extensions to preinstall in code-server."
  default = [
    "golang.go",
    "Vue.volar",
    "antfu.vite",
    "Google.google-antigravity",
    "sst-dev.opencode",
    "ms-python.python",       # Support de Python
    "charliermarsh.ruff",     # Recommandé avec uv (Linter/Formatter)
    "geoffreyrv.bmad-agents", # Agents IA du framework BMAD
  ]
}

data "coder_external_auth" "github" {
  id = "github"
}

data "coder_parameter" "cpu" {
  name         = "cpu"
  display_name = "CPU"
  description  = "The number of CPU cores"
  default      = "2"
  icon         = "/icon/memory.svg"
  mutable      = true
  option {
    name  = "2 Cores"
    value = "2"
  }
  option {
    name  = "4 Cores"
    value = "4"
  }
  option {
    name  = "6 Cores"
    value = "6"
  }
  option {
    name  = "8 Cores"
    value = "8"
  }
}

data "coder_parameter" "memory" {
  name         = "memory"
  display_name = "Memory"
  description  = "The amount of memory in GB"
  default      = "2"
  icon         = "/icon/memory.svg"
  mutable      = true
  option {
    name  = "2 GB"
    value = "2"
  }
  option {
    name  = "4 GB"
    value = "4"
  }
  option {
    name  = "6 GB"
    value = "6"
  }
  option {
    name  = "8 GB"
    value = "8"
  }
}

data "coder_parameter" "home_disk_size" {
  name         = "home_disk_size"
  display_name = "Home disk size"
  description  = "The size of the home disk in GB"
  default      = "10"
  type         = "number"
  icon         = "/emojis/1f4be.png"
  mutable      = false
  validation {
    min = 1
    max = 99999
  }
}

provider "kubernetes" {
  # Authenticate via ~/.kube/config or a Coder-specific ServiceAccount, depending on admin preferences
  config_path = var.use_kubeconfig == true ? "~/.kube/config" : null
}

data "coder_workspace" "me" {}
data "coder_workspace_owner" "me" {}

resource "coder_agent" "main" {
  os             = "linux"
  arch           = "amd64"
  startup_script = <<-EOT
    set -euo pipefail

    # Environment partagé pour les shells du workspace
    mkdir -p "$HOME/.config/opencode" "$HOME/.config/containers" "/tmp/run-1000/podman"
    chmod 700 "/tmp/run-1000"

    cat > "$HOME/.workspace-env" <<'EOF'
export BUN_INSTALL="$HOME/.bun"
export PATH="$HOME/.local/bin:$HOME/.bun/bin:$HOME/.cargo/bin:$PATH"
export OPENCODE_CONFIG_DIR="$HOME/.config/opencode"
export OPENCODE_DISABLE_AUTOUPDATE=true
export XDG_RUNTIME_DIR="/tmp/run-1000"
export BUILDAH_ISOLATION="chroot"
export DOCKER_HOST="unix:///tmp/run-1000/podman/podman.sock"
EOF

    # Source ce fichier dans les shells interactifs
    for rc in "$HOME/.profile" "$HOME/.bashrc" "$HOME/.zshrc"; do
      touch "$rc"
      grep -q 'source "$HOME/.workspace-env"' "$rc" 2>/dev/null || \
        echo 'source "$HOME/.workspace-env"' >> "$rc"
    done

    # Charge l’environnement dans ce script
    . "$HOME/.workspace-env"

    # PostgreSQL
    if ! command -v psql >/dev/null 2>&1; then
      sudo apt-get update -y
      sudo apt-get install -y postgresql postgresql-contrib kubectl
    fi

    # Start PostgreSQL and ensure DB/user password
    if command -v pg_ctlcluster >/dev/null 2>&1; then
      sudo pg_ctlcluster 16 main start || true
    fi

    if pg_isready -h 127.0.0.1 -p 5432 >/dev/null 2>&1; then
      sudo -u postgres psql -c "ALTER USER postgres WITH PASSWORD 'postgres';" || true
      sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='testchristmas'" | grep -q 1 \
        || sudo -u postgres createdb testchristmas
    fi

    # --- Installation de Python ---
    if ! command -v python3 >/dev/null 2>&1; then
      sudo apt-get update -y
      sudo apt-get install -y python3 python3-pip python3-venv python3-dev
    fi
    if ! command -v python >/dev/null 2>&1; then
      sudo ln -s "$(which python3)" /usr/local/bin/python || true
    fi

    # --- Installation de uv ---
    if ! command -v uv >/dev/null 2>&1; then
      curl -LsSf https://astral.sh/uv/install.sh | sh
    fi

    # Antigravity
    if ! command -v agy >/dev/null 2>&1; then
      curl -fsSL https://antigravity.google/cli/install.sh | bash
    fi

    # Bun
    if ! command -v bun >/dev/null 2>&1; then
      curl -fsSL https://bun.sh/install | bash
    fi

    export PATH="$BUN_INSTALL/bin:$PATH"

    # OpenCode
    if ! command -v opencode >/dev/null 2>&1; then
      bun install -g --trust @opencode/cli
    fi

    # Fluxcd
    if ! command -v flux >/dev/null 2>&1; then
      curl -s https://fluxcd.io/install.sh | sudo bash
    fi

    # Rust
    if ! command -v rustup >/dev/null 2>&1; then
      curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs \
        | sh -s -- -y --profile minimal --default-toolchain stable \
          --component rustfmt,clippy,rust-analyzer
    fi

    # --- Podman rootless (remplace Docker) ---
    if ! command -v podman >/dev/null 2>&1; then
      sudo apt-get update -y
      sudo apt-get install -y podman uidmap slirp4netns crun libcap2-bin
      sudo apt-get install -y passt podman-compose || true
    fi
    if ! command -v setcap >/dev/null 2>&1 && [ ! -x /usr/sbin/setcap ]; then
      sudo apt-get update -y
      sudo apt-get install -y libcap2-bin
    fi

    # Remplace le bit SUID root par des file capabilities afin que newuidmap/newgidmap
    # conservent euid=1000 (== propriétaire du userns) et fonctionnent sans CAP_SYS_ADMIN.
    sudo chmod 0755 /usr/bin/newuidmap /usr/bin/newgidmap
    sudo setcap cap_setuid+ep /usr/bin/newuidmap
    sudo setcap cap_setgid+ep /usr/bin/newgidmap

    # S'assurer que l'utilisateur coder dispose d'une plage subuid/subgid dédiée
    # (évite le chevauchement avec codespace:100000:65536).
    if grep -q "^$(whoami):" /etc/subuid 2>/dev/null; then
      sudo sed -i "s/^$(whoami):.*/$(whoami):200000:65536/" /etc/subuid
    else
      echo "$(whoami):200000:65536" | sudo tee -a /etc/subuid >/dev/null
    fi
    if grep -q "^$(whoami):" /etc/subgid 2>/dev/null; then
      sudo sed -i "s/^$(whoami):.*/$(whoami):200000:65536/" /etc/subgid
    else
      echo "$(whoami):200000:65536" | sudo tee -a /etc/subgid >/dev/null
    fi

    # Stockage overlay natif sur empty_dir (hors PVC Longhorn)
    cat > "$HOME/.config/containers/storage.conf" <<'EOF'
[storage]
driver = "overlay"
runroot = "/tmp/podman-run"
graphroot = "/home/coder/.local/share/containers/storage"
EOF

    # Config adaptée à l'exécution rootless dans un Pod Kubernetes (procMount: Unmasked, sans systemd)
    cat > "$HOME/.config/containers/containers.conf" <<'EOF'
[containers]
cgroups = "disabled"
default_sysctls = []

[engine]
cgroup_manager = "cgroupfs"
events_logger = "file"
runtime = "crun"

[network]
default_rootless_network_cmd = "slirp4netns"
EOF

    # Permet d'utiliser des noms courts (ex: "alpine", "postgres:16") comme avec Docker
    cat > "$HOME/.config/containers/registries.conf" <<'EOF'
unqualified-search-registries = ["docker.io"]
EOF

    # Compatibilité CLI "docker" -> "podman"
    if [ ! -e /usr/local/bin/docker ]; then
      sudo ln -s "$(command -v podman)" /usr/local/bin/docker || true
    fi

    # Démarre l'API socket compatible Docker en arrière-plan (pour Compose, Testcontainers, etc.)
    PODMAN_DIR="$${XDG_RUNTIME_DIR:-/tmp/run-1000}/podman"
    PODMAN_SOCK="$${PODMAN_DIR}/podman.sock"
    PODMAN_LOG="$${XDG_RUNTIME_DIR:-/tmp/run-1000}/podman-service.log"
    mkdir -p "$${PODMAN_DIR}"

    if ! curl -fsS --unix-socket "$${PODMAN_SOCK}" http://d/_ping >/dev/null 2>&1; then
      pkill -u "$(id -u)" -f "^/usr/bin/podman system service" 2>/dev/null || true
      rm -f "$${PODMAN_SOCK}"
      setsid /usr/bin/podman system service --time=0 "unix://$${PODMAN_SOCK}" \
        >"$${PODMAN_LOG}" 2>&1 </dev/null &
      PODMAN_PID=$!

      for _ in $(seq 1 30); do
        if curl -fsS --unix-socket "$${PODMAN_SOCK}" http://d/_ping >/dev/null 2>&1; then
          break
        fi
        if ! kill -0 "$${PODMAN_PID}" 2>/dev/null; then
          echo "podman system service exited prematurely; log:" >&2
          cat "$${PODMAN_LOG}" >&2 || true
          exit 1
        fi
        sleep 0.5
      done

      if ! curl -fsS --unix-socket "$${PODMAN_SOCK}" http://d/_ping >/dev/null 2>&1; then
        echo "podman socket $${PODMAN_SOCK} not ready; log:" >&2
        cat "$${PODMAN_LOG}" >&2 || true
        exit 1
      fi
    fi

    # --- Installation de bmad-method via bun ---
    if ! command -v bmad-method >/dev/null 2>&1; then
      bun add -g bmad-method
    fi

    # Optionnel : config minimale OpenCode
    cat > "$OPENCODE_CONFIG_DIR/opencode.jsonc" <<'EOF'
{
  "$schema": "https://opencode.ai/config.json",
  "autoupdate": false
}
EOF

    # Vérifications
    bun --version
    uv --version >/dev/null 2>&1 || true
    python3 --version >/dev/null 2>&1 || true
    podman --version >/dev/null 2>&1 || true
    opencode --help >/dev/null 2>&1 || true
    bmad-method --help >/dev/null 2>&1 || true

    # --- Tailscale SSH (userspace, non-root UID 1000) ---
    TS_DIR="$${XDG_RUNTIME_DIR:-/tmp/run-1000}"
    TS_STATE_DIR="$${TS_DIR}/tailscale-state"
    TS_SOCK="$${TS_DIR}/tailscaled.sock"
    TS_LOG="$${TS_DIR}/tailscaled.log"
    mkdir -p "$HOME/.local/bin" "$${TS_STATE_DIR}"
    export PATH="$HOME/.local/bin:$PATH"

    touch "$HOME/.bashrc"
    grep -Fq "alias ts='tailscale --socket=/tmp/run-1000/tailscaled.sock'" "$HOME/.bashrc" 2>/dev/null || \
      echo "alias ts='tailscale --socket=/tmp/run-1000/tailscaled.sock'" >> "$HOME/.bashrc"

    if [ ! -x "$HOME/.local/bin/tailscale" ] || [ ! -x "$HOME/.local/bin/tailscaled" ]; then
      if ! command -v tailscale >/dev/null 2>&1 || ! command -v tailscaled >/dev/null 2>&1; then
        TS_TARBALL="$(curl -fsSL https://pkgs.tailscale.com/stable/ | grep -oE 'tailscale_[0-9]+\.[0-9]+\.[0-9]+_amd64\.tgz' | head -n1)"
        TS_TMP="$(mktemp -d)"
        curl -fsSL "https://pkgs.tailscale.com/stable/$${TS_TARBALL}" -o "$${TS_TMP}/tailscale.tgz"
        tar -xzf "$${TS_TMP}/tailscale.tgz" -C "$${TS_TMP}" --strip-components=1
        install -m 0755 "$${TS_TMP}/tailscale" "$${TS_TMP}/tailscaled" "$HOME/.local/bin/"
        rm -rf "$${TS_TMP}"
      fi
    fi

    if [ -x "$HOME/.local/bin/tailscaled" ]; then
      TSD_BIN="$HOME/.local/bin/tailscaled"
    else
      TSD_BIN="$(command -v tailscaled)"
    fi
    if [ -x "$HOME/.local/bin/tailscale" ]; then
      TS_BIN="$HOME/.local/bin/tailscale"
    else
      TS_BIN="$(command -v tailscale)"
    fi

    if [ -n "$${HEADSCALE_PREAUTH_KEY:-}" ]; then
      TS_KEY="$(printf '%s' "$${HEADSCALE_PREAUTH_KEY}" | tr -d '\r\n')"
      TS_PID=""
      if ! pgrep -x tailscaled >/dev/null 2>&1; then
        rm -f "$${TS_SOCK}"
        setsid "$${TSD_BIN}" \
          --tun=userspace-networking \
          --state=mem: \
          --statedir="$${TS_STATE_DIR}" \
          --socket="$${TS_SOCK}" \
          >"$${TS_LOG}" 2>&1 </dev/null &
        TS_PID=$!
      fi

      for _ in $(seq 1 30); do
        if [ -S "$${TS_SOCK}" ]; then
          break
        fi
        if [ -n "$${TS_PID}" ] && ! kill -0 "$${TS_PID}" 2>/dev/null; then
          echo "tailscaled exited prematurely; log:" >&2
          cat "$${TS_LOG}" >&2 || true
          exit 1
        fi
        sleep 0.5
      done

      if [ ! -S "$${TS_SOCK}" ]; then
        echo "tailscaled socket $${TS_SOCK} not ready; log:" >&2
        cat "$${TS_LOG}" >&2 || true
        exit 1
      fi

      "$${TS_BIN}" --socket="$${TS_SOCK}" up \
        --login-server=https://tailscale.dartus.fr \
        --auth-key="$${TS_KEY}" \
        --hostname="coder-${data.coder_workspace.me.name}" \
        --ssh \
        --accept-dns=false
    fi

    # code-server
    curl -fsSL https://code-server.dev/install.sh | sh -s -- --method=standalone --prefix=/tmp/code-server
    export SERVICE_URL="https://open-vsx.org/vscode/gallery"
    export ITEM_URL="https://open-vsx.org/vscode/item"
    extensions=(
%{for ext in var.vscode_extensions~}
      "${ext}"
%{endfor~}
    )

    for ext in "$${extensions[@]}"; do
      /tmp/code-server/bin/code-server --install-extension "$ext"
    done
    /tmp/code-server/bin/code-server --auth none --port 13337 >/tmp/code-server.log 2>&1 &
  EOT

  metadata {
    display_name = "CPU Usage"
    key          = "0_cpu_usage"
    script       = "coder stat cpu"
    interval     = 10
    timeout      = 1
  }

  metadata {
    display_name = "RAM Usage"
    key          = "1_ram_usage"
    script       = "coder stat mem"
    interval     = 10
    timeout      = 1
  }

  metadata {
    display_name = "Home Disk"
    key          = "3_home_disk"
    script       = "coder stat disk --path $${HOME}"
    interval     = 60
    timeout      = 1
  }

  metadata {
    display_name = "CPU Usage (Host)"
    key          = "4_cpu_usage_host"
    script       = "coder stat cpu --host"
    interval     = 10
    timeout      = 1
  }

  metadata {
    display_name = "Memory Usage (Host)"
    key          = "5_mem_usage_host"
    script       = "coder stat mem --host"
    interval     = 10
    timeout      = 1
  }

  metadata {
    display_name = "Load Average (Host)"
    key          = "6_load_host"
    script   = <<EOT
      echo "`cat /proc/loadavg | awk '{ print $1 }'` `nproc`" | awk '{ printf "%0.2f", $1/$2 }'
    EOT
    interval = 60
    timeout  = 1
  }
}

# code-server
resource "coder_app" "code-server" {
  agent_id     = coder_agent.main.id
  slug         = "code-server"
  display_name = "code-server"
  icon         = "/icon/code.svg"
  url          = "http://localhost:13337?folder=/home/coder"
  subdomain    = true
  share        = "owner"

  healthcheck {
    url       = "http://localhost:13337/healthz"
    interval  = 3
    threshold = 10
  }
}

resource "kubernetes_persistent_volume_claim_v1" "home" {
  metadata {
    name      = "coder-${data.coder_workspace.me.id}-home"
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/name"     = "coder-pvc"
      "app.kubernetes.io/instance" = "coder-pvc-${data.coder_workspace.me.id}"
      "app.kubernetes.io/part-of"  = "coder"
      // Coder-specific labels.
      "com.coder.resource"       = "true"
      "com.coder.workspace.id"   = data.coder_workspace.me.id
      "com.coder.workspace.name" = data.coder_workspace.me.name
      "com.coder.user.id"        = data.coder_workspace_owner.me.id
      "com.coder.user.username"  = data.coder_workspace_owner.me.name
    }
    annotations = {
      "com.coder.user.email" = data.coder_workspace_owner.me.email
    }
  }
  wait_until_bound = false
  spec {
    storage_class_name = "longhorn"
    access_modes       = ["ReadWriteOnce"]
    resources {
      requests = {
        storage = "${data.coder_parameter.home_disk_size.value}Gi"
      }
    }
  }
}

locals {
  workspace_cache_paths = [
    ".cache/code-server",
    ".cache/uv",
    ".cache/pip",
    ".cache/go-build",
    ".cache/goimports",
    ".npm",
    ".bun/install/cache",
  ]

  vscode_server_roots = [
    ".vscode-server",
    ".vscode-insiders-server",
  ]

  vscode_persistent_paths = [
    ".vscode-server/data",
    ".vscode-server/extensions",
    ".vscode-insiders-server/data",
    ".vscode-insiders-server/extensions",
  ]
}

resource "kubernetes_manifest" "main" {
  count = data.coder_workspace.me.start_count
  depends_on = [
    kubernetes_persistent_volume_claim_v1.home
  ]

  field_manager {
    name            = "coder-terraform"
    force_conflicts = true
  }

  manifest = {
    apiVersion = "apps/v1"
    kind       = "Deployment"
    metadata = {
      name      = "coder-${data.coder_workspace.me.id}"
      namespace = var.namespace
      labels = {
        "app.kubernetes.io/name"     = "coder-workspace"
        "app.kubernetes.io/instance" = "coder-workspace-${data.coder_workspace.me.id}"
        "app.kubernetes.io/part-of"  = "coder"
        "com.coder.resource"         = "true"
        "com.coder.workspace.id"     = data.coder_workspace.me.id
        "com.coder.workspace.name"   = data.coder_workspace.me.name
        "com.coder.user.id"          = data.coder_workspace_owner.me.id
        "com.coder.user.username"    = data.coder_workspace_owner.me.name
      }
      annotations = {
        "com.coder.user.email" = data.coder_workspace_owner.me.email
      }
    }

    spec = {
      replicas = 1
      selector = {
        matchLabels = {
          "app.kubernetes.io/name"     = "coder-workspace"
          "app.kubernetes.io/instance" = "coder-workspace-${data.coder_workspace.me.id}"
          "app.kubernetes.io/part-of"  = "coder"
          "com.coder.resource"         = "true"
          "com.coder.workspace.id"     = data.coder_workspace.me.id
          "com.coder.workspace.name"   = data.coder_workspace.me.name
          "com.coder.user.id"          = data.coder_workspace_owner.me.id
          "com.coder.user.username"    = data.coder_workspace_owner.me.name
        }
      }
      strategy = {
        type = "Recreate"
      }

      template = {
        metadata = {
          labels = {
            "app.kubernetes.io/name"     = "coder-workspace"
            "app.kubernetes.io/instance" = "coder-workspace-${data.coder_workspace.me.id}"
            "app.kubernetes.io/part-of"  = "coder"
            "com.coder.resource"         = "true"
            "com.coder.workspace.id"     = data.coder_workspace.me.id
            "com.coder.workspace.name"   = data.coder_workspace.me.name
            "com.coder.user.id"          = data.coder_workspace_owner.me.id
            "com.coder.user.username"    = data.coder_workspace_owner.me.name
          }
        }
        spec = {
          securityContext = {
            runAsUser    = 1000
            fsGroup      = 1000
            runAsNonRoot = true
          }

          initContainers = [
            {
              name            = "init-workspace-dirs"
              image           = "codercom/enterprise-universal:ubuntu"
              imagePullPolicy = "IfNotPresent"
              command = [
                "sh",
                "-c",
                <<-EOT
                  set -eu

                  ensure_tree() (
                    base="$1"
                    rel="$2"
                    cur="$base"
                    chown 1000:1000 "$cur"
                    chmod u+rwx "$cur"
                    set -f
                    IFS='/'
                    for part in $rel; do
                      [ -n "$part" ] || continue
                      cur="$cur/$part"
                      [ -d "$cur" ] || mkdir "$cur"
                      chown 1000:1000 "$cur"
                      chmod u+rwx "$cur"
                    done
                  )

                  # Prepare home PVC directories and repair any root-owned mount-point parents
                  ensure_tree "/mnt/home" ".local/bin"
                  ensure_tree "/mnt/home" ".local/share/containers/storage"
                  chown 1000:1000 /mnt/podman-storage
                  chmod u+rwx /mnt/podman-storage

                  # Prepare ephemeral cache sub_path targets and their mount points on home PVC
                  %{for p in local.workspace_cache_paths~}
                  ensure_tree "/mnt/home" "${p}"
                  ensure_tree "/mnt/workspace-temporary" "caches/${p}"
                  %{endfor}

                  # Prepare VS Code server roots on workspace-temporary and mount points on home PVC
                  %{for p in local.vscode_server_roots~}
                  ensure_tree "/mnt/home" "${p}"
                  ensure_tree "/mnt/workspace-temporary" "servers/${p}"
                  %{endfor}

                  # Prepare persistent VS Code data/extensions sub_paths on home PVC and nested mount points
                  %{for p in local.vscode_persistent_paths~}
                  ensure_tree "/mnt/home" "${p}"
                  ensure_tree "/mnt/workspace-temporary" "servers/${p}"
                  %{endfor}
                EOT
              ]

              securityContext = {
                runAsUser                = 0
                runAsGroup               = 0
                runAsNonRoot             = false
                allowPrivilegeEscalation = false
                capabilities = {
                  drop = ["ALL"]
                  add  = ["CHOWN", "DAC_OVERRIDE", "FOWNER"]
                }
                seccompProfile = {
                  type = "RuntimeDefault"
                }
              }

              resources = {
                requests = {
                  cpu    = "50m"
                  memory = "32Mi"
                }
                limits = {
                  cpu    = "200m"
                  memory = "128Mi"
                }
              }

              volumeMounts = [
                {
                  mountPath = "/mnt/home"
                  name      = "home"
                  readOnly  = false
                },
                {
                  mountPath = "/mnt/workspace-temporary"
                  name      = "workspace-temporary"
                  readOnly  = false
                },
                {
                  mountPath = "/mnt/podman-storage"
                  name      = "podman-storage"
                  readOnly  = false
                },
              ]
            },
          ]

          containers = [
            {
              name            = "dev"
              image           = "codercom/enterprise-universal:ubuntu"
              imagePullPolicy = "Always"
              command         = ["sh", "-c", coder_agent.main.init_script]

              securityContext = {
                runAsUser                = 1000
                runAsNonRoot             = true
                allowPrivilegeEscalation = true
                procMount                = "Unmasked"
                capabilities = {
                  add = ["SETUID", "SETGID"]
                }
                seccompProfile = {
                  type = "Unconfined"
                }
              }

              env = [
                {
                  name  = "CODER_AGENT_TOKEN"
                  value = coder_agent.main.token
                },
                {
                  name  = "CARGO_HOME"
                  value = "/home/coder/.cargo"
                },
                {
                  name  = "RUSTUP_HOME"
                  value = "/home/coder/.rustup"
                },
                {
                  name  = "XDG_RUNTIME_DIR"
                  value = "/tmp/run-1000"
                },
                {
                  name  = "BUILDAH_ISOLATION"
                  value = "chroot"
                },
                {
                  name  = "DOCKER_HOST"
                  value = "unix:///tmp/run-1000/podman/podman.sock"
                },
                {
                  name = "HEADSCALE_PREAUTH_KEY"
                  valueFrom = {
                    secretKeyRef = {
                      name = "coder-app-secret"
                      key  = "tailscale"
                    }
                  }
                },
              ]

              lifecycle = {
                preStop = {
                  exec = {
                    command = ["sh", "-c", "TS_SOCK=\"$${XDG_RUNTIME_DIR:-/tmp/run-1000}/tailscaled.sock\"; PATH=\"/home/coder/.local/bin:$PATH\" tailscale --socket=\"$TS_SOCK\" logout || true"]
                  }
                }
              }

              resources = {
                requests = {
                  cpu            = "250m"
                  memory         = "512Mi"
                  "devic.es/tun" = "1"
                }
                limits = {
                  cpu            = "${data.coder_parameter.cpu.value}"
                  memory         = "${data.coder_parameter.memory.value}Gi"
                  "devic.es/tun" = "1"
                }
              }

              volumeMounts = concat(
                [
                  {
                    mountPath = "/home/coder"
                    name      = "home"
                    readOnly  = false
                  },
                  # Stockage des layers/images Podman sur le nœud (overlay natif, hors Longhorn)
                  {
                    mountPath = "/home/coder/.local/share/containers/storage"
                    name      = "podman-storage"
                    readOnly  = false
                  },
                ],
                # Regenerable caches live on the node, not on the Longhorn PVC.
                [for p in local.workspace_cache_paths : {
                  mountPath = "/home/coder/${p}"
                  name      = "workspace-temporary"
                  subPath   = "caches/${p}"
                }],
                # Includes server/CLI versions installed by desktop VS Code Remote SSH.
                # Recreating the pod clears them; restarting only the container does not.
                [for p in local.vscode_server_roots : {
                  mountPath = "/home/coder/${p}"
                  name      = "workspace-temporary"
                  subPath   = "servers/${p}"
                }],
                # Mount persistent user data and extensions back inside each server root.
                [for p in local.vscode_persistent_paths : {
                  mountPath = "/home/coder/${p}"
                  name      = "home"
                  subPath   = p
                }],
              )
            },
          ]

          volumes = [
            # Disk-backed scratch space; deleted automatically when the pod is removed.
            # Existing PVC files hidden by these mounts are not deleted or migrated.
            {
              name     = "workspace-temporary"
              emptyDir = {}
            },
            # Ephemeral storage for Podman layers/images (required for native rootless overlay).
            {
              name     = "podman-storage"
              emptyDir = {}
            },
            {
              name = "home"
              persistentVolumeClaim = {
                claimName = kubernetes_persistent_volume_claim_v1.home.metadata.0.name
                readOnly  = false
              }
            },
          ]

          affinity = {
            // This affinity attempts to spread out all workspace pods evenly across
            // nodes.
            podAntiAffinity = {
              preferredDuringSchedulingIgnoredDuringExecution = [
                {
                  weight = 1
                  podAffinityTerm = {
                    topologyKey = "kubernetes.io/hostname"
                    labelSelector = {
                      matchExpressions = [
                        {
                          key      = "app.kubernetes.io/name"
                          operator = "In"
                          values   = ["coder-workspace"]
                        },
                      ]
                    }
                  }
                },
              ]
            }
          }
        }
      }
    }
  }
}
