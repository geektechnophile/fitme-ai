"""Policy-as-code for the autonomous agent (Pillar 2, Gate 3 + kill switch).

One declarative `Policy` object, built from `FITME_AGENT_*` env, is the
single enforcement point the graph consults before every run and every
tool attempt:

- **mode** — `live` executes; `shadow` computes and logs proposals
  without executing any tool (rollout stage 2, Pillar 4).
- **readonly** — least-privilege start (Gate 2): when on, only tools
  declared `access="read"` may run; write/destructive tools are denied
  fail-closed with an explicit escalation, never silently skipped.
- **budgets** — hard caps on tool calls and wall-clock per run, enforced
  outside the model so a runaway loop cannot self-inflict cost.
- **kill switch** — `FITME_AGENT_KILL=1` or a sentinel file
  (`FITME_AGENT_KILL_FILE`, default `./.agent-kill`) halts runs at the
  next checkpoint check. Re-read live on every check, so flipping it
  stops in-flight work without a restart.
- **owner** — the named human sponsor recorded in audit/bundle records
  (`FITME_AGENT_OWNER`, default `local-operator`).

Pure computation + env reads; no I/O beyond the sentinel existence test.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

POLICY_SCHEMA_VERSION = "1.0"
_TRUE = ("1", "true", "yes", "on")


def _flag(env: dict, name: str) -> bool:
    return str(env.get(name, "")).strip().lower() in _TRUE


def kill_switch_active(env: dict | None = None) -> bool:
    """Live kill-switch check: env flag or sentinel file presence."""
    env = os.environ if env is None else env
    if _flag(env, "FITME_AGENT_KILL"):
        return True
    raw = str(env.get("FITME_AGENT_KILL_FILE") or "").strip()
    path = Path(raw) if raw else Path(".agent-kill")
    try:
        return path.exists()
    except OSError:
        return False


@dataclass(frozen=True)
class Policy:
    mode: str = "live"                 # "live" | "shadow"
    readonly: bool = False
    owner: str = "local-operator"      # named human sponsor (Gate 2)
    max_tool_calls: int = 12           # hard per-run tool-attempt budget
    max_run_seconds: float = 0.0       # 0 = unbounded wall-clock budget
    max_repairs: int = 2
    memory_enabled: bool = True
    schema_version: str = POLICY_SCHEMA_VERSION

    @classmethod
    def from_env(cls, env: dict | None = None) -> "Policy":
        env = os.environ if env is None else env
        mode = str(env.get("FITME_AGENT_MODE") or "live").strip().lower()
        if mode not in ("live", "shadow"):
            mode = "shadow"  # fail-safe: unknown modes never execute tools
        try:
            max_tool_calls = max(1, int(env.get("FITME_AGENT_MAX_TOOL_CALLS") or 12))
        except (TypeError, ValueError):
            max_tool_calls = 12
        try:
            max_run_seconds = max(0.0, float(env.get("FITME_AGENT_MAX_RUN_SECONDS") or 0))
        except (TypeError, ValueError):
            max_run_seconds = 0.0
        try:
            max_repairs = max(0, int(env.get("FITME_AGENT_MAX_REPAIRS") or 2))
        except (TypeError, ValueError):
            max_repairs = 2
        return cls(
            mode=mode,
            readonly=_flag(env, "FITME_AGENT_READONLY"),
            owner=str(env.get("FITME_AGENT_OWNER") or "local-operator").strip() or "local-operator",
            max_tool_calls=max_tool_calls,
            max_run_seconds=max_run_seconds,
            max_repairs=max_repairs,
            memory_enabled=not _flag(env, "FITME_MEMORY_ENABLED_OFF")
            and str(env.get("FITME_MEMORY_ENABLED", "1")).strip() not in ("0", "false", "no", "off"),
        )

    @property
    def shadow(self) -> bool:
        return self.mode == "shadow"

    def agent_id(self, tool_name: str) -> str:
        """Scoped per-tool identity recorded in audit/quality (Gate 2)."""
        return f"fitme:{tool_name}"

    def denial(self, spec) -> str | None:
        """Least-privilege gate: why this tool may not run, or None."""
        if self.readonly and getattr(spec, "access", "write") != "read":
            return (f"read-only policy denies {getattr(spec, 'access', 'write')} "
                    f"tool {spec.name} (FITME_AGENT_READONLY=1)")
        return None

    def to_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "mode": self.mode,
            "readonly": self.readonly,
            "owner": self.owner,
            "max_tool_calls": self.max_tool_calls,
            "max_run_seconds": self.max_run_seconds,
            "max_repairs": self.max_repairs,
            "memory_enabled": self.memory_enabled,
        }


def load_policy(env: dict | None = None) -> Policy:
    return Policy.from_env(env)
