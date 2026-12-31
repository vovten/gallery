# gallery-index (dead experiment)

An attempt to run the embedding indexer **inside a container on the NAS** so a PC would
not be needed. Measured: 0.1–0.3 photos/s on the NAS versus ~35 photos/s on the PC, i.e.
40 000 photos would take two days.

The code is kept for the record: `nas-build/Dockerfile` (python:3.12-slim + torch CPU),
`bench.py` (the measurement) and `index_new.py` (a stub that never ran). Nothing imports
it, no service starts it. Candidate for deletion.
