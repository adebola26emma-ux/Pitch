"""Add optional album relationship to songs."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0002_add_song_album_id"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = inspect(op.get_bind())
    if "album_id" not in {column["name"] for column in inspector.get_columns("songs")}:
        with op.batch_alter_table("songs") as batch_op:
            batch_op.add_column(sa.Column("album_id", sa.Integer(), nullable=True))
            batch_op.create_foreign_key(
                "fk_songs_album_id_albums", "albums", ["album_id"], ["id"], ondelete="SET NULL"
            )

    index_names = {index["name"] for index in inspect(op.get_bind()).get_indexes("songs")}
    if "ix_songs_album_id" not in index_names:
        op.create_index("ix_songs_album_id", "songs", ["album_id"])


def downgrade() -> None:
    index_names = {index["name"] for index in inspect(op.get_bind()).get_indexes("songs")}
    if "ix_songs_album_id" in index_names:
        op.drop_index("ix_songs_album_id", table_name="songs")
    columns = {column["name"] for column in inspect(op.get_bind()).get_columns("songs")}
    if "album_id" in columns:
        op.drop_column("songs", "album_id")