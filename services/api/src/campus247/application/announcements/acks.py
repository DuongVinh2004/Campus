"""When a delivery counts as acknowledged: the person confirmed after the last important change of the text.

An acknowledgement says "I have read this". A later important edit changes what was read, so the earlier one no longer
answers for it. Every list, count and reminder reads this one rule; `d` is the delivery row in the query that uses it.
"""
LATEST_MATERIAL = ("COALESCE((SELECT MAX(m.revision) FROM ann_revisions m WHERE m.announcement_id=d.announcement_id "
                   "AND m.material=1), 0)")
ACKED = f"(d.acked_at IS NOT NULL AND COALESCE(d.acked_revision, 0) >= {LATEST_MATERIAL})"
