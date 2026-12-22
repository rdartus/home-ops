---
id: 7
type: story
title: "Harden cluster rebuild bootstrap and Flux dependency graph"
parent: backlog
after: []
hitl: false
risk: medium
---

# Harden cluster rebuild bootstrap and Flux dependency graph

## Description

Eliminate cold-start deadlocks (Talos/Cilium bootstrap, Prometheus CRDs, cert-manager/Vault/Traefik cycles, missing StorageClass/CNPG/secret dependencies, Vault init key loss) and enforce dependency invariants in CI so klusterfox can be rebuilt cleanly from scratch.

## Requirements

Verify: Talos bootstraps Cilium idempotently via KubeInlineManifestConfig with seamless Flux HelmRelease adoption; all 6 cold-start deadlocks and missing dependencies are resolved; scripts/audit-flux-deps.py passes in pre-push and CI alongside validate-kustomization-paths.sh and flux-preflight.sh.

## References

- parent — _bmad-output/backlog/backlog.md
- implementation — `_bmad-output/backlog/feature-cluster-rebuild-dependencies-plan.md`
