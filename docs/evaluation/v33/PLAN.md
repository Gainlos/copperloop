# Before unsealing any work order

Goal for 1.1.0: test delivery from a product requirement on three terminals plus a
common return. Keep the geometry of one small carrier and the stock list common.
A new product here means a new application, independently written brief, terminal
roles and AC test family. It does not imply independent PCB sources, new packages
or physical component qualification.

* Develop the driver on one public differential measurement product. Keep
  two separately authored requests private, one per other terminal role.
  The author knows the interface but has no access to our participant or its
  designs. Do not read candidate briefs, layouts or witness files during
  baseline development. Disclose fixture sharing. No solution in the public kit.
* Before freezing, require a physically checked failing start and two passing
  circuits of different unlabelled component graphs per product. Reject reused
  source IDs, cases, application titles, or exact witness layouts across products.
  Count one product per source. A failed qualification is not a model failure.
  Explicit inspection or tuning retires that product to development.
* The participant owns topology, stock selection, placement and routing. It
  exports a linked KiCad schematic and board, BOM and source using a portable
  deterministic writer. Only complete, mutually consistent deliveries can pass.
  Trusted KiCad 10.0.8 runs ERC, XML export, refill, save, DRC and parity.
  Evaluate every specified AC measurement on saved connectivity at nominal and
  all independent tolerance endpoints using ngspice 44.2 plus nodal cross-check.
* Freeze before evaluation. Keep the weak fixed circuit, bounded deterministic
  search and external agent on the same public task and one final delivery.
  One offline engineering sample does not establish capability. Require three
  independent sessions per arm, matched resource caps, tool logs and all failures
  for a model comparison. No live provider calls as part of qualification.
