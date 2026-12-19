---
title: 'Migrate Authentik custom configurations to GitOps blueprints using app Vault secrets'
type: feature
ticket: ''
created: '2026-12-19'
status: built
baseline_revision: 'e5e7a449e40edc66133a1999793447f75cd5d2c9'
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

**Problem:** Live Authentik `2026.11.0` (`default` namespace) still holds all custom non-default configurations outside Git (only `pirate-branding.yaml` is declarative); the previously parked branch `wip/authentik-blueprints` (`0a2fe7b5`) relied on a duplicated `kv-v2/authentik/blueprints` Vault path instead of each app's canonical Vault OIDC secret.

**Approach:** Bring in the 5 verified non-default Authentik blueprints from `wip/authentik-blueprints` (`00-core.yaml`, `10-users.yaml`, `20-providers-proxy.yaml`, `30-providers-oauth2.yaml`, `40-applications.yaml`) and wire `30-providers-oauth2.yaml` directly to each app's existing Vault path via 21 normalized `VaultStaticSecret`s (`authentik-secrets-oidc.yaml`, exposing ONLY `client_id` & `client_secret`), mounted into Authentik via a single read-only `projected` volume at `/secrets/oidc/<slug>/client_{id,secret}`, plus updating `idm-policy.json` in `vault-config.yaml` with exact `read` rules for the 21 app paths.

**Success signal:** All 5 blueprints pass Authentik `2026.11.0` `Importer.validate()` dry-run with 0 errors and 100% live parity, all 21 `VaultStaticSecret` Go templates pass Go `text/template` render tests, Kustomize & Flux builds (`authentik` and `vault`) pass with 0 secrets in Git, and after updating live `plcidm` policy and pushing, all 21 `VaultStaticSecret`s sync cleanly and Authentik applies all 5 `HomeOps - *` blueprints with `status=successful`.

## Boundaries & Constraints

**Always:**
- Reuse the verified non-default blueprints from `wip/authentik-blueprints` (`00-core.yaml` including `order: 0` on `enrollment-prompt-binding`, `10-users.yaml`, `20-providers-proxy.yaml`, `40-applications.yaml`), updating ONLY `30-providers-oauth2.yaml` `!File` paths to `/secrets/oidc/<slug>/client_id` and `/secrets/oidc/<slug>/client_secret`.
- Keep `GoogleAuth` reusing `authentik-key-secret` via `items:` restricted to `_gsuite-id` and `_gsuite-secret` at `/secrets/authentik-config/`.
- Filter every one of the 21 `VaultStaticSecret`s with `excludeRaw: true`, `excludes: [".*"]`, and `templates` emitting ONLY `client_id` and `client_secret` (`| trim`), so no unrelated app secrets (`encryption_key`, `servers.json`, `tailscale_key`, etc.) enter Kubernetes Secrets in `default` or Authentik pods.
- Mount all 21 Secrets via one non-optional, read-only `projected` volume (`authentik-oidc-secrets`) at `/secrets/oidc` in `helm-values.yaml`.
- Grant `idm-policy.json` (`plcidm`) explicit `read` capabilities ONLY on the exact 21 `kv-v2/data/<path>` entries (no broad wildcards).
- Store zero secret values in Git; leave unrelated pre-existing dirty BMAD files untouched; stage only Phase 2 files when committing.

**Never:**
- Never create or reference a duplicated `kv-v2/authentik/blueprints` path.
- Never set `optional: true` on the `projected` secret volume sources.
- Never mutate live Vault or push commits during implementation (push + live verification happen only after operator confirms live `plcidm` policy update).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| 21 `VaultStaticSecret`s | 9 apps use `oidcClient`/`oidcSecret`, 12 use `client_id`/`client_secret` | Each emits K8s Secret `authentik-oidc-<slug>` with ONLY `client_id` & `client_secret` (`excludeRaw: true`, `excludes: [".*"]`) | Missing key fails VSO render cleanly |
| Projected volume `/secrets/oidc` | 21 `authentik-oidc-<slug>` Secrets | Mounts `<slug>/client_id` & `<slug>/client_secret` read-only for all 21 providers | Non-optional sources block startup if any Secret is unsynced |
| `idm-policy.json` | Exact 21 `kv-v2/data/<path>` `read` entries | Grants least-privilege read for DR; live Vault updated via `vault policy write plcidm` before push | Missing rule blocks VSO sync safely |
| Live Authentik reconciliation | 5 `HomeOps - *` blueprints | Existing objects matched idempotently via `metaapplyblueprint` ordering; user passwords & `akadmin` preserved | Validation errors halt apply before mutation |
| `GoogleAuth` secret reuse | `authentik-key-secret` (`items: [_gsuite-id, _gsuite-secret]`) | Mounted at `/secrets/authentik-config/`; `!File` strips whitespace | Missing file blocks startup |

