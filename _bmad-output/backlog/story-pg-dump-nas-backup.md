---
id: 4
type: story
title: "Export PostgreSQL dumps to NAS"
parent: ""
covers: []
after: []
refined: false
hitl: false
risk: low
---

# Export PostgreSQL dumps to NAS

## Description

Copy PostgreSQL dumps to a NAS-backed volume with the existing secret flow and 30-day retention.

## Requirements

Verify: Dumps persist on the NAS volume, old files are pruned, and the restore path remains unchanged.

## References

- implementation — `_bmad-output/backlog/feature-pg-dump-nas-backup-plan.md`