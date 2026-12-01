---
id: home-ops
type: initiative
title: "Home Operations"
parent: ""
covers: []
sources:
  - "_bmad-output/initiative-home-ops/architecture-home-ops-2026-10-01/architecture-home-ops-2026-10-01.md"
companions:
  - "docs/README.md"
  - "docs/architecture.md"
  - "docs/inventory.md"
  - "docs/operations.md"
  - "docs/ai-context.md"
after: []
refined: true
risk: low
---

# Home Operations

## Description

This initiative records the existing home-ops platform and its declarative GitOps operating model. Its architecture source covers the repository, Talos cluster, Kubernetes platform, Flux-managed workloads, and operational tooling.

## Outcome

Cluster and service configuration remains reproducible from the repository, with Flux reconciling the declared Kubernetes state and operational guidance linked to the architecture.

## Constraints

- Keep Git as the durable source of Kubernetes desired state.
- Reuse shared platform capabilities for ingress, certificates, secrets, storage, databases, and observability.
- Express required reconciliation ordering through Flux dependencies and health checks.

## Done when

- The architecture source and its companions remain reachable from this initiative.
- Historical completed implementation records remain traceable as standalone backlog tickets.

## Boundaries

- No PRD or epic-to-requirement map exists in the source inventory; this migration does not create one.
- This initiative does not absorb the repository's Kubernetes manifests, Talos configuration, or operational docs; they remain at their current paths.

## References

- architecture — `_bmad-output/initiative-home-ops/architecture-home-ops-2026-10-01/architecture-home-ops-2026-10-01.md`
- companion — `docs/README.md`
- companion — `docs/architecture.md`
- companion — `docs/inventory.md`
- companion — `docs/operations.md`
- companion — `docs/ai-context.md`

## Notes

- Source conflict: no PRD, `epics.md`, or `sprint-status.yaml` was present; no requirements or epic relationships are inferred.