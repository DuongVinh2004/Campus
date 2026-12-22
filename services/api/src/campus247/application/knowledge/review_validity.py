"""Who may stand behind an approval: the one rule every release, edition and serving gate shares.

An approval counts when its reviewer is not the author, or when the server recorded it as a self-approval. review()
writes that mark in the same transaction as the review, only while no other active account could approve, and binds it to
the reviewer and to both content hashes. It is the decision at review time that counts: a second approver appearing later
does not undo it, and a self-review without the mark stays refused.
"""

# For a query that reads knowledge_review as rv and knowledge_ingest_version as x. The subquery does not depend on the
# outer row, so PostgreSQL reads the audit rows at most once per query, and only when an author did review themself.
VALID_REVIEWER_SQL = """(rv.reviewer_id<>x.created_by
        OR (rv.version_id,rv.reviewer_id,rv.verdict,rv.rendition_sha256::text,rv.metadata_sha256::text,'true') IN (
            SELECT mark.resource_id,mark.actor_id,mark.metadata_safe::jsonb->>'verdict',
                mark.metadata_safe::jsonb->>'rendition_sha256',mark.metadata_safe::jsonb->>'metadata_sha256',
                mark.metadata_safe::jsonb->>'self_approval'
            FROM audit_event mark WHERE mark.resource_type='knowledge_platform' AND mark.action_code='knowledge.review'))"""
