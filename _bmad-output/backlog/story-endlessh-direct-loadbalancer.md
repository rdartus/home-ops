---
id: 2
type: story
title: "Expose endlessh through a dedicated MetalLB LoadBalancer"
parent: ""
covers: []
after: []
refined: false
hitl: false
risk: low
---

# Expose endlessh through a dedicated MetalLB LoadBalancer

## Description

Expose endlessh directly through MetalLB so CrowdSec receives client IPs; the router forward is changed by the operator.

## Requirements

Verify: The service exposes port 22 at 192.168.1.6 with Local traffic policy, without a Traefik TCP route.

## References

- implementation — `_bmad-output/backlog/bugfix-endlessh-direct-loadbalancer-plan.md`