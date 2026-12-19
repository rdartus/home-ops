---
title: 'Standardize app OIDC secrets in Vault with VSO transformations'
type: refactor
ticket: ''
created: '2026-12-19'
status: built
baseline_revision: 'a3bdc9115794c94a0e2742aca0b788d980cb7a00'
route: full
route_source: pinned
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
context:
  - AGENTS.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Several OIDC-enabled apps embed `client_id`/`client_secret` inside JSON/Python blobs in Vault (`paperless-ngx`, `immich`, `pgadmin`), store them in SOPS (`grafana`), or lack dedicated Vault `kv-v2` paths (`vault`, `kavita`, `jellyfin`, `tor`), preventing Authentik blueprints from consuming each app's Vault OIDC credentials directly as a single source of truth.

**Approach:** Keep the 13 already-clean app Vault paths untouched (Option A); extract OIDC credentials into pure Vault keys for `paperless-ngx`, `immich`, and `pgadmin` while rendering their structured configs (`oidcProvider`, `immich.json`, `oidcConf`) via `VaultStaticSecret` `destination.transformation.templates`; migrate `grafana` from `grafana-secret.sops.yaml` to Vault (`kv-v2/kubeprom/grafana`, reusing `observability-auth`); and update `vault-config.yaml` bootstrap commands to publish pure OIDC keys for all 8 apps (`pgadmin`, `paperless`, `immich`, `grafana`, `vault`, `kavita`, `jellyfin`, `tor`).

**Success signal:** All 4 `VaultStaticSecret` Go templates render structurally identical configs to live K8s Secrets (valid JSON for `paperless` and `immich` with Handlebars preserved, exact Python literal for `pgadmin`, exact env vars for `grafana`), Kustomize/Flux builds pass for every touched app, zero secrets exist in Git, and live rollout instructions let the user verify all apps healthy before resuming Phase 2 (Authentik blueprints).

## Boundaries & Constraints

**Always:**
- Follow Option A: keep existing Vault paths (`kv-v2/pgadmin`, `kv-v2/paperless`, `kv-v2/immich`, `kv-v2/kubeprom/grafana`) and add pure paths `kv-v2/vault/oidc`, `kv-v2/kavita/config`, `kv-v2/jellyfin/config`, `kv-v2/tor/config`; do not modify the 13 already-clean apps.
- Match the exact live secret formats consumed by `pgadmin`, `paperless-ngx`, `immich`, and `grafana` (preserving `servers.json`, `encryption_key`, `gmailOidc*`, and Immich Handlebars `storageTemplate.template` escaped for Go `text/template`).
- Set `destination.overwrite: true` on `grafana-secret.yaml` for safe migration from SOPS-managed `grafana-secret`, and set `rolloutRestartTargets` on all 4 `VaultStaticSecret`s (`Deployment/pgadmin-pgadmin4`, `StatefulSet/paperless`, `Deployment/immich-server`, `Deployment/grafana`).
- Store zero secret values in Git; leave `vault-secret.sops.yaml` and live Vault untouched during implementation (provide exact safe operator commands for Vault seeding & SOPS update at handoff).
- Leave unrelated pre-existing uncommitted BMAD files untouched; stage only Phase 1 files when committing.

**Never:**
- Never commit plaintext secrets or modify live Vault / live cluster resources directly.
- Never touch Authentik blueprints in this phase (Phase 2 resumes from `wip/authentik-blueprints` after Phase 1 is verified live).
- Never push commits to remote.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| `pgadmin-secret.yaml` | `kv-v2/pgadmin` (`oidcClient`, `oidcSecret`, `servers.json`) | `pgadmin-secret` contains `servers.json` + templated `oidcConf` (`excludes: ["^oidc.*"]`, `excludeRaw: true`); raw `oidcClient`/`oidcSecret` excluded | Missing key fails VSO template render before overwriting Secret |
| `paperless-app-secret.yaml` | `kv-v2/paperless` (`oidcClient`, `oidcSecret`, `encryption_key`, `gmailOidcClient`, `gmailOidcSecret`) | `paperless-app-secret` contains pass-through keys + valid JSON `oidcProvider` (`excludes: ["^oidc.*"]`, `excludeRaw: true`) | Missing key fails VSO template render |
| `immich-secret.yaml` | `kv-v2/immich` (`oidcClient`, `oidcSecret`) | `immich-secret` contains ONLY valid JSON `immich.json` (`excludes: [".*"]`, `excludeRaw: true`) with trailing comma fixed and Handlebars `{{y}}/{{#if album}}...` preserved literally | Escaped `{{"{{"}}` prevents Go template syntax error |
| `grafana-secret.yaml` | `kv-v2/kubeprom/grafana` (`client_id`, `client_secret`) | `grafana-secret` (`overwrite: true`) contains ONLY `GF_AUTH_GENERIC_OAUTH_CLIENT_ID` and `GF_AUTH_GENERIC_OAUTH_CLIENT_SECRET` (`excludes: [".*"]`, `excludeRaw: true`); SOPS file removed | Missing Vault path keeps existing Secret until seeded |
| Unseeded Vault paths | Pushed before seeding `kv-v2/paperless`, `immich`, `kubeprom/grafana` | VSO fails template rendering on missing keys | Operator seeds live Vault BEFORE pushing |

