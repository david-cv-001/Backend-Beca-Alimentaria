# 0003 - Alembic as Single Source of Schema

- Status: Accepted
- Date: 2026-10-21

## Context
Schema must be version controlled and reproducible across environments.

## Decision
Use Alembic for all schema changes. No manual DDL outside migrations. Enable pgvector extension via migration if needed.

While the project has no deployed database, the history is grouped into three baseline migrations by domain:

1. `0001_initial_core` — extensions, tenants, users and students.
2. `0002_biometrics` — face embeddings and verification attempts.
3. `0003_benefits` — benefit periods, assignments and per-period capacity overrides.

From now on, every schema change adds a new incremental revision on top of `0003_benefits`. Squashing again is only allowed with a deliberate database reset.

## Consequences
- Consistent schema
- Easy rollback/upgrade
- Reviewable schema changes
- Short migration history; resetting the local Docker volume is required after a squash
