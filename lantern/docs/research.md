# Research questions and scope

Working research plan, summarized on 10 December 2026 from project notes dated 3–6 December 2026. These questions describe proposed experiments, not demonstrated improvements.

**Main question:** Can normal-only machine learning help distinguish Wi-Fi attacks from legitimate network changes under incomplete observation, while reducing false alarms?

## Proposed comparisons

| Question | Comparison |
| --- | --- |
| Does ML add value? | Rules and one compact anomaly detector on the same independent sessions |
| Does diverse normal behavior reduce false alarms? | Training on stable operation versus verified normal load changes and reconnections, at comparable recall |
| How do observation gaps affect conclusions? | Fixed-channel and hopping observations with documented listening intervals |
| When should the system decline a conclusion? | Decisions with and without an insufficient-evidence policy; report errors, abstentions, and missed episodes |
| Are explanations useful and faithful? | Trace indicators to frames and check whether feature explanations reflect model behavior |

The final experiment set depends on suitable data and course requirements. Negative results are valid outcomes.

## Threat scenarios and legitimate controls

| Candidate threat | Legitimate comparison | Current scope |
| --- | --- | --- |
| Deauthentication/disassociation abuse | Ordinary disconnects, reconnections, or authentication failures | Existing offline baseline; attack accuracy unmeasured |
| Evil Twin / rogue AP | Authorized AP replacement, roaming, or repeated SSIDs | Research target; suitable observations and labels required |
| Beacon flooding | Dense environments with many legitimate APs | Possible extension |

Evil Twin evaluation requires observing both relevant APs and their management metadata. A capture filter restricted to one BSSID may hide the second AP.

## Boundaries

The system studies network behavior using metadata, without decrypting user communications or automatically blocking devices. Radio observations, sensor software, stored evidence, model outputs, and human decisions have separate trust boundaries. A familiar BSSID alone does not establish trust.

Multi-sensor analysis, advanced ensembles, and additional hardware investigations remain future work. The initial goal is a reproducible, limited study with explicit failures and observation limits.
