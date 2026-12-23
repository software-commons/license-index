# Isolated queue verification

Record the pull request's base, head, test merge and tree before admission.
Check the source of every required result. Stop if the target changes.

After admission, inspect the live queue commit. Its parents must be the
recorded base and head, in that order. Require fresh CI and a separate
technical review on that commit. Compare the landed tree and parents
with the reviewed candidate. A successful trial grants no production
or publication authority.

A check from a different source cannot replace the required App decision.

Discard the prior decision whenever either candidate identity changes.
