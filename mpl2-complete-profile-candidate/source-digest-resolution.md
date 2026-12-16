# MPL 2.0 source digest correction

The initial `mpl2-full-profile-research-brief.md` accidentally omitted one
`3` from the SHA-256 string. It named the correct file and byte length but
printed `3f3d9e0024b1921b067d6f7f88deb4a60cbe7a78e76c64e3f1d7fcb779b9d04`.

The `Invoke-WebRequest` acquisition of Mozilla's official publisher URL
completed into `mpl-2.0-mozilla-publisher.txt` on 2026-12-16. The file is
16,726 bytes. Both PowerShell `Get-FileHash -Algorithm SHA256` and Python
`hashlib.sha256` independently compute
`3f3d9e0024b1921b067d6f7f88deb4a60cbe7a78e76c64e3f1d7fc3b779b9d04`.
The same exact digest occurs in historical local selected research records.
The research matrix and handoff preserve the original transcription error
as observed; this note resolves it without representing the research
execution as an independent acquisition.

The attribute catalog used by that execution has SHA-256
`c87a2fbcd2bd037816ce6e9bb0ffb18a8a88cbfb1f795d42bcf7b7ea744c4bf2`.
The retained `isc-independent-inputs-v5/licensing/attributes/v1.json` and
the linked License Index worktree's `licensing/attributes/v1.json` have that
same digest. The 33-cell matrix therefore used the intended exact catalog.
