"""Lecture assistant: the daily question count of each student and, per version, how many questions touched each page.

Same storage shape as the other learning collections (tenant_id, record_key, payload jsonb), so
`PostgresLearningRepository` reads and writes them like the SQLite state (`application/learning/study_assistant.py`).
Neither table holds a question, an answer or a student name:
  - study_usage: one row per student (record_key = subject id), overwritten each day: {student_id, day, count};
  - study_insights: one row per version: per page the number of questions, how many were not answered from the
    material, and keyed hashes (HMAC) of the students who asked, so the lecturer sees a page only when >= 3 asked.
The material switch (decision Q10) lives in the existing learning.materials payload; nothing existing is altered.
Additive only: two new learning.* tables, one function and triggers.
"""
from alembic import op

revision = "0034"
down_revision = "0033"
branch_labels = depends_on = None

STUDY_TABLES = ("study_usage", "study_insights")


def upgrade():
    op.execute("""CREATE TABLE learning.study_usage (
        tenant_id text NOT NULL REFERENCES learning.tenant_state(tenant_id),
        record_key text NOT NULL CHECK(length(record_key) BETWEEN 1 AND 512),
        payload jsonb NOT NULL CHECK(jsonb_typeof(payload) = 'object'),
        PRIMARY KEY (tenant_id, record_key),
        CHECK (record_key = payload->>'student_id'),
        CHECK (COALESCE(payload->>'day' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$', false)),
        CHECK (jsonb_typeof(payload->'count') = 'number' AND (payload->>'count')::numeric BETWEEN 0 AND 100000),
        CHECK (NOT payload ? 'question' AND NOT payload ? 'answer')
    )""")
    op.execute("""CREATE TABLE learning.study_insights (
        tenant_id text NOT NULL REFERENCES learning.tenant_state(tenant_id),
        record_key text NOT NULL CHECK(length(record_key) BETWEEN 1 AND 512),
        payload jsonb NOT NULL CHECK(jsonb_typeof(payload) = 'object'),
        offering_id text GENERATED ALWAYS AS (payload->>'offering_id') STORED NOT NULL,
        PRIMARY KEY (tenant_id, record_key),
        CHECK (record_key = payload->>'version_id'),
        CHECK (jsonb_typeof(payload->'pages') = 'object'),
        CHECK (NOT payload ? 'question' AND NOT payload ? 'answer'),
        CONSTRAINT fk_learning_study_insights_version FOREIGN KEY (tenant_id, record_key)
            REFERENCES learning.versions(tenant_id, record_key) DEFERRABLE INITIALLY DEFERRED
    )""")
    op.execute("CREATE INDEX ix_learning_study_insights_offering ON learning.study_insights(tenant_id, offering_id)")
    op.execute("""CREATE FUNCTION learning.preserve_study_record() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_TABLE_NAME = 'study_usage' THEN
                IF OLD.payload->>'student_id' IS DISTINCT FROM NEW.payload->>'student_id'
                THEN RAISE EXCEPTION 'a usage row keeps its student'; END IF;
            END IF;
            IF TG_TABLE_NAME = 'study_insights' THEN
                IF OLD.payload->>'version_id' IS DISTINCT FROM NEW.payload->>'version_id'
                   OR OLD.payload->>'offering_id' IS DISTINCT FROM NEW.payload->>'offering_id'
                THEN RAISE EXCEPTION 'page statistics keep their version and class'; END IF;
            END IF;
            RETURN NEW;
        END $$""")
    for table in STUDY_TABLES:
        op.execute(f"""CREATE TRIGGER learning_{table}_guarded BEFORE UPDATE ON learning.{table}
            FOR EACH ROW EXECUTE FUNCTION learning.preserve_study_record()""")
        op.execute(f"""CREATE TRIGGER learning_{table}_retained BEFORE DELETE ON learning.{table}
            FOR EACH ROW EXECUTE FUNCTION learning.prevent_record_removal()""")


def downgrade():
    raise RuntimeError("Lecture assistant counts are retained; migration is forward-only")
