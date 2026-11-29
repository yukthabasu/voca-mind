# VocaMind Appointment Scheduling

## Overview

VocaMind supports consent-based appointment scheduling
between clients and platform-verified mental health
professionals with active professional assignments.

## Professional capabilities

- Publish 30-minute availability slots.
- Withdraw unreserved availability.
- View appointment requests and history.
- Confirm or reject appointment requests.
- Cancel open appointments.
- Mark confirmed appointments completed after their end time.

## Client capabilities

- View availability of assigned professionals.
- Filter available appointments by date.
- Request appointments with explicit consent.
- View upcoming appointments and appointment history.
- Cancel open appointments.
- Access existing professional messaging.

## Scheduling rules

- Availability is stored in UTC.
- The mobile interface displays local time.
- Slots are aligned to 30-minute intervals.
- Availability can be published up to 90 days ahead.
- Booking requires an active, consented assignment.
- Professionals must be active and verified.
- Requested and confirmed appointments reserve their slots.
- PostgreSQL partial unique indexes prevent duplicate
  open bookings.

## Appointment states

- requested
- confirmed
- rejected
- cancelled
- completed
- expired

## Automatic expiration

The backend runs an expiration worker every 60 seconds.

Unconfirmed requests whose start time has passed
are marked expired.

Each cycle processes up to 100 appointments.

Concurrent workers use PostgreSQL row locking and
SKIP LOCKED to avoid duplicate processing.

Expiration and notification creation occur within
the same database transaction.

Confirmed appointments are not automatically marked
completed because elapsed time does not establish
that a consultation occurred.

## Assignment and professional lifecycle

Assignment revocation and completion cancel associated
open appointments.

Professional suspension cancels open appointments
and withdraws available slots.

Historical appointment records are retained.

## Privacy

- Appointment access is restricted to authorized participants.
- Booking requires explicit consent.
- Appointment notifications contain event identifiers
  rather than conversation content.
- Guardian accounts cannot access professional appointments.
- API responses use private no-store caching policies.
- Appointment records do not contain AI conversation transcripts.

## Consultation mode

The current implementation supports scheduled messaging.

Video consultations are not implemented.

Professional messaging remains governed by active
assignment authorization and is not restricted to
appointment time windows.

Appointments are not emergency services and do not
guarantee immediate professional availability.

## Database migrations

- 017_appointments
- 018_appointment_notifications

## API endpoints

POST /api/v1/appointments/availability
GET /api/v1/appointments/availability/doctor
GET /api/v1/appointments/availability/client/{assignment_id}
DELETE /api/v1/appointments/availability/{slot_id}
POST /api/v1/appointments/book
GET /api/v1/appointments/client
GET /api/v1/appointments/doctor
POST /api/v1/appointments/{appointment_id}/doctor/{action}
POST /api/v1/appointments/{appointment_id}/client/{action}

## Verification

Development checkpoint:

- 712 backend regression tests passed.
- 86 appointment-specific backend tests passed.
- 57 Flutter tests passed.
- 15 PostgreSQL integration scenarios passed.
- 10 repeated concurrent booking stress iterations passed.
- Additional lifecycle scenarios repeated successfully.
- No duplicate open appointments detected.
- No invalid open appointments detected.
- No duplicate appointment notifications detected.
- All nine live appointment endpoints registered.
- All nine live endpoints reject unauthenticated access.
- Flutter static analysis passed.
- Android debug APK built and installed successfully.
- Backend expiration worker started successfully.

## PostgreSQL integration tests

The following scripts use the isolated database
voca_mind_appointment_test:

    scripts/test_appointment_concurrency.py
    scripts/test_appointment_lifecycle.py

Run from the backend directory:

    PYTHONPATH="$PWD" python scripts/test_appointment_concurrency.py
    PYTHONPATH="$PWD" python scripts/test_appointment_lifecycle.py

The scripts retain synthetic test records for inspection.
Use a dedicated disposable test database.

## Remaining limitations

- Authenticated Firebase-to-Flutter booking requires
  end-to-end verification.
- Concurrency tests cover selected scenarios rather
  than every possible transaction interleaving.
- Push notifications are not implemented at this checkpoint.
- Appointment rescheduling requires cancellation and rebooking.
- Video consultation integration is pending.
- Production deployment, monitoring, security review,
  retention policies and clinical validation remain pending.

This implementation is a development prototype and
is not approved for real-world clinical use.
