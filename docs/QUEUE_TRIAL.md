# Isolated queue verification

Record the pull request's base, head, test merge and tree before admission.
Check the source of every required result. Stop if the target changes.

After admission, inspect the live queue commit. Its parents must be the
recorded base and head, in that order. Require fresh CI and a separate
technical review on that commit. Compare the landed tree and parents
with the reviewed candidate. A successful trial grants no production
or publication authority.

For a change to the reviewer's patch size limit, record the digest of the
complete patch in both reviews. Verify that a patch exactly at the limit
is accepted and that one extra byte stops capture. This small trial checks
delivery and enforcement. Measure capacity on the full integration input
separately, including the historical coverage archive and selected claims.

## Incident wrapper qualification

This isolated change exercises admission and final queue review for the PR 159 incident wrapper. A successful trial grants no production or publication authority.
