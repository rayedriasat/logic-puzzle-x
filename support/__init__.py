"""LogicPuzzleX support package: every piece of code except the entry point (main.py)."""
import os

# Our matrices are tiny (81 x 128): multi-threaded BLAS spends more time waking threads than computing
# (a 35x slowdown measured on Windows), and the benchmarks already use one process per CPU.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
