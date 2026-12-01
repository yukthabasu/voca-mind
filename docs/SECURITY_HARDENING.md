# VocaMind Security Hardening

## Status

Local engineering prototype.

This milestone documents implemented security controls
and automated verification. It does not establish
clinical effectiveness or production readiness.

## 1. Authentication

- Firebase ID token verification.
- Revoked-token checking.
- Disabled-account rejection.
- Bearer-token validation.
- Role-based authorization.
- Platform administrator restrictions.
- Firebase HTTP timeout configured to 20 seconds.

## 2. API Security

- Security response headers.
- No-store caching policy for API responses.
- Request body size limit of 1 MiB.
- Request body read deadline of 15 seconds.
- Process-local sliding-window rate limiting.
- Rejection of malformed request framing.
- Forwarded-header trust disabled in local Uvicorn startup.

Production deployments require additional gateway-level
rate limiting, HTTPS and infrastructure security controls.

## 3. Database Encryption

Application-level AES-256-GCM encryption protects
selected sensitive database fields.

Protected fields include:

- AI conversation messages.
- Professional conversation messages.
- Private client memory.
- Professional registration information.
- Professional verification reasons.
- User display names and dates of birth.
- Guardian wellbeing updates.
- Firebase notification device tokens.

Encryption uses randomized nonces and authenticated
context binding to records and fields.

Notification token hashes support token lookup and
integrity verification.

The local encryption key is stored outside the repository
with restricted filesystem permissions.

This is application-level encryption, not end-to-end
encryption. Authorized backend processes can decrypt data.

## 4. Database Migrations

- 020: Encrypt push notification tokens.
- 021: Encrypt private conversation and memory content.
- 022: Encrypt professional information.
- 023: Encrypt identity and guardian wellbeing information.

Current migration head:

023_encrypt_identity_data

Fresh database migration and existing-data migration
have both been verified.

Encryption migration recovery requires an appropriate
database backup and its matching encryption key.

## 5. Notification Privacy

- Explicit notification consent.
- Account-bound device registration.
- Consent version validation.
- Device ownership restrictions.
- Generic notification title and body.
- No private conversation content in push payloads.
- Private Android notification visibility.
- Android notification TTL of 60 seconds.
- APNS expiration of 60 seconds.
- Device token encryption.
- Delivery lease validation.
- Stale delivery result rejection.
- Delivery worker timeout of 30 seconds.
- Conservative handling of unknown delivery outcomes.

Notifications already accepted by an external provider
cannot reliably be recalled.

## 6. Logout Protection

- Account-bound registration checks.
- Registration blocked while logout is in progress.
- Serialized device registration and cleanup operations.
- Local registration marker invalidation.
- Remote device removal attempts.
- Independent local cleanup attempts.
- Firebase sign-out attempted despite cleanup failures.
- Token refresh authorization checks.

Network failures can prevent immediate remote revocation.
Already delivered notifications may remain visible.

## 7. Automated Verification

Verified on 2026-12-01:

| Verification | Result |
|---|---|
| Backend test suite | 1003 passed |
| Flutter test suite | 100 passed |
| PostgreSQL concurrency scenarios | 18 passed |
| Flutter static analysis | No issues |
| Fresh database migrations | Passed |
| Database schema consistency | Passed |
| Synthetic user encryption | 19 of 19 |
| Synthetic device encryption | 6 of 6 |
| Existing message encryption | 128 of 128 |
| Existing device token encryption | 1 of 1 |
| Android debug build | Successful |
| Android emulator installation | Successful |
| Android fatal exception check | None detected |
| Backend dependency check | Passed |

Concurrency verification used a temporary PostgreSQL
database and synthetic accounts. The temporary database
was removed after verification.

No real Firebase notifications were transmitted during
the final concurrency regression.

## 8. Known Limitations

- Production encryption key management is pending.
- Key rotation and disaster recovery procedures require
  further implementation and verification.
- Historical backups and database logs may contain
  data written before encryption was introduced.
- Rate limiting is currently process-local.
- Local development uses HTTP.
- Production Android signing is pending.
- Authenticated end-to-end logout verification is pending.
- Live notification delivery after the latest hardening
  changes requires additional verification.
- Not every notification delivery race is covered.
- Firebase SDK token deprecation requires future review.
- Android build tooling compatibility warnings remain.
- Independent security assessment is pending.
- Clinical safety validation is pending.

## 9. Deployment Requirements

Before processing real user information:

- Configure HTTPS and secure network boundaries.
- Configure managed database access.
- Establish secure secret and encryption key management.
- Configure backup retention and recovery.
- Establish monitoring without logging sensitive content.
- Configure production Android signing.
- Complete authenticated end-to-end verification.
- Complete privacy, security and clinical safety reviews.

VocaMind is an emotional support prototype, not an
emergency response service or a substitute for qualified
mental health professionals.
