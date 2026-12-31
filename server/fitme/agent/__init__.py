"""The bounded autonomous agent (Sprint 9): routes Workflows A/B/C through the GPU slots,
keeps the orchestrator LLM off the card during every worker stage, and heals failing stages
with a hard cap of two automated retries.

    python -m fitme.agent probe
    python -m fitme.agent run --workflow B --front shirt.jpg --out gallery
    python -m fitme.agent run --workflow A --video capture.mp4 --height 162 --sex female --out jobs/fit
    python -m fitme.agent run --workflow C --avatar avatars/a1 --outfit polo --out jobs/fit --video

The pieces: `llm` (the local quantized orchestrator, `keep_alive=0`), `slots` (sequential
slot locking for the 8 GB VRAM budget), `qc` (pre-render fit QC and post-render video QC)
and `machine` (routing, retries, escalation logs).
"""

from fitme.agent.llm import LLM, Rules, decide
from fitme.agent.machine import Orchestrator, Workflow, build_workflow, qc_fashion, route, run_fashion_check
from fitme.agent.slots import (SLOTS, FileLeaseBackend, InProcessLeaseBackend,
                               LeaseHandle, SlotGate, SlotLease, default_gate, lease_service)

__all__ = ["LLM", "Rules", "decide", "Orchestrator", "Workflow", "route", "build_workflow",
           "run_fashion_check", "qc_fashion",
           "SLOTS", "SlotGate", "default_gate", "FileLeaseBackend", "InProcessLeaseBackend", "LeaseHandle",
           "SlotLease", "lease_service"]