</frozen-after-approval>

## Code Map

- `wip/authentik-blueprints` (`git show wip/authentik-blueprints:...`) -- verified source for `00-core.yaml`, `10-users.yaml`, `20-providers-proxy.yaml`, `30-providers-oauth2.yaml`, `40-applications.yaml`.
- `kubernetes/apps/default/authentik/app/authentik-secrets-oidc.yaml` (NEW) -- multi-document YAML declaring all 21 `VaultStaticSecret` resources (`vault-kv-authentik-oidc-<slug>` -> `authentik-oidc-<slug>`, `vaultAuthRef: idm-auth`).
- `kubernetes/apps/default/authentik/app/blueprints/` -- 5 modular blueprints (`00-core.yaml`..`40-applications.yaml`), leaving `pirate-branding.yaml` untouched.
- `kubernetes/apps/default/authentik/app/kustomization.yaml` -- register `authentik-secrets-oidc.yaml` and `authentik-config-blueprints` ConfigMap generator (`disableNameSuffixHash: true`).
- `kubernetes/apps/default/authentik/app/helm-values.yaml` -- add `authentik-config-blueprints` to `blueprints.configMaps`, mount `authentik-key-secret` (`items: [_gsuite-id, _gsuite-secret]`) at `/secrets/authentik-config`, and mount the single `projected` volume `authentik-oidc-secrets` at `/secrets/oidc`.
- `kubernetes/apps/vault/vault/app/vault-config.yaml` -- add exact 21 `kv-v2/data/<path>` `read` entries to `idm-policy.json`.

## Tasks & Acceptance

**Execution:**
- [x] `kubernetes/apps/vault/vault/app/vault-config.yaml` -- Add exact `read` rules in `idm-policy.json` for all 21 app Vault paths (`autobrr`, `books/config`, `christmas`, `coder`, `dawarich/config`, `filebrowser`, `ghostfolio`, `homeassistant/config`, `immich`, `jellyfin/config`, `kavita/config`, `kubeprom/grafana`, `livres/config`, `mealie`, `paperless`, `pgadmin`, `scale/config`, `tor/config`, `trek/config`, `upsnap/config`, `vault/oidc`) -- Grants `idm-auth` least-privilege read access to canonical app OIDC paths.
- [x] `kubernetes/apps/default/authentik/app/authentik-secrets-oidc.yaml` -- Create 21 `VaultStaticSecret` resources (`vault-kv-authentik-oidc-<slug>` -> `authentik-oidc-<slug>`, `vaultAuthRef: idm-auth`, `excludeRaw: true`, `excludes: [".*"]`, `templates` normalizing `oidcClient`/`oidcSecret` or `client_id`/`client_secret` to `client_id`/`client_secret`) -- Syncs only OIDC credentials from each app's Vault path into normalized K8s Secrets.
- [x] `kubernetes/apps/default/authentik/app/blueprints/{00-core,10-users,20-providers-proxy,30-providers-oauth2,40-applications}.yaml` -- Restore the 5 verified blueprints from `wip/authentik-blueprints` and update `30-providers-oauth2.yaml` `!File` paths to `/secrets/oidc/<slug>/client_id` and `/secrets/oidc/<slug>/client_secret` -- Declares all non-default Authentik configs pointing to canonical app Vault secrets.
- [x] `kubernetes/apps/default/authentik/app/kustomization.yaml` & `kubernetes/apps/default/authentik/app/helm-values.yaml` -- Register `authentik-secrets-oidc.yaml`, add `authentik-config-blueprints` ConfigMap generator (`disableNameSuffixHash: true`) and `blueprints.configMaps` entry, mount `authentik-key-secret` (`items: [_gsuite-id, _gsuite-secret]`) at `/secrets/authentik-config`, and mount all 21 `authentik-oidc-<slug>` Secrets via one non-optional read-only `projected` volume at `/secrets/oidc` -- Integrates blueprints and canonical OIDC secret mounts into HelmRelease.

