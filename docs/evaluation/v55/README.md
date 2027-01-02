# Dispatch blocked during assembly

The frozen method hit a host exception while preparing the first extra control. Python Decimal rejected a bytes slice before any dispatch. Zero reader processes ran, zero answers were available, and neither the native nor static program changed. All 32 scheduled cases remained unrun. The [original builder](extra.py.txt) and [protocol](protocol.json) are retained. The [successor](../v56/PLAN.md) decodes that one numeric coordinate as ASCII.
