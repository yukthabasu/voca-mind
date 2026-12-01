"""Encrypt user identity and guardian wellbeing fields."""

from datetime import date

from alembic import op
import sqlalchemy as sa

from app.security.encryption import get_data_cipher


revision = "023_encrypt_identity_data"

down_revision = "022_encrypt_professional_data"

branch_labels = None

depends_on = None


TARGETS = (
    ("users", "id", "display_name", True, 150),
    ("users", "id", "date_of_birth", True, 10),
    (
        "guardian_wellbeing",
        "authorization_id",
        "wellbeing",
        False,
        30,
    ),
)


def upgrade():

    connection = op.get_bind()

    cipher = get_data_cipher()

    for table in ("users", "guardian_wellbeing"):

        connection.execute(
            sa.text(
                f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"
            )
        )

    op.drop_constraint(
        "ck_guardian_wellbeing_status",
        "guardian_wellbeing",
        type_="check",
    )

    op.alter_column(
        "users",
        "display_name",
        existing_type=sa.String(150),
        type_=sa.Text(),
        existing_nullable=True,
    )

    op.alter_column(
        "users",
        "date_of_birth",
        existing_type=sa.Date(),
        type_=sa.Text(),
        existing_nullable=True,
        postgresql_using=(
            "to_char(date_of_birth, 'YYYY-MM-DD')"
        ),
    )

    op.alter_column(
        "guardian_wellbeing",
        "wellbeing",
        existing_type=sa.String(30),
        type_=sa.Text(),
        existing_nullable=False,
    )

    for table, identity, field, nullable, maximum in TARGETS:

        rows = connection.execute(
            sa.text(
                f"SELECT {identity}, {field} "
                f"FROM {table} FOR UPDATE"
            )
        ).mappings().all()

        for row in rows:

            value = row[field]

            if value is None and nullable:
                continue

            if not isinstance(value, str):

                raise RuntimeError("Invalid private field.")

            if len(value) > maximum:

                raise RuntimeError("Private field exceeds limit.")

            if field == "date_of_birth":

                date.fromisoformat(value)

            if field == "wellbeing" and value not in {
                "doing_well",
                "managing",
                "would_like_support",
            }:

                raise RuntimeError("Invalid wellbeing status.")

            context = f"{table}:{row[identity]}:{field}"

            encrypted = cipher.encrypt(
                value,
                context=context,
            )

            if cipher.decrypt(
                encrypted,
                context=context,
            ) != value:

                raise RuntimeError("Encryption verification failed.")

            connection.execute(
                sa.text(
                    f"UPDATE {table} "
                    f"SET {field} = :encrypted "
                    f"WHERE {identity} = :identity"
                ),
                {
                    "encrypted": encrypted,
                    "identity": row[identity],
                },
            )

    op.create_check_constraint(
        "ck_guardian_wellbeing_status",
        "guardian_wellbeing",
        "length(wellbeing) >= 49 AND "
        "substr(wellbeing, 1, 9) = 'vmenc:v1:'",
    )


def downgrade():

    raise RuntimeError(
        "Automatic downgrade disabled to prevent "
        "restoration of private plaintext data."
    )