**Acceptance Criteria:**
- Given all 5 blueprints and live Authentik `2026.11.0`, when validated via `Importer.from_string(...).validate()` inside `authentik-worker` (read-only dry-run with mock `/secrets/oidc/<slug>/client_{id,secret}` & `/secrets/authentik-config/_gsuite-{id,secret}`), then all 5 report `valid=True` and 0 errors, with 100% live parity.
- Given all 21 `VaultStaticSecret` templates in `authentik-secrets-oidc.yaml`, when verified against the exact Vault path/key mapping (`9 oidcClient/oidcSecret`, `12 client_id/client_secret`), Go `text/template` renders `client_id`/`client_secret` cleanly for all 21 and every path matches a `read` rule in `idm-policy.json` and a `projected` volume entry in `helm-values.yaml` and a `!File` path in `30-providers-oauth2.yaml`.
- Given updated manifests, when `bash scripts/validate-kustomization-paths.sh --all`, `bash scripts/flux-preflight.sh`, and `flux build ks --dry-run` for `authentik` (`default`) and `vault` (`vault`) run, then all exit 0.
- Given all added/modified files in Git, when scanned against live Authentik secrets, then 0 secret values appear in the repository.

## Implementation Notes

- Added 21 exact `kv-v2/data/<path>` `read` entries to `idm-policy.json` in `vault-config.yaml`; created `authentik-secrets-oidc.yaml` (21 filtered `VaultStaticSecret`s emitting only `client_id`/`client_secret`); restored the 5 verified blueprints from `wip/authentik-blueprints` (`00-core.yaml`, `10-users.yaml`, `20-providers-proxy.yaml`, `40-applications.yaml` byte-for-byte identical; `30-providers-oauth2.yaml` updated to `!File /secrets/oidc/<slug>/client_{id,secret}`); updated `kustomization.yaml` and `helm-values.yaml` with one non-optional read-only `projected` volume (`/secrets/oidc`) and `items:`-filtered `authentik-config-secrets`.
- Verification results:
  - Cross-consistency & Go `text/template`: `FORBIDDEN_REFS: 0`, `IDM_POLICY: 21/21 exact paths present`, `VSS_COUNT_AND_KEYS: 21/21 exact match`, `GO_TEMPLATES: 21/21 rendered cleanly`, `PROJECTED_VOLUME_AND_BP30: 42/42 exact match (non-optional, readOnly)`.
  - Authentik `2026.11.0` `Importer.validate()` dry-run (rolled back, 44 unique mock `!File` paths, `required: false` in-memory for `metaapplyblueprint`): all 5 blueprints `valid=True, warn_err=0`, `HOMEOPS_INSTANCES: 0`, `SECRET_SCAN: checked=59 leaks=0`.
  - `flux build ks --dry-run`: `BUILD_AUTHENTIK=OK`, `BUILD_VAULT=OK`; `bash scripts/validate-kustomization-paths.sh --all` and `bash scripts/flux-preflight.sh` exited 0 (Go `yq` v4.45.1 caveat noted).
- Pre-push rollout requirement: run `vault policy write plcidm` against live `vault-0` with the updated `idm-policy.json` BEFORE pushing.

## Plan Change Log

## Review Triage Log

Pass 1 (quick): 0 high / 3 medium / 4 low / 4 false / 0 maybe-false

