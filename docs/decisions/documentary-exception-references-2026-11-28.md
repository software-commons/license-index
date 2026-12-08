# Reference classifications for two linking exception specimens

The License Index assigns the active documentary lifecycle to the bounded references below.
The classification governs lookup of those exact references in the Index.
SPDX identifiers record documentary associations in the pinned SPDX 3.29.0 release.

## Reference classifications

| Subject ID | Index reference name | Index edition | Reference revision | Index state | SPDX identifier |
| --- | --- | --- | --- | --- | --- |
| `b7052e4658284b6d83ecd033f4dc460b` | Erlang/OTP linking exception in Osmocom osmo_ss7 | `erlang-otp-linking-exception-documentary-notice` | `sha256:8998794d10f8f78ef015f908b51df171bed2ecc3292dd69705f44bded40c3a46` | `active` | `erlang-otp-linking-exception` |
| `6530311667ed4ff783130894b66e6127` | GNU JavaMail 1.1.2 linking exception | `gnu-javamail-exception-documentary-notice` | `sha256:9b33adba3ccbbd6c76025fee1a1d44687277178dd964e8ba9eb9172af39bab44` | `active` | `gnu-javamail-exception` |

## Exact source references

- Erlang/OTP linking exception in Osmocom osmo_ss7. The reference covers the exact osmo_ss7 notice at the cited commit. Other implementations have their own evidence. [Exact reference](https://gerrit.osmocom.org/projects/erlang%2Fosmo_ss7/commits/2286c1b8738d715950026650bf53f19a69d6ed0e/files/src%2Fss7_links.erl/content)
- GNU JavaMail 1.1.2 linking exception. The reference covers Application.java and ReadOnlyMessage.java. Their separate disclaimer references differ. [Exact reference](https://sources.debian.org/data/main/libg/libgnumail-java/1.1.2-10/source/gnu/mail/handler/Application.java)

## Base license references

- The pinned osmo_ss7 ss7_links.erl header names GNU AGPL version 3 or any later version and identifies the Erlang/OTP notice as additional permission under version 3 section 7. The base edge identifies AGPL version 3 for the sampled file. The file separately grants the later-version election.
- The Application.java and ReadOnlyMessage.java headers pair the GNU JavaMail linking exception with a GNU GPL version 2 or later grant. Application.java separately refers to the Lesser GPL in its disclaimer, and ReadOnlyMessage.java refers to the GPL in that disclaimer. The base edge identifies GPL version 2 in both sampled headers. The files separately grant the later-version election.