</frozen-after-approval>

## Code Map

- `kubernetes/apps/home-automation/home-assistant/app/homeassistant-secret.yaml` -- existing VSO `destination.transformation.templates` & `rolloutRestartTargets` convention in this repo; read-only reference.
- `kubernetes/apps/database/pgadmin/app/pgadmin-secret.yaml` -- add `transformation` (`oidcConf`) and `rolloutRestartTargets` (`Deployment/pgadmin-pgadmin4`).
- `kubernetes/apps/default/paperless-ngx/app/paperless-app-secret.yaml` -- add `transformation` (`oidcProvider`) and `rolloutRestartTargets` (`StatefulSet/paperless`).
- `kubernetes/apps/default/immich/app/immich-secret.yaml` -- add `transformation` (`immich.json` with Go-escaped Handlebars) and `rolloutRestartTargets` (`Deployment/immich-server`).
- `kubernetes/apps/observability/grafana/app/kustomization.yaml`, `grafana-secret.sops.yaml`, `kubernetes/apps/observability/grafana/ks.yaml` -- replace SOPS secret with `grafana-secret.yaml` (`VaultStaticSecret`, `observability-auth`, `kv-v2/kubeprom/grafana`, `overwrite: true`), remove unused `decryption:` in `ks.yaml`.
- `kubernetes/apps/vault/vault/app/vault-config.yaml` -- update `initScript.sh` `vault kv put` lines for `paperless`, `pgadmin`, `immich` and add `kubeprom/grafana`, `vault/oidc`, `kavita/config`, `jellyfin/config`, `tor/config`.

## Tasks & Acceptance

**Execution:**
- [x] `kubernetes/apps/database/pgadmin/app/pgadmin-secret.yaml` -- Add `destination.transformation` (`excludeRaw: true`, `excludes: ["^oidc.*"]`, `templates.oidcConf`) and `rolloutRestartTargets: [{kind: Deployment, name: pgadmin-pgadmin4}]` -- Renders `oidcConf` from pure `oidcClient`/`oidcSecret` while preserving `servers.json`.
- [x] `kubernetes/apps/default/paperless-ngx/app/paperless-app-secret.yaml` -- Add `destination.transformation` (`excludeRaw: true`, `excludes: ["^oidc.*"]`, `templates.oidcProvider`) and `rolloutRestartTargets: [{kind: StatefulSet, name: paperless}]` -- Renders `oidcProvider` JSON from pure `oidcClient`/`oidcSecret` while preserving `encryption_key` and `gmailOidc*`.
- [x] `kubernetes/apps/default/immich/app/immich-secret.yaml` -- Add `destination.transformation` (`excludeRaw: true`, `excludes: [".*"]`, `templates["immich.json"]` with Go-escaped Handlebars and valid JSON) and `rolloutRestartTargets: [{kind: Deployment, name: immich-server}]` -- Renders `immich.json` from pure `oidcClient`/`oidcSecret`.
- [x] `kubernetes/apps/observability/grafana/app/grafana-secret.yaml`, `kustomization.yaml`, `grafana-secret.sops.yaml`, `kubernetes/apps/observability/grafana/ks.yaml` -- Create `VaultStaticSecret` (`vault-kv-grafana`, `path: kubeprom/grafana`, `vaultAuthRef: observability-auth`, `overwrite: true`, `templates` for `GF_AUTH_GENERIC_OAUTH_CLIENT_ID`/`SECRET`, `rolloutRestartTargets: [{kind: Deployment, name: grafana}]`), switch `kustomization.yaml` from SOPS to VSO, delete `grafana-secret.sops.yaml`, and remove unused `decryption:` from `ks.yaml` -- Migrates Grafana OIDC from SOPS to Vault.
- [x] `kubernetes/apps/vault/vault/app/vault-config.yaml` -- Update `initScript.sh` `vault kv put` lines for `paperless` (`oidcClient`/`oidcSecret`), `pgadmin` (remove `oidcConf`), `immich` (`oidcClient`/`oidcSecret`), and add `kubeprom/grafana`, `vault/oidc`, `kavita/config`, `jellyfin/config`, `tor/config` -- Keeps Vault DR bootstrap aligned with pure OIDC keys.

**Acceptance Criteria:**
- Given all 4 VSO Go templates (`pgadmin`, `paperless-ngx`, `immich`, `grafana`), when rendered with Go's `text/template` engine (or Sprig-compatible `trim` helper) against mock credentials, then `paperless` and `immich` produce valid JSON matching live config structure (with Immich Handlebars `{{y}}/{{#if album}}{{album}}{{else}}Other{{/if}}/{{MM}}/{{filename}}` intact), `pgadmin` matches live `oidcConf` syntax, and `grafana` produces exact `GF_AUTH_GENERIC_OAUTH_CLIENT_ID`/`SECRET`.
- Given the modified manifests, when `bash scripts/validate-kustomization-paths.sh --all`, `bash scripts/flux-preflight.sh`, and `flux build ks` dry-runs for `pgadmin`, `paperless-ngx`, `immich`, `grafana`, and `vault` run, then all exit 0.
- Given all added/modified files in Git, when scanned against live OIDC secret values from Authentik, then 0 secret values appear in the repository.

