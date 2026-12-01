---
type: migration
title: Move home-ops v6 artifacts into the v7 initiative layout
status: done
created: 2026-12-01
---

# Migration Plan: home-ops

## Scope and Answers

- Project: `home-ops`; output store remains this repository's `_bmad-output/`.
- Source folders: `_bmad-output/planning-artifacts/` and `_bmad-output/implementation-artifacts/`.
- The user confirmed these are the complete planning and implementation sources, with no files elsewhere.
- This is one standalone repository. Do not move the checkout, create a workspace, initialize a second Git repository, or combine it with sibling repos.
- No story is in progress or review: all seven implementation specs have `status: done`.
- The project has no `epics.md`, `sprint-status.yaml`, `stories.yaml`, or PRD. The migration is limited to the architecture document, standalone build records, and deferred work; do not invent epics or requirements.
- The user approved execution on 2026-12-01. The migration is complete; all source artifacts are accounted for below.

## Backup

- Migration backup: `.v6-v7-migration-backup-20261201-0707/`; its `.gitignore` contains `*`.
- The backup contains `_bmad/` as it stood immediately before v6 cleanup (already refreshed to v7) and all 10 source output files. The output tree was compared recursively against the live tree before this plan was written.
- Pre-install archive: `/tmp/home-ops-bmad-pre-v7-20261201-065942.tar.gz` preserves the original v6 runtime, output, skills, and OpenCode configuration from before the v7 installer ran.
- Keep both backups until the user is satisfied with the eventual migration.

## Inventory and Destination

| Source | Destination | Treatment |
|---|---|---|
| `planning-artifacts/architecture/architecture-home-ops-2026-10-01/` | `initiative-home-ops/architecture-home-ops-2026-10-01/` | Move the folder intact; rename `ARCHITECTURE-SPINE.md` to `architecture-home-ops-2026-10-01.md` to match the folder. Preserve `.memlog.md`. |
| `implementation-artifacts/spec-dawarich-gitops-integration.md` | `backlog/story-dawarich-gitops-integration.md` and `backlog/feature-dawarich-gitops-integration-plan.md` | Create the standalone entry and retain the complete implementation record in a done plan. Baseline `0813d2486408a09b8dabebceeebf4a8671f5e116`. |
| `implementation-artifacts/spec-endlessh-direct-loadbalancer.md` | `backlog/story-endlessh-direct-loadbalancer.md` and `backlog/bugfix-endlessh-direct-loadbalancer-plan.md` | Create entry and done plan. No trustworthy baseline is recorded. |
| `implementation-artifacts/spec-pg-dump-git-lfs-sync.md` | `backlog/story-pg-dump-git-lfs-sync.md` and `backlog/feature-pg-dump-git-lfs-sync-plan.md` | Create entry and done plan. Baseline `4f7c19b9cf02b3a4d22c9ff34733592ce711719a`. |
| `implementation-artifacts/spec-pg-dump-nas-backup.md` | `backlog/story-pg-dump-nas-backup.md` and `backlog/feature-pg-dump-nas-backup-plan.md` | Create entry and done plan. Baseline `e97e696684fb1521c3caeea7dfc199a45fcea0cb`. |
| `implementation-artifacts/spec-restore-kromgo-flux-version.md` | `backlog/story-restore-kromgo-flux-version.md` and `backlog/bugfix-restore-kromgo-flux-version-plan.md` | Create entry and done plan. No trustworthy baseline is recorded. |
| `implementation-artifacts/spec-secure-admin-interfaces.md` | `backlog/story-secure-admin-interfaces.md` and `backlog/feature-secure-admin-interfaces-plan.md` | Create entry and done plan. Baseline `e3ded3cc8c76f6d8609084461b49c9cbdf58f222`. The source is currently untracked and has user edits; preserve its exact current contents. |
| `implementation-artifacts/spec-test-pg-restore-gitsync.md` | `backlog/story-test-pg-restore-gitsync.md` and `backlog/feature-test-pg-restore-gitsync-plan.md` | Create entry and done plan. Baseline `14de14b440b27b1fd4f08aac87195bebdf5d238d`. |
| `implementation-artifacts/deferred-work.md` | `initiative-home-ops/deferred-work.md` | Move unchanged. |
| `initiative-home-ops/` | Create | Create the initiative envelope from the project name and architecture document; no PRD-derived requirements are available. Create `tickets/tickets.toml` empty if required by the v7 store. |
| `backlog/` | Create | Holds the seven standalone entries and plans above. |

