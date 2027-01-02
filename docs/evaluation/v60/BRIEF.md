# Review one two-input monitor on a live tool session

The [public circuit brief](../v58/BRIEF.md) defines the carrier and fixtures. Call monitor_brief first to obtain the order, component grid, draft, loads, remaining allowances, immutable file identities and current head. Gaps and all voltages are fractions of the supply. Resistances are in kΩ, capacitances in pF, currents in µA and time in µs. The old input pins and terminal order are protected. The host draws the selected parts and routing. The caller cannot choose filenames, invoke the verifier or grant release approval.

For every stateful call, use a unique 1–32 character request_id made from letters, digits, hyphens or underscores. Supply the head returned by the latest accepted operation. Identical retries return the original receipt without another charge in the same process. Reuse with different arguments is rejected. A past response describes that past revision only.

* monitor_measure tests one assembly at either nominal midpoint values or all 2,048 interval endpoints. Estimates cover the seven electrical limits and submitted thresholds. The tool does not inspect copper, invoke KiCad or grant continuous certification.
* monitor_revise takes the shape (shunt or isolated), three ordered resistors_k, capacitor_pf, positions for all required assemblies and three fixed thresholds. Select values from the published discrete grid. The new revision invalidates all old tests even when only one site changes.
* monitor_finish submits the exact measured draft for separate review, or refers it without delivery. A submission requires at least one current test of each assembly. Recorded warnings stay visible. Submission has no authority to approve a design.

The service allows 12 distinct calls, four estimates, one revision and one terminal action. It refuses an edit when not enough tests remain. An active process holds one session in memory. No previous user data or prior review is available. Use a fresh process and output directory for another job.