| # | Finding | Verdict | Route | Evidence |
|---|---------|---------|-------|----------|
| 1 | `30-providers-oauth2.yaml:319` (`Provider for grafana` malformed `https//...` URI) | `low` | `defer` | Pre-existing live typo preserved 1:1 per frozen intent (already tracked in `deferred-work.md`). |
| 2 | `20-providers-proxy.yaml:118` (`Provider for sonarr` `http://sonarr.dartus.fr`) | `low` | `defer` | Pre-existing live config preserved 1:1 per frozen intent (already tracked in `deferred-work.md`). |
| 3 | `20-providers-proxy.yaml:153` (`Embedded Outpost` `kubernetes_namespace: authentik`) | `low` | `defer` | Pre-existing live outpost config preserved 1:1 per frozen intent (`service_connection` is null; already tracked in `deferred-work.md`). |
| 4 | `00-core.yaml:80-86` (`policy-name-google` returns `False`) | `false` | `reject` | Intentional live Authentik pattern to populate `prompt_data["username"]` and skip username prompt, explicitly preserved from `wip/authentik-blueprints`. |
| 5 | `40-applications.yaml:567-577` (`app-trek` no `policybinding`) | `medium` | `defer` | Pre-existing live config preserved 1:1 per frozen intent (already tracked in `deferred-work.md`). |
| 6 | `30-providers-oauth2.yaml:67,355` (`autobrr` / `home assistant` `redirect_uris: []`) | `medium` | `defer` | Pre-existing live permissive config preserved 1:1 per frozen intent (already tracked in `deferred-work.md`). |
| 7 | `30-providers-oauth2.yaml:101-102,428-429,506-507` (`books2`, `jellyfin`, `livres2` unanchored/unescaped regex URIs) | `low` | `defer` | Pre-existing live Authentik regex redirect URIs preserved 1:1 per frozen intent; deferred for follow-up hardening. |
| 8 | `30-providers-oauth2.yaml:771-774` (`Provider for vault` plaintext `http://` URIs) | `medium` | `defer` | Pre-existing live Authentik config preserved 1:1 per frozen intent; deferred for follow-up hardening. |
| 9 | `helm-values.yaml:218-225` & `00-core.yaml:102-103` (`GoogleAuth` `_gsuite-*` without `\| trim`) | `false` | `reject` | Disproved: Authentik `2026.11.0` `File.resolve()` calls `_file.read().strip()` (verified from container source) and live `authentik-key-secret` keys have zero trailing whitespace. |
| 10 | `vault-config.yaml:156-221` (`idm-policy.json` only runs on fresh init / runtime checks not run by inspection lens) | `false` | `reject` | All verification checks ran and passed in Step 3; live `vault policy write plcidm` is an explicit pre-push gate in the plan. |
| 11 | Plan checkboxes unchecked / empty notes | `false` | `reject` | Plan bookkeeping finding naming no code defect; updated in Step 4/5. |

## Design Notes

- Exact 21 `(slug, vault_path, id_key, secret_key)` mappings:
  - `oidcClient`/`oidcSecret` (9): `autobrr` (`autobrr`), `christmas` (`christmas`), `coder` (`coder`), `filebrowser` (`filebrowser`), `ghostfolio` (`ghostfolio`), `immich` (`immich`), `mealie` (`mealie`), `paperless` (`paperless`), `pgadmin` (`pgadmin`).
  - `client_id`/`client_secret` (12): `books` (`books/config`), `dawarich` (`dawarich/config`), `grafana` (`kubeprom/grafana`), `home-assistant` (`homeassistant/config`), `jellyfin` (`jellyfin/config`), `kavita` (`kavita/config`), `livres` (`livres/config`), `tailscale` (`scale/config`), `tor` (`tor/config`), `trek` (`trek/config`), `upsnap` (`upsnap/config`), `vault` (`vault/oidc`).
- Pre-push rollout note: because `vault-config.yaml` `initScript.sh` only runs on fresh Vault init, the operator must run `vault policy write plcidm` against live `vault-0` with the updated `idm-policy.json` BEFORE pushing so VSO can immediately sync all 21 `authentik-oidc-<slug>` Secrets.

## Verification

**Commands:**
- `bash scripts/validate-kustomization-paths.sh --all` -- expected: exit 0.
- `bash scripts/flux-preflight.sh` -- expected: exit 0.
- `flux build ks` dry-run for `authentik` (`default`) and `vault` (`vault`) -- expected: exit 0.
- Cross-consistency & Go `text/template` test across `idm-policy.json`, `authentik-secrets-oidc.yaml`, `helm-values.yaml` projected volume, and `30-providers-oauth2.yaml` `!File` paths -- expected: 21/21 exact match, 0 errors.
- Authentik `2026.11.0` `Importer.validate()` dry-run + live parity + secret-leak scan -- expected: `valid=True`, `warn_err=0`, `leaks=0`.
