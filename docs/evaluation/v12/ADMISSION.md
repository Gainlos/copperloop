# Local PCB source audit · protocol 1

## Scope frozen before screening

Inspect the KiCad source tree at commit `693e94395bb7e21ebc2a32eac1618ed7e35ead67`, under `demos/`. The inventory contains 20 PCB files. All are public development inputs. No outcome from this pool is a held-out model score. Keep raw project assets and license files local. Publish no modified designs.

1. Enumerate every .kicad_pcb in lexical order. Record relative paths and SHA-256 of the board, its matching .kicad_pro and optional .kicad_dru. Require the matching project, reject symlinks and isolate each native run in a new directory. No writes to the source tree. Reject files larger than 32 MiB each as outside this pilot's resource limit.
2. Count project families by the first directory below the root. Exact PCB duplicates must never count as new independent projects. A matching family or content digest blocks any development/test split across the boundary. Detect reused geometry before claiming independent results.
3. Refill and save a working copy using KiCad 10.0.8. Keep design rules and record errors and opens separately. Keep unsupported inputs, tool errors, timeouts and warnings visible. Do not suppress violations to raise yield.
4. Flag compatibility with existing signal-repair tasks only on boards with no DRC errors or opens, exactly F.Cu and B.Cu, a connected back reference containing at least two contacts and an eligible front-layer signal. Current eligibility predicates are from v1 `evaluation.admission`. These are candidates only. Actual task admission requires independent native acceptance of a passing witness and rejection of the constructed starting state.
5. Never run a learned policy or rank projects by solver success to make the screening decision. Previously screened projects with missing provenance stay out of new capability claims. If all candidates fail a criterion, preserve the zero and explain what excluded them.
