# MPL 2.0 full-profile v12 eligibility correction

The first pinned eligibility run on v11 found six affected claim checks, all
caused by source-citation modality mismatch on the required warranty disclaimer,
liability limit, and breach termination term dependencies. The exact v11-to-v12
manifest diff changes only those three dependency records: each citation modality
is `required`, matching its unchanged source claim. Claim bytes, source spans,
and the other 59 dependencies are unchanged.

The fast complete-profile preflight now checks source citation modality against
its claim before pinned eligibility. Fifty claims and their exact dependencies
from cohorts 1–4 retain their completed research, independent review, and
dispositions only after byte comparison. Cohort 5 receives fresh separate
research and independent review for all 12 claims, including the three corrected
dependencies and their derived mappings. Pinned eligibility and release selection
remain independent gates; this packet itself is not selected consumer knowledge.
