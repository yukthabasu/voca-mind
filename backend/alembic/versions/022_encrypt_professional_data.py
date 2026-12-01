"""Encrypt professional credentials and verification reasons."""

from alembic import op
import sqlalchemy as sa

from app.security.encryption import get_data_cipher


revision = "022_encrypt_professional_data"

down_revision = "021_encrypt_private_content"

branch_labels = None

depends_on = None


TARGETS = (
    ("doctor_reviews", "reason", None),
    ("doctor_applications", "registration_number", 100),
    ("doctor_applications", "licensing_authority", 150),
    ("doctor_applications", "specialization", 150),
)


def upgrade():

    connection = op.get_bind()

    cipher = get_data_cipher()

    for table in ("doctor_reviews", "doctor_applications"):

        connection.execute(
            sa.text(
                f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"
            )
        )

    for table, field, maximum in TARGETS:

        if maximum is not None:

            op.alter_column(
                table,
                field,
                existing_type=sa.String(length=maximum),
                type_=sa.Text(),
                existing_nullable=False,
            )

        rows = connection.execute(
            sa.text(
                f"SELECT id, {field} FROM {table} FOR UPDATE"
            )
        ).mappings().all()

        for row in rows:

            plaintext = row[field]

            if not isinstance(plaintext, str):

                raise RuntimeError(
                    "Invalid existing professional field."
                )

            if maximum is not None and len(plaintext) > maximum:

                raise RuntimeError(
                    "Existing professional field exceeds limit."
                )

            context = f"{table}:{row['id']}:{field}"

            encrypted = cipher.encrypt(
                plaintext,
                context=context,
            )

            if cipher.decrypt(
                encrypted,
                context=context,
            ) != plaintext:

                raise RuntimeError(
                    "Professional field verification failed."
                )

            connection.execute(
                sa.text(
                    f"UPDATE {table} "
                    f"SET {field} = :encrypted "
                    "WHERE id = :id"
                ),
                {
                    "encrypted": encrypted,
                    "id": row["id"],
                },
            )


def downgrade():

    raise RuntimeError(
        "Automatic downgrade disabled to prevent "
        "restoration of professional plaintext data."
    )
