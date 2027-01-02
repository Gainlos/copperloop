# Rechecking literal slashes in net names

Nine passive references on three stock demo boards have different PCB and XML text at corresponding pins while KiCad reports no parity violations. The observed PCB representation includes `{slash}` where XML exports a literal slash. Preserve the exact-match cohort in [paired-stock.json](paired-stock.json). This revised protocol is exploratory development work informed by those failures.

Only reconcile that specific escape, in the PCB-to-XML direction. Require a unique translated name, no competing alias in either source, at least two distinct reference/pin pairs, equal full terminal sets and no pin shared between competing nets. Continue to require matching part values, the original DRC and ERC gates and no KiCad schematic-parity issues. Record every accepted alias and its terminal count. Leave other punctuation alone. Count duplicate families across source and shipped designs once.
