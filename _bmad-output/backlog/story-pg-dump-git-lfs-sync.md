---
id: 3
type: story
title: "Publish PostgreSQL dumps to Git LFS"
parent: ""
covers: []
after: []
refined: false
hitl: false
risk: low
---

# Publish PostgreSQL dumps to Git LFS

## Description

Publish daily PostgreSQL dumps and preserve a monthly fallback through Git LFS, with restore consuming the configured main branch.

## Requirements

Verify: Git LFS sync publishes current dumps and preserves the previous month; restore sync points to main.

## References

- implementation — `_bmad-output/backlog/feature-pg-dump-git-lfs-sync-plan.md`