"""Extend privacy-preserving appointment notifications."""

from alembic import op


revision = "018_appointment_notifications"
down_revision = "017_appointments"
branch_labels = None
depends_on = None


OLD_EVENTS = (
    "support_requested",
    "assignment_proposed",
    "assignment_accepted",
    "assignment_revoked",
    "assignment_completed",
    "professional_message",
    "takeover_requested",
    "takeover_accepted",
    "takeover_cancelled",
    "takeover_ended",
)


NEW_EVENTS = (
    "appointment_requested",
    "appointment_confirmed",
    "appointment_rejected",
    "appointment_cancelled",
    "appointment_completed",
    "appointment_expired",
)


def upgrade():

    op.drop_constraint(
        "ck_notification_event_type",
        "notifications",
        type_="check",
    )

    op.create_check_constraint(
        "ck_notification_event_type",
        "notifications",
        "event_type IN ("
        + ", ".join(
            repr(event)
            for event in OLD_EVENTS + NEW_EVENTS
        )
        + ")",
    )


def downgrade():

    raise RuntimeError(
        "Automatic downgrade is disabled to preserve "
        "existing appointment notification records."
    )
