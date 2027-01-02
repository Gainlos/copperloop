# How much does an electrical diagnostic change a one-edit repair?

Public development experiment on the SNS07 extension, after an exploratory enumeration with the same self-test and component catalogue. The previous exploration identified many impossible one-step repairs and nominal-only false confidence. This study fixes the sampling and decision procedures before drawing the native audit sample. Neither the public task nor the population is blind. No model calls. No participant receives native grades during editing.

## Initial drafts

Use the accepted [single-pole and divider layouts](../v42/README.md) as fixed mechanical inputs. Assign every allowed upper resistor and capacitor value, and for the divider every allowed lower resistor. Vary only the passive values. This gives 238 single-pole and 4,046 divider starts. These are parameter combinations on one board. They are not separate product tasks. The uniform grid has no claim to represent real traffic.

## Intervention and endpoints

Keep the original, always take the nearest adjacent value by multiplicative distance, or take the nearest only after a nominal or full failure. Compare to a one-step diagnostic edit after the nominal self-test, the full self-test excluding short gates, or the full self-test. The nominal condition uses a 100 Ω driver, 1 MΩ load and nominal parts. Diagnostic rules see only the requested observations. They prioritize excess short current, loss of CTRL gain under a short, normal CTRL gain, low MON gain, excessive settling time and ripple in that order. Each policy may change at most one value by one adjacent catalogue step. The policy cannot preview a replacement or use an oracle. With no applicable diagnostic, an unresolved reading or a catalogue boundary it retains the draft. One final submission per arm.

Retain the full population, including unchanged, impossible and harmful cases. On the full grid evaluate the chosen outputs with the same public analytical self-test. Report detections, repairs of failing starts, damage to passing starts, net gain and the reachable denominator. Distinguish the effects of seeing a failure from choosing a useful action. None of these self-test counts is an independent grade.

## Independent audit

Classify starters using the public full test and all directly adjacent assignments. Separate passing, one-step repairable and beyond-one-step starts. Split the repairable group into nominal misses, visible short-gate failures and other failures. Split beyond-one-step failures by whether the short gates fail. Keep the two topologies separate. In each of the twelve strata take the first two starts after sorting SHA-256 of the fixed v42 protocol digest, a slash and the catalogue key. No policy results enter selection. Publish the size of each stratum. The diagnostic sample deliberately overrepresents rare failures. Report it separately without extrapolating its pass rate.

Commit all seven arms and their proposed file fingerprints before any native run. For each distinct delivery, independently regenerate the editable project, check and save it under KiCad 10.0.8 and measure it under ngspice 44.2 in an offline worker. Equal byte identities may share one measurement within each batch. Generate two fresh batches, resolve no disputed outcome by picking the better run. Preserve measured failures, missing metrics, unmeasurable projects, disagreement and the complete mapping between assignments and native evidence. Report paired changes, solver cost in components and self-test conditions, and disagreements between analytical and native decisions. No p-values or model-performance claims follow from this deliberately structured sample.
