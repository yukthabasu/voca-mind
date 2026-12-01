"""Encrypt private conversation and memory content."""

from alembic import op
import sqlalchemy as sa

from app.security.encryption import get_data_cipher


revision = "021_encrypt_private_content"

down_revision = "020_encrypt_push_tokens"

branch_labels = None

depends_on = None


TARGETS = (
    ("messages", None, False),
    ("professional_messages", 5000, True),
    ("client_memories", 1000, True),
)


CONSTRAINTS = (
    (
        "professional_messages",
        "ck_professional_message_content",
    ),
    (
        "client_memories",
        "ck_client_memory_content_length",
    ),
)


def upgrade():

    connection = op.get_bind()

    cipher = get_data_cipher()

    for table, name in CONSTRAINTS:

        op.drop_constraint(
            name,
            table,
            type_="check",
        )

    for table, maximum, nonempty in TARGETS:

        connection.execute(
            sa.text(
                f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"
            )
        )

        rows = connection.execute(
            sa.text(
                f"SELECT id, content FROM {table} FOR UPDATE"
            )
        ).mappings().all()

        for row in rows:

            plaintext = row["content"]

            if not isinstance(plaintext, str):

                raise RuntimeError(
                    "Invalid existing content type."
                )

            if nonempty and not plaintext.strip():

                raise RuntimeError(
                    "Invalid existing empty content."
                )

            if maximum is not None and len(plaintext) > maximum:

                raise RuntimeError(
                    "Existing content exceeds permitted length."
                )

            context = f"{table}:{row['id']}:content"

            encrypted = cipher.encrypt(
                plaintext,
                context=context,
            )

            recovered = cipher.decrypt(
                encrypted,
                context=context,
            )

            if recovered != plaintext:

                raise RuntimeError(
                    "Content encryption verification failed."
                )

            connection.execute(
                sa.text(
                    f"UPDATE {table} "
                    "SET content = :encrypted "
                    "WHERE id = :id"
                ),
                {
                    "encrypted": encrypted,
                    "id": row["id"],
                },
            )

    for table, name in CONSTRAINTS:

        op.create_check_constraint(
            name,
            table,
            "length(content) >= 49 AND "
            "substr(content, 1, 9) = 'vmenc:v1:'",
        )


def downgrade():

    raise RuntimeError(
        "Automatic downgrade disabled to prevent "
        "restoration of private plaintext content."
    )
