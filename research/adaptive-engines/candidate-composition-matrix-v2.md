# Candidate composition matrix for revised clauses

**Status:** research-only proposed assembly rules for `revised-clause-research-v2.md`, 2026-12-10. They are not selected SCES claims, production generator rules, or a finding that an assembled license works legally. The six v2 paragraph SHA-256 values in that packet are the exact candidate identities; changing any paragraph invalidates this mapping until re-reviewed. The v1 paragraphs remain preserved separately and may not be mixed into this v2 candidate without a new composition review.

| Clause | Requires | Proposed effect in this assembly | Conflict or boundary to test |
| --- | --- | --- | --- |
| C1 Covered material | Exact-version Application Notice and authorized rightsholder for each covered contribution | Defines Application Notice, Covered Material, Modification, and coverage limits for C2–C6 | Project notice beside third-party files does not license them; un-noticed later contributions do not acquire this grant; linked/aggregated material remains outside merely by proximity. |
| C2 Copyright permission | C1; authorized rights for every Grantor and contribution | Direct, scoped grant to every recipient; C3 is its only express distribution condition; C6 controls this draft's breach termination | No grant of another contributor's rights, no inferred patent/trademark rights, and no distributor sublicense of another Grantor's rights. Actual downstream permissions must resolve per Grantor. |
| C3 Notice preservation | C1 covered-material identity and C2 distribution permission; exact assembled license version | Sole enumerated recipient duty whose material breach can trigger C6; source and object have a notice-file route | Object-only package must carry complete license, applicable Application Notices, pertinent copyright notices, and changes. Source distribution additionally retains/marks in-file notices. Third-party duties remain separate. |
| C4 Warranty statement | C1 scope; C2 Grantor definition | Candidate disclaimer by each Grantor for that Grantor's Covered Material | Separate warranty/support/indemnity by any person remains that person's own undertaking. Consumer and mandatory-law effects unresolved. |
| C5 Liability statement | C1 and C2 actor/material scope; C4 separate-undertaking rule | Candidate exclusion for specified recipient claims and damages, with stated law/undertaking exceptions | It must not appear to erase another person's undertaking or liability nonexcludable by law. Theory, actor, and damage breadth require counsel review. |
| C6 Termination and cure | C2 direct grant; C3 as the only breach trigger; C4–C5 for survival | Delayed, Grantor-specific termination after actual notice receipt and 30 uncured days; written late reinstatement; compliant downstream direct grant survives | A notice by one Grantor cannot end another's grant. No notice or timely cure leaves this draft's grant uninterrupted, without erasing accrued remedies. Each later failure needs a new notice. Statutory/other-license rights are separate. |

## Candidate selection and ordering

1. The only proposed assembled legal text is **C1 → C2 → C3 → C4 → C5 → C6**, each at the exact v2 paragraph digest. C1 is a prerequisite of all other clauses. C2 and C3 are coupled: C2 makes permission subject to C3, while C6 names C3 as the only termination-triggering recipient duty. C4 and C5 share the same Grantor and Covered Material boundary; C6 states their survival.
2. A project-specific Application Notice must identify the final license name/version and covered components and must be issued by someone authorized for the rights at issue. If different contributors own different material, each needs its own authorized notice or a separately verified grant. A single project notice cannot establish rights to every file. The exact notice template and version semantics are an owner decision.
3. Candidate outputs may not claim SPDX or OSI status, legal effectiveness, blanket compatibility, or automatic rights clearance. Each output would need its own byte digest, source/notice provenance, reviewed claim-to-output mapping, and owner-authorized text-reuse scope.
4. Partial sets, reordering, duplicate clauses, mixing v1/v2, third-party license language, alternate termination models, or new conditions are **unreviewed combinations**. They require separate mapping and review rather than silent assembly. This matrix proposes no universal compatibility rule.

## Concrete adverse cases for review

| Case | Expected candidate reading to challenge | Missing evidence or decision |
| --- | --- |
| Source tree includes an unrelated third-party library under its own terms | C1 excludes it from Covered Material merely by location; its own terms remain. | Actual file provenance, authorization, third-party notices. |
| Contributor changes a covered file but does not apply a notice to their new expression | Original Grantor's rights continue only in original Covered Material; new expression lacks this candidate's contributor grant. | Contributor process and rights record; whether output must refuse assembly. |
| Recipient ships only binaries | C3 notice file carries full versioned license, applicable notices, and change list; C3 itself imposes no source delivery. | Packaging proof and counsel review of notice adequacy. |
| Recipient renames or deletes a covered file | C3's notice file identifies the changed, renamed, or removed original component. | Stable component naming and practical change-manifest format. |
| One Grantor notices a material C3 breach; recipient cures within 30 days of actual receipt | That Grantor's grant continues; accrued remedies are not erased. Other grants are unaffected. | Delivery/receipt evidence, cure criteria, remedies review. |
| Breach remains uncured; recipient cures after deadline | Affected Grantor's permission ends until that Grantor expressly reinstates in writing. | Whether this policy and reinstatement method meet owner intent and law. |
| Upstream recipient loses its grant after distributing a compliant copy | Compliant downstream recipient retains its direct grant from each applicable Grantor. | Exact downstream grant language and contribution/notice chain. |
| Distributor offers separate paid support or warranty | C4–C5 do not extinguish that person's own undertaking. | Actual terms, actor identity, and counsel review. |

Any contrary result in these cases requires a new paragraph revision, mapping revision, and independent challenge; it is not an exception silently added to this matrix.
