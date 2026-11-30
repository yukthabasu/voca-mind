# VocaMind Push Notifications

## Architecture

FastAPI -> PostgreSQL notification outbox ->
Background delivery worker -> Firebase Cloud Messaging ->
Android device.

## Implemented Features

- Explicit account-wide notification consent.
- Android notification permission handling.
- Authenticated device registration.
- Multiple registered devices per eligible account.
- Device removal and consent version rotation.
- Automatic Firebase token refresh.
- Centralized logout and device cleanup.
- Generic privacy-preserving notification payloads.
- Persistent delivery outbox.
- Automatic background processing.
- Bounded retry attempts and delivery expiration.
- Invalid token removal.
- Concurrent worker claim protection.

## Notification Content

Title: VocaMind

Body: You have a new update. Open the app to view it.

Push messages do not include conversation content,
clinical details or wellbeing information.

## Database

Migration: 019_push_notifications

Tables:
- push_preferences
- push_devices
- push_deliveries

## Verification

Verified on November 30, 2026:

- 772 backend regression tests passed.
- 83 Flutter tests passed.
- 60 push-specific backend tests passed.
- 18 PostgreSQL push concurrency checks passed.
- Flutter static analysis reported zero issues.
- Firebase credential validation passed.
- Firebase dry-run token validation passed.
- Live Firebase delivery succeeded on the first attempt.
- Android notification receipt visually confirmed.
- Synthetic notification database record cleaned up.

Push-specific tests are included in backend totals.

## Supported Platform

Android development emulator verified.

iOS delivery has not been verified.

## Known Limitations

- Foreground notification behavior requires verification.
- Offline logout cleanup requires further hardening.
- Account-switch race conditions require further testing.
- In-flight Firebase messages cannot reliably be recalled.
- Delivery is not guaranteed or exactly once.
- Firebase token interfaces currently use deprecated APIs.
- Device tokens require additional storage protection.
- Production notification branding remains pending.
- Clinical and production security reviews remain pending.

## Safety

Push notifications are optional and must never be relied
upon for emergencies or immediate professional intervention.

This implementation is a development prototype and is
not approved for clinical or production use.
