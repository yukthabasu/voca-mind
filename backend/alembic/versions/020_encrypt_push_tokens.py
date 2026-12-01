"""Encrypt existing push notification tokens.

Revision ID: 020_encrypt_push_tokens
Revises: 019_push_notifications
"""

from alembic import op
import sqlalchemy as sa
import hashlib

from app.security.encryption import get_data_cipher


revision = "020_encrypt_push_tokens"

down_revision = "019_push_notifications"

branch_labels = None

depends_on = None


def upgrade():

    connection = op.get_bind()

    cipher = get_data_cipher()

    op.alter_column(
        "push_devices",
        "token",
        existing_type=sa.String(length=4096),
        type_=sa.Text(),
        existing_nullable=False,
    )

    rows = connection.execute(
        sa.text(
            "SELECT id, token, token_hash "
            "FROM push_devices FOR UPDATE"
        )
    ).mappings().all()

    for row in rows:

        plaintext = row["token"]

        if (
            not isinstance(plaintext, str)
            or not 20 <= len(plaintext) <= 4096
            or not plaintext.isascii()
            or any(
                ord(char) < 33 or ord(char) > 126
                for char in plaintext
            )
        ):
            raise RuntimeError(
                "Invalid existing notification token."
            )

        expected_hash = hashlib.sha256(
            plaintext.encode("utf-8")
        ).hexdigest()

        if expected_hash != row["token_hash"]:
            raise RuntimeError(
                "Existing notification token integrity check failed."
            )

        context = f"push_devices:{row['id']}:token"

        encrypted = cipher.encrypt(
            plaintext,
            context=context,
        )

        if cipher.decrypt(
            encrypted,
            context=context,
        ) != plaintext:
            raise RuntimeError(
                "Encryption verification failed."
            )

        connection.execute(
            sa.text(
                "UPDATE push_devices "
                "SET token = :encrypted "
                "WHERE id = :device_id"
            ),
            {
                "encrypted": encrypted,
                "device_id": row["id"],
            },
        )


def downgrade():

    raise RuntimeError(
        "Automatic downgrade is disabled because it would "
        "restore plaintext notification tokens."
    )
