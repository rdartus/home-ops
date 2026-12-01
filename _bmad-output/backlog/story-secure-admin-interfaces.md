---
id: 6
type: story
title: "Restrict administrative interface access"
parent: ""
covers: []
after: []
refined: false
hitl: false
risk: low
---

# Restrict administrative interface access

## Description

Protect public dashboard requests with Authentik while allowing configured LAN and tailnet clients to bypass SSO.

## Requirements

Verify: Named public routes use Authentik, LAN/tailnet bypasses match configured ranges, and Longhorn is restricted to those ranges.

## References

- implementation — `_bmad-output/backlog/feature-secure-admin-interfaces-plan.md`