## Implementation Notes

- Updated `pgadmin-secret.yaml`, `paperless-app-secret.yaml`, `immich-secret.yaml`, and `vault-config.yaml`; replaced `grafana-secret.sops.yaml` with `grafana-secret.yaml` (`VaultStaticSecret`, `overwrite: true`, `vaultAuthRef: observability-auth`) and removed unused `decryption:` in `grafana/ks.yaml`. Phase 2 Authentik blueprints commit `0a2fe7b5` is parked on local branch `wip/authentik-blueprints`.
- Post-patch verification:
  - Go `text/template` render (`missingkey=error`, `trim`, `toJson`, `quote`) passed for both normal and special-character inputs (`'`, `"`, `\`, `\n`): `GO_RENDER_NORMAL=OK`, `GO_RENDER_SPECIAL=OK` (`pgadmin`, `paperless`, `immich` with Handlebars `{{y}}/{{#if album}}{{album}}{{else}}Other{{/if}}/{{MM}}/{{filename}}` intact, `grafana`).
  - `SECRET_SCAN: checked_secrets=56 scanned_files=7 leaks=0`.
  - `bash scripts/validate-kustomization-paths.sh --all` exit 0 (`Validation passed for 99 file(s).`), `bash scripts/flux-preflight.sh` exit 0 (Go `yq` v4.45.1 caveat noted), and `flux build ks --dry-run` OK for `pgadmin` (`database`), `paperless` (`default`), `immich` (`default`), `grafana` (`observability`), and `vault` (`vault`).
- Rollout note: `Kustomization/grafana` has `prune: true`, so removing `grafana-secret.sops.yaml` causes a brief prune/recreate window on cutover (running Grafana pod retains env vars in memory while VSO recreates `grafana-secret`). Pre-seeding `kv-v2/kubeprom/grafana`, `kv-v2/paperless`, and `kv-v2/immich` BEFORE pushing is mandatory.

## Plan Change Log

## Review Triage Log

Pass 1 (quick): 0 high / 2 medium / 1 low / 0 false / 0 maybe-false

| # | Finding | Verdict | Route | Evidence |
|---|---------|---------|-------|----------|
| 1 | `grafana-secret.sops.yaml` deleted with Flux `prune: true` causes prune/recreate window | `low` | `reject` | Mitigated by mandatory pre-push Vault seeding; running Grafana pod retains env vars in memory and VSO recreates `grafana-secret` immediately (`refreshAfter: 30s`). Documented in `Implementation Notes`. |
| 2 | `pgadmin-secret.yaml:27` unescaped single-quoted Python string interpolation | `medium` | `patch` | Replaced `'{{ .Secrets.oidcClient \| trim }}'` and `'{{ .Secrets.oidcSecret \| trim }}'` with `{{ .Secrets.oidcClient \| trim \| toJson }}` and `{{ .Secrets.oidcSecret \| trim \| toJson }}`; verified with special characters (`'`, `"`, `\`, `\n`). |
| 3 | `vault-config.yaml:413,418,445-446` references 4 key pairs not yet in `vault-secret.sops.yaml` | `medium` | `defer` | Intentionally excluded from this implementation per frozen intent (zero secret edits); tracked in `deferred-work.md` for operator DR update. |

## Design Notes

- VSO `transformation` semantics: `excludes` runs before `includes` and never filters `templates`; `excludeRaw: true` drops `_raw`.
- Immich Go template escaping for Handlebars `storageTemplate.template`: `{{"{{"}}y{{"}}"}}/{{"{{"}}#if album{{"}}"}}{{"{{"}}album{{"}}"}}{{"{{"}}else{{"}}"}}Other{{"{{"}}/if{{"}}"}}/{{"{{"}}MM{{"}}"}}/{{"{{"}}filename{{"}}"}}`.
- Pre-push operator checklist: seed live Vault (`vault kv patch` on `paperless` & `immich`; `vault kv put` on `kubeprom/grafana`, `vault/oidc`, `kavita/config`, `jellyfin/config`, `tor/config`) and add the 4 missing key pairs (`paperlessOIDC*`, `grafanaOIDC*`, `jellyfinOIDC*`, `torOIDC*`) to `vault-secret.sops.yaml` for DR.

## Verification

**Commands:**
- `bash scripts/validate-kustomization-paths.sh --all` -- expected: exit 0.
- `bash scripts/flux-preflight.sh` -- expected: exit 0.
- `flux build ks` dry-run for `pgadmin` (`database`), `paperless-ngx` (`default`), `immich` (`default`), `grafana` (`observability`), `vault` (`vault`) -- expected: exit 0 for all 5.
- Programmatic Go `text/template` render + JSON/structural parity test on all 4 `VaultStaticSecret` templates + live secret-leak scan -- expected: 0 errors, 0 leaks.
