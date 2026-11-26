# 0006 - Biometric Data Privacy

- Status: Accepted
- Date: 2026-10-21

## Context
Face embeddings are biometric data. Must not store original images. Need to consider privacy, retention, and audit.

## Decision
- Never persist original face images, not even temporarily in the upload directory
- Store only numeric embeddings (`vector(128)`) in the DB, tagged with `model_version`
- Limit logging (no PII, no images, no embeddings)
- Apply tenant isolation to all biometric data using the tenant of the authenticated user
- Audit every verification attempt in `verification_attempts`: IDs, result, scores and
  model version only; no images and no embeddings
- Require a passing liveness check over several frames both at enrollment and verification
- Deletion of a student's embeddings (retention/baja) must remove all their samples

## Consequences
- Reduced privacy risk
- Smaller storage
- Must be careful with logs and backups
