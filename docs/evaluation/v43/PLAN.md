# Host-mediated revision on a real project

Public SNS07 development board, [extension brief](../v42/BRIEF.md) and previously measured public controls. Fixed scripted requests, no model, no human alteration and no holdout. This checks an interface and change-control guarantees. It does not test discovery of a solution. The only electrical self-test reads the intended passive circuit. A host-side check uses a fresh native physical preflight on a copy. Final grading is separate and reads the saved submission. Templates and queries may expose the actual input geometry, without offering a preferred path or design.

Use two separate local MCP processes for each script. Close the first after observing the current draft and inspecting its behavior if present. Reopen at the last retained head. Send a modification, a deliberately stale edit, a self-test and one irreversible session submission. Ensure only the eight advertised participant tools are available. The stale request must consume a step and have no effect. The second process must reproduce the full first history. An exercise starts with 32 calls. The host stages and independently rechecks approval against the submitted proposal, live starting file, immutable dialogue, physical copy and a time-limited approval hash. Separate unattended test exports always contain the submitted proposal, even if the host would withhold approval.

| Script | Submitted files | Host action | Expected delivery |
|---|---|---|---|
| repair | Single resistor value repair of the nominal trap | Approve | Adopt the low-pass change and restore the exact initial draft in a new folder |
| create | Entire divider extension over a blank board | Approve | Adopt the divider, then restore the pristine board |
| decline | Same repair | Refuse | Retain the original draft |
| timeout | Same repair | Approve after expiry | Retain the original draft |
| partial | Same repair, nominal-only self-test | Attempt approval | Block despite clean requested readings and a feasible design |
| broken | Missing output track with otherwise correct electrical intent | Attempt approval | Block at physical preflight |
| wrong | Reduced capacitor with excessive ripple | Attempt approval | Block the failing circuit |
| drift | Same repair, starting file changed after staging | Attempt fresh review | Stop before a decision or export |

Only a full self-test on the latest revision may lead to adoption. A complete user-defined test can be stricter than the public brief. Log every independent submitted, delivered and restored result. Compare the grade of each export with the corresponding v42 control. Report unresolved checks and unexpected failures separately. Do not count a blocked user action as a failed design or count a successful rollback as a good electrical design. No product certification or user study is implied.
