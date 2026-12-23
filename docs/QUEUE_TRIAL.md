# Isolated queue verification

Record the pull request's base, head, test merge and tree before admission.
Check the source of every required result. Stop if the target changes.

After admission, inspect the live queue commit. Its parents must be the
recorded base and head, in that order. Require fresh CI and a separate
technical review on that commit. Compare the landed tree and parents
with the reviewed candidate. A successful trial grants no production
or publication authority.

A user can report a separate independent review under the trial context.
Check the reporting App ID before relying on a result. A user status cannot
serve as the required GitHub App decision, even when the names match.
