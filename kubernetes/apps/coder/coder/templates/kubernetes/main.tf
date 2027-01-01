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
    "Google.google-antigravity",
    "ms-python.python",       # Support de Python
    "charliermarsh.ruff",     # Recommandé avec uv (Linter/Formatter)
    "rust-lang.rust-analyzer",     # Recommandé avec uv (Linter/Formatter)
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
  description  = "The memory tier in GB (dev capped at 3.5 GiB, dind at 1.5 GiB)"
  default      = "2"
  icon         = "/icon/memory.svg"
  mutable      = true
  option {
    name  = "2 GB"
    value = "2"
  }
  option {
    name  = "3 GB"
    value = "3"
  }
  option {
    name  = "4 GB"
    value = "4"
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
    mkdir -p "$HOME/.config/opencode" "/tmp/run-1000"
    chmod 700 "/tmp/run-1000"

    cat > "$HOME/.workspace-env" <<'EOF'
export BUN_INSTALL="$HOME/.bun"
export PATH="$HOME/.local/bin:$HOME/.bun/bin:$HOME/.cargo/bin:$PATH"
export OPENCODE_CONFIG_DIR="$HOME/.config/opencode"
export OPENCODE_DISABLE_AUTOUPDATE=true
export XDG_RUNTIME_DIR="/tmp/run-1000"
export DOCKER_HOST="unix:///var/run/docker/docker.sock"
export CARGO_BUILD_JOBS="1"
export RAYON_NUM_THREADS="2"
export CARGO_TARGET_DIR="$HOME/.cache/cargo-target"
EOF

    # Source ce fichier dans les shells interactifs
    for rc in "$HOME/.profile" "$HOME/.bashrc" "$HOME/.zshrc"; do
      touch "$rc"
      grep -q 'source "$HOME/.workspace-env"' "$rc" 2>/dev/null || \
        echo 'source "$HOME/.workspace-env"' >> "$rc"
    done

    # Charge l’environnement dans ce script
    . "$HOME/.workspace-env"

    # Nettoyage automatique au restart du workspace
    prune_keep_newest() {
      local dir="$1"
      local keep="$2"
      shift 2
      [ -d "$dir" ] || return 0
      local i=0 entry
      while IFS= read -r entry; do
        [ -n "$entry" ] || continue
        i=$((i + 1))
        if [ "$i" -gt "$keep" ]; then
          rm -rf -- "$entry" || true
        fi
      done < <(find "$dir" -mindepth 1 -maxdepth 1 "$@" -printf '%T@\t%p\n' 2>/dev/null | sort -rn | cut -f2-)
    }

    for server_dir in \
      "$HOME/.vscode-server" \
      "$HOME/.vscode-insiders-server" \
      "$HOME/.cursor-server" \
      "$HOME/.windsurf-server" \
      "$HOME/.vscodium-server" \
      "$HOME/.antigravity-server"; do
      [ -d "$server_dir" ] || continue
      prune_keep_newest "$server_dir/cli/servers" 1 -type d ! -name '.locks'
      prune_keep_newest "$server_dir/bin" 1 -type d
      prune_keep_newest "$server_dir" 1 -type f -name 'code-*'
      prune_keep_newest "$server_dir" 2 -type f -name '.cli.*.log'
      rm -rf \
        "$server_dir/data/CachedExtensionVSIXs/"* \
        "$server_dir/data/CachedData/"* \
        "$server_dir/data/Cache/"* \
        2>/dev/null || true
      prune_keep_newest "$server_dir/data/logs" 3 -type d
    done

    rm -rf \
      "$HOME/.local/share/code-server/CachedExtensionVSIXs/"* \
      "$HOME/.local/share/code-server/CachedData/"* \
      "$HOME/.local/share/code-server/Cache/"* \
      2>/dev/null || true
    prune_keep_newest "$HOME/.local/share/code-server/logs" 3 -type d
    rm -f "$HOME/.local/bin"/agy.*.old "$HOME/.gemini/bin"/agy.*.old 2>/dev/null || true
    prune_keep_newest "$HOME/.copilot/logs" 5 -type f -name '*.log'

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

    # Rclone
    if ! command -v rclone >/dev/null 2>&1; then
      curl -fsSL https://rclone.org/install.sh | sudo bash
    fi

    export PATH="$BUN_INSTALL/bin:$PATH"

    # OpenCode
    if ! command -v opencode >/dev/null 2>&1; then
      bun install -g --trust @opencode/cli
    fi

    OPENCODE_DIR="$HOME/.bun/install/global/node_modules/@opencode"
    if [ -f "$OPENCODE_DIR/cli/bin/opencode.exe" ]; then
      ACTIVE_OPENCODE_INO="$(stat -c '%i' "$OPENCODE_DIR/cli/bin/opencode.exe" 2>/dev/null || true)"
      if [ -n "$ACTIVE_OPENCODE_INO" ]; then
        for pkg in "$OPENCODE_DIR"/cli-*; do
          [ -d "$pkg" ] || continue
          PKG_INO="$(stat -c '%i' "$pkg/bin/opencode" 2>/dev/null || true)"
          if [ "$PKG_INO" != "$ACTIVE_OPENCODE_INO" ]; then
            rm -rf -- "$pkg" || true
          fi
        done
      fi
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

    # --- Docker CLI + Compose + Buildx (connecté au sidecar docker:dind) ---
    if [ -L /usr/local/bin/docker ] && [ "$(readlink -f /usr/local/bin/docker)" = "/usr/bin/podman" ]; then
      sudo rm -f /usr/local/bin/docker
    fi

    if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
      sudo apt-get update -y
      sudo apt-get install -y ca-certificates curl gnupg
      sudo install -m 0755 -d /etc/apt/keyrings
      if [ ! -f /etc/apt/keyrings/docker.asc ]; then
        curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo tee /etc/apt/keyrings/docker.asc >/dev/null
        sudo chmod a+r /etc/apt/keyrings/docker.asc
      fi
      UBUNTU_CODENAME="$(. /etc/os-release && printf '%s' "$${VERSION_CODENAME:-noble}")"
      echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $${UBUNTU_CODENAME} stable" \
        | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
      sudo apt-get update -y
      sudo apt-get install -y docker-ce-cli docker-buildx-plugin docker-compose-plugin
    fi

    # Lien /var/run/docker.sock -> socket partagé du sidecar dind (pour les outils qui ignorent DOCKER_HOST)
    sudo ln -sf /var/run/docker/docker.sock /var/run/docker.sock

    # Attendre que le sidecar docker:dind soit prêt (max 30s)
    for _ in $(seq 1 60); do
      if docker info >/dev/null 2>&1; then
        break
      fi
      sleep 0.5
    done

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
    docker --version >/dev/null 2>&1 || true
    docker compose version >/dev/null 2>&1 || true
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
    ".cache/cargo-target",
    ".cache/typescript",
    ".cache/antigravity",
    ".cargo/registry",
    ".cargo/git",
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

  workspace_memory_gb = tonumber(data.coder_parameter.memory.value)
  workspace_cpu_cores = tonumber(data.coder_parameter.cpu.value)

  # Plafonne dev + dind (max 3.5 GiB + 1.5 GiB = 5 GiB) pour éviter un OOM global sur nucsamere (15 GiB).
  dev_memory_limit_mi    = min(local.workspace_memory_gb * 1024, 3584)
  dev_memory_request_mi  = min(1536, local.dev_memory_limit_mi)
  dind_memory_limit_mi   = local.workspace_memory_gb >= 4 ? 1536 : 1024
  dind_memory_request_mi = min(512, local.dind_memory_limit_mi)
  dind_cpu_limit         = tostring(min(local.workspace_cpu_cores, 1))
}

