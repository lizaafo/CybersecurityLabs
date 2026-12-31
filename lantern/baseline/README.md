# Lantern · Offline baseline

[Run the example](../M3_BASELINE.md) · [Example capture](fixtures/mixed_subtypes.pcap) · [Expected output](../M3_SAMPLE_OUTPUT.json) · [Project](../README.md)

Start with [the replay pipeline](backend/offline_deauth.py). It reads a saved capture in order and processes deauthentication and disassociation separately. The [series detector](backend/modules.py) flags regular sequences. The [evidence store](backend/deauth_store.py) links each indicator to its frames for inspection in the [local viewer](backend/local_viewer.py).

Use Python 3.13 as a regular user. The [offline tests](offline_tests/) use [generated captures](fixtures/). Their manifests record the origin and SHA-256 of each input. The [import check](safety_checks/check_import.py) verifies the approved files and capture hashes. Keep local databases, recordings and completed session logs outside the repository.

## Origin

The offline implementation comes from Lantern revision `cd49c97`, based on [Benzine12/PI-IDS](https://github.com/benzine12/PI-IDS/tree/f6a62f07bbd71664a980cb6365e0e5d85c5bb766) under the [MIT license](LICENSE). The [24 December archive](../Lantern_M3_Baseline.zip) preserves the original release. The repository keeps the milestone documents and sample output [one level up](../) so there is one current copy.
