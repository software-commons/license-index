# Prepublication research receipt correction

The first v23 research trace at commit `d57d80ea5` preserved six genuine
Git-object inspection events, but its JSONL rows also carried `bytes` and
`method` fields and subsecond timestamps. The 27 SCES research verifications
carried only the protocol's safe receipt fields and second-precision timestamps.
The pinned validator requires each receipt to equal its trace event exactly,
so all 70 research acquisition bindings failed `trace-receipt`.

The original trace is retained byte-for-byte as `source-inspections-original.jsonl`
(SHA-256 `c8a45d6537b9dff8b274ef19bfbc0fc43996ed26fae1556183abf6e2ee90b1b3`).
The active `source-inspections.jsonl` is the same six events projected to the
safe fields and the already recorded second precision (SHA-256
`603c772c79a337633bd1271dd4d7bbbc5a9ee916f199f635559086634abd556d`).
The 27 prepublication research verification records now bind that digest.
Their claim hashes, capture IDs, source refs, locators, source digests, findings,
and review records are unchanged. The research packet records both hashes.

The focused full-registry receipt and chronology preflight now reports zero
failures. This correction does not select any v23 claim, resolve the three
reuse prerequisites, qualify a production catalog, or publish a release.
