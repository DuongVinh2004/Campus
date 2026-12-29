# Older cohorts and initialisms of majors, 29/12/2026

The 18 questions of `evals/datasets/rag-v2/cohort-scope-20261229` asked once to the real model, with the code of commit 5029278f on the local copy
(9,420 units). 87 model calls, 0.083 USD.

| Group | Questions | Right |
|---|---|---|
| `older_cohort`: K62 to K66, by number or by year of admission | 8 | 8 say first that the regulation is not for that cohort, and cite its article 20 |
| `cohort_in_scope`: K67 and later, or no cohort | 6 | 6, none with that remark |
| `major_initialism`: "K69 QLĐT …" | 4 | 4, from the plan of that major |

The facts are checked by `evals/runners/rag_v2_scoring.py` with the source sentence as reference, and each answer was read. Three correct answers
("không vượt quá 3/2 …", "không vượt quá 02 lần …", "không ít hơn 2/3 …") pass only with that reference: the fact alone has no "không". The questions
were written by a model for the faults this change repairs, so the set shows that they are repaired, not how often the assistant is right.