resource "kubernetes_deployment_v1" "main" {
  count = data.coder_workspace.me.start_count
  depends_on = [
    kubernetes_persistent_volume_claim_v1.home
  ]
  wait_for_rollout = false
  metadata {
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

  spec {
    replicas = 1
    selector {
      match_labels = {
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
    strategy {
      type = "Recreate"
    }

    template {
      metadata {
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
      spec {
        security_context {
          run_as_user         = 1000
          fs_group            = 1000
          run_as_non_root     = true
          supplemental_groups = [44, 109, 104]
        }

        init_container {
          name              = "init-workspace-dirs"
          image             = "codercom/enterprise-universal:ubuntu"
          image_pull_policy = "IfNotPresent"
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

              # Prepare ephemeral cache sub_path targets and their mount points on home PVC
              %{for p in local.workspace_cache_paths~}
              ensure_tree "/mnt/home" "${p}"
              find "/mnt/home/${p}" -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +
              ensure_tree "/mnt/workspace-temporary" "caches/${p}"
              %{endfor}

              # Prepare VS Code server roots on workspace-temporary and mount points on home PVC
              %{for p in local.vscode_server_roots~}
              ensure_tree "/mnt/home" "${p}"
              find "/mnt/home/${p}" -mindepth 1 -maxdepth 1 ! -name "data" ! -name "extensions" -exec rm -rf -- {} +
              ensure_tree "/mnt/workspace-temporary" "servers/${p}"
              %{endfor}

              # Prepare persistent VS Code data/extensions sub_paths on home PVC and nested mount points
              %{for p in local.vscode_persistent_paths~}
              ensure_tree "/mnt/home" "${p}"
              ensure_tree "/mnt/workspace-temporary" "servers/${p}"
              %{endfor}
            EOT
          ]

          security_context {
            run_as_user                = 0
            run_as_group               = 0
            run_as_non_root            = false
            allow_privilege_escalation = false
            capabilities {
              drop = ["ALL"]
              add  = ["CHOWN", "DAC_OVERRIDE", "FOWNER"]
            }
            seccomp_profile {
              type = "RuntimeDefault"
            }
          }

          resources {
            requests = {
              "cpu"    = "50m"
              "memory" = "32Mi"
            }
            limits = {
              "cpu"    = "200m"
              "memory" = "128Mi"
            }
          }

          volume_mount {
            mount_path = "/mnt/home"
            name       = "home"
            read_only  = false
          }

          volume_mount {
            mount_path = "/mnt/workspace-temporary"
            name       = "workspace-temporary"
            read_only  = false
          }
        }

        container {
          name              = "dev"
          image             = "codercom/enterprise-universal:ubuntu"
          image_pull_policy = "Always"
          command           = ["sh", "-c", coder_agent.main.init_script]

          security_context {
            run_as_user                = 1000
            run_as_non_root            = true
            allow_privilege_escalation = true
            seccomp_profile {
              type = "RuntimeDefault"
            }
          }

          env {
            name  = "CODER_AGENT_TOKEN"
            value = coder_agent.main.token
          }
          env {
            name  = "CARGO_HOME"
            value = "/home/coder/.cargo"
          }
          env {
            name  = "RUSTUP_HOME"
            value = "/home/coder/.rustup"
          }
          env {
            name  = "CARGO_BUILD_JOBS"
            value = "1"
          }
          env {
            name  = "RAYON_NUM_THREADS"
            value = "2"
          }
          env {
            name  = "CARGO_TARGET_DIR"
            value = "/home/coder/.cache/cargo-target"
          }
          env {
            name  = "XDG_RUNTIME_DIR"
            value = "/tmp/run-1000"
          }
          env {
            name  = "DOCKER_HOST"
            value = "unix:///var/run/docker/docker.sock"
          }
          env {
            name = "HEADSCALE_PREAUTH_KEY"
            value_from {
              secret_key_ref {
                name = "coder-app-secret"
                key  = "tailscale"
              }
            }
          }

          lifecycle {
            pre_stop {
              exec {
                command = ["sh", "-c", "TS_SOCK=\"$${XDG_RUNTIME_DIR:-/tmp/run-1000}/tailscaled.sock\"; PATH=\"/home/coder/.local/bin:$PATH\" tailscale --socket=\"$TS_SOCK\" logout || true"]
              }
            }
          }

          resources {
            requests = {
              "cpu"          = "500m"
              "memory"       = "${local.dev_memory_request_mi}Mi"
              "devic.es/dri" = "1"
            }
            limits = {
              "cpu"          = "${data.coder_parameter.cpu.value}"
              "memory"       = "${local.dev_memory_limit_mi}Mi"
              "devic.es/dri" = "1"
            }
          }

          volume_mount {
            mount_path = "/home/coder"
            name       = "home"
            read_only  = false
          }

          volume_mount {
            mount_path = "/var/run/docker"
            name       = "docker-sock"
            read_only  = false
          }

          # Regenerable caches live on the node, not on the Longhorn PVC.
          dynamic "volume_mount" {
            for_each = toset(local.workspace_cache_paths)
            content {
              mount_path = "/home/coder/${volume_mount.value}"
              name       = "workspace-temporary"
              sub_path   = "caches/${volume_mount.value}"
            }
          }

          # Includes server/CLI versions installed by desktop VS Code Remote SSH.
          # Recreating the pod clears them; restarting only the container does not.
          dynamic "volume_mount" {
            for_each = toset(local.vscode_server_roots)
            content {
              mount_path = "/home/coder/${volume_mount.value}"
              name       = "workspace-temporary"
              sub_path   = "servers/${volume_mount.value}"
            }
          }

          # Mount persistent user data and extensions back inside each server root.
          dynamic "volume_mount" {
            for_each = toset(local.vscode_persistent_paths)
            content {
              mount_path = "/home/coder/${volume_mount.value}"
              name       = "home"
              sub_path   = volume_mount.value
            }
          }
        }

        container {
          name              = "dind"
          image             = "docker:29-dind"
          image_pull_policy = "IfNotPresent"
          # Démarrage explicite de dockerd uniquement sur socket Unix (pas de port TCP 2375 exposé)
          # avec groupe 1000 pour accès direct par l'utilisateur coder (UID/GID 1000).
          args = [
            "dockerd",
            "--host=unix:///var/run/docker/docker.sock",
            "--group=1000",
          ]

          security_context {
            privileged                 = true
            run_as_user                = 0
            run_as_group               = 0
            run_as_non_root            = false
            allow_privilege_escalation = true
          }

          env {
            name  = "DOCKER_TLS_CERTDIR"
            value = ""
          }

          resources {
            requests = {
              "cpu"          = "200m"
              "memory"       = "${local.dind_memory_request_mi}Mi"
              "devic.es/dri" = "1"
            }
            limits = {
              "cpu"          = local.dind_cpu_limit
              "memory"       = "${local.dind_memory_limit_mi}Mi"
              "devic.es/dri" = "1"
            }
          }

          volume_mount {
            mount_path = "/var/run/docker"
            name       = "docker-sock"
            read_only  = false
          }

          volume_mount {
            mount_path = "/var/lib/docker"
            name       = "docker-storage"
            read_only  = false
          }

          # Montage du PVC home au même chemin pour que les bind mounts (-v $PWD:/app) fonctionnent
          volume_mount {
            mount_path = "/home/coder"
            name       = "home"
            read_only  = false
          }
        }

        # Disk-backed scratch space; deleted automatically when the pod is removed.
        # init-workspace-dirs cleans legacy PVC files hidden under these mounts on pod startup
        # (preserving data and extensions under VS Code server roots).
        volume {
          name = "workspace-temporary"
          empty_dir {}
        }

        # Ephemeral socket directory shared between dev and dind.
        volume {
          name = "docker-sock"
          empty_dir {}
        }

        # Ephemeral storage for Docker layers/images (native overlay2 off Longhorn).
        volume {
          name = "docker-storage"
          empty_dir {
            size_limit = "30Gi"
          }
        }

        volume {
          name = "home"
          persistent_volume_claim {
            claim_name = kubernetes_persistent_volume_claim_v1.home.metadata.0.name
            read_only  = false
          }
        }

        affinity {
          # Empêche le scheduling du sidecar privileged docker:dind sur le control-plane (etcd/PKI).
          node_affinity {
            required_during_scheduling_ignored_during_execution {
              node_selector_term {
                match_expressions {
                  key      = "node-role.kubernetes.io/control-plane"
                  operator = "DoesNotExist"
                }
              }
            }
          }

          // This affinity attempts to spread out all workspace pods evenly across
          // nodes.
          pod_anti_affinity {
            preferred_during_scheduling_ignored_during_execution {
              weight = 1
              pod_affinity_term {
                topology_key = "kubernetes.io/hostname"
                label_selector {
                  match_expressions {
                    key      = "app.kubernetes.io/name"
                    operator = "In"
                    values   = ["coder-workspace"]
                  }
                }
              }
            }
          }
        }
      }
    }
  }
}
