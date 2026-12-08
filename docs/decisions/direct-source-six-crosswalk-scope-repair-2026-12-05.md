# Six-source canonical scope repair — 2026-12-05

The six complete-source admissions have twelve independently reviewed claims. Their six canonical SPDX crosswalks initially carried only edition and upstream release fields, while their exact reviewed mapping claims also pinned the decision set, identifier, and source revision. The canonical scopes now bind to those reviewed claim scopes under the repository's `_revision_scope` rule.

This changes no claim, source, candidate disposition, or entity identity. It follows the same exact binding repair recorded for the predecessor 0.2.64 source branch and must pass the full pinned SCES builder and protected CI before integration.