All seven standalone entries use their spec's intent as the entry description and preserve the original acceptance criteria. No epic relationship or `covers` mapping is inferred.

## What Stays in Place

- `docs/`, `kubernetes/`, `talos/`, `ansible/`, `scripts/`, and CI configuration remain at their repository paths; they are code and companion documentation, not migration-owned artifacts.
- `docs/README.md` remains unchanged. Its line 11 architecture link still needs the user to update it to the new initiative document path.
- No unrecognized files remain at the `_bmad-output/` root; the old empty `planning-artifacts/` and `implementation-artifacts/` folders are removed during cleanup.
- The pre-migration backup directories remain outside the output store and are never committed.

## Configuration and References

- `[core].active_initiative = "initiative-home-ops"` is set in the gitignored `_bmad/custom/config.user.toml`.
- Keep the configured output folder as `{project-root}/_bmad-output`; do not move the store or change `planning_artifacts` / `implementation_artifacts` manually.
- The only live reference outside the store found is `docs/README.md:11`, which still links to the old architecture-spine path. Per migration rules, that file was not edited; update it to `_bmad-output/initiative-home-ops/architecture-home-ops-2026-10-01/architecture-home-ops-2026-10-01.md`.
- Internal references in `deferred-work.md` and the admin plan now point to the moved backlog plans and initiative document. A final search found no live v6 source paths; no moved Markdown file contained relative `../` links.
- No other path references outside the output store were found.

## Verification

- [x] The original 10 source files are accounted for: the architecture run and deferred-work are under `initiative-home-ops/`; seven completed specs are preserved as backlog build plans with their original bodies.
- [x] Architecture folder name and `.memlog.md` are preserved; the spine is renamed to match its folder. `backlog/`, the initiative, and their `tickets/` folders exist.
- [x] `tickets.py status` resolves the active initiative and backlog: seven tickets, all `done`; no parsing, plan-join, or prerequisite problems.
- [x] Each standalone item has one story entry and one plan; the seven original build records are retained.
- [x] Five baseline revisions were preserved: Dawarich, PostgreSQL Git LFS, PostgreSQL NAS, secure admin interfaces, and test restore. Endlessh and Kromgo have no recorded baseline; none was inferred.
- [x] No PRD/epic coverage map existed, so no epic, requirement, or `covers` relationship was invented.
- [x] No `spec-*` folders, old planning/implementation folders, or empty output directories remain. The output tree contains 21 files.
- [x] All internal moved-artifact paths resolve. `docs/README.md:11` is the one external stale link and is listed for the user to update.
- [x] `core.active_initiative` resolves to `initiative-home-ops`; output remains `_bmad-output/`; no module path setting needed a rewrite.
- [x] Backup `.v6-v7-migration-backup-20261201-0707/` contains the complete original 10-file output tree and a protected `_bmad/` copy. The pre-install archive remains at `/tmp/home-ops-bmad-pre-v7-20261201-065942.tar.gz`. Neither backup was committed.
- [x] Migration commits were limited to migration files: approval `98b2e173`, document move `61ff8a7c`, ticket tree `0e4ac7fb`, what-stays inventory `d5d07cf1`, and path rewrites `f606e593` (baseline `14795dab`).
- [x] The 12 unrelated Kubernetes/script changes remain uncommitted and untouched.