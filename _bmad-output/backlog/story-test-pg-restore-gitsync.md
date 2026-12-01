---
id: 7
type: story
title: "Validate git-sync with temporary PostgreSQL restore"
parent: ""
covers: []
after: []
refined: false
hitl: false
risk: low
---

# Validate git-sync with temporary PostgreSQL restore

## Description

Test the upgraded git-sync flow in an opt-in one-shot job using temporary PostgreSQL without touching production databases.

## Requirements

Verify: The opt-in job restores one selected dump into temporary PostgreSQL and reports sync or restore failures clearly.

## References

- implementation — `_bmad-output/backlog/feature-test-pg-restore-gitsync-plan.md`