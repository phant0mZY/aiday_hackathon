#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
╔══════════════════════════════════════════════════════════════════════════════╗
║          AUTONOMOUS CONSUMER SYSTEM RECOVERY UTILITY  v2.0                 ║
║          Built with Google Agent Development Kit (ADK) Concepts            ║
║                                                                            ║
║  A real-time system health monitor that detects genuine issues from        ║
║  Windows Event Logs and proactive health checks, then suggests fixes      ║
║  with full transparency — you see the command and approve it.             ║
║                                                                            ║
║  Architecture:                                                             ║
║    START ─► Ingestion ─► Knowledge ─► Online Bridge ─► Gemma Brain ─► END  ║
║                                                                            ║
║  Hackathon Demo: Google ADK + tkinter + Real Windows Monitoring            ║
╚══════════════════════════════════════════════════════════════════════════════╝
"""

# ─────────────────────────────────────────────────────────────────────────────
# SECTION 1: IMPORTS & DEPENDENCY RESOLUTION
# ─────────────────────────────────────────────────────────────────────────────

import sys
import os
import json
import subprocess
import threading
import time
import logging
import hashlib
import queue
import re
from datetime import datetime
from typing import Dict, Any, Optional, Callable, List

# Native GUI toolkit — ships with every Python installation
import tkinter as tk
from tkinter import messagebox, font as tkfont

# ── Google ADK Graceful Import ──────────────────────────────────────────────
ADK_AVAILABLE = False
try:
    from google.adk import Agent, Workflow, Context  # type: ignore
    ADK_AVAILABLE = True
except ImportError:
    ADK_AVAILABLE = False

# ── Windows Toast Notification (optional) ───────────────────────────────────
WIN_TOAST_AVAILABLE = False
try:
    from win10toast import ToastNotifier
    WIN_TOAST_AVAILABLE = True
except ImportError:
    WIN_TOAST_AVAILABLE = False

# ── Logging Configuration ───────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s │ %(name)-22s │ %(levelname)-7s │ %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("SystemHealer")


# ─────────────────────────────────────────────────────────────────────────────
# SECTION 2: LIGHTWEIGHT ADK FALLBACK ORCHESTRATION LAYER
# ─────────────────────────────────────────────────────────────────────────────

if not ADK_AVAILABLE:
    logger.info("Google ADK not detected → using lightweight Python orchestration fallback")

    class SessionState:
        """Shared mutable state dictionary passed between agents in the pipeline."""

        def __init__(self, initial_data: Optional[Dict[str, Any]] = None):
            self._store: Dict[str, Any] = initial_data or {}
            self._history: List[str] = []

        def get(self, key: str, default: Any = None) -> Any:
            return self._store.get(key, default)

        def set(self, key: str, value: Any) -> None:
            self._store[key] = value
            self._history.append(f"SET {key} = {repr(value)[:120]}")

        def snapshot(self) -> Dict[str, Any]:
            return dict(self._store)

        def __repr__(self) -> str:
            return f"SessionState(keys={list(self._store.keys())})"

    class AgentNode:
        """A named worker unit in the pipeline."""

        def __init__(self, name: str, execute_fn: Callable[[SessionState], None]):
            self.name = name
            self._execute_fn = execute_fn
            self.logger = logging.getLogger(f"Agent.{name}")

        def execute(self, state: SessionState) -> None:
            self.logger.info(f"▶ Executing agent: {self.name}")
            start = time.perf_counter()
            try:
                self._execute_fn(state)
                elapsed = time.perf_counter() - start
                self.logger.info(f"✓ {self.name} completed in {elapsed:.3f}s")
            except Exception as exc:
                self.logger.error(f"✗ {self.name} failed: {exc}")
                state.set("pipeline_error", str(exc))

    class WorkflowGraph:
        """Linear pipeline orchestrator mirroring google.adk.Workflow."""

        def __init__(self, name: str = "SystemHealerPipeline"):
            self.name = name
            self._nodes: List[AgentNode] = []
            self.logger = logging.getLogger(f"Workflow.{name}")

        def add_node(self, node: AgentNode) -> "WorkflowGraph":
            self._nodes.append(node)
            return self

        def run(self, state: SessionState) -> SessionState:
            self.logger.info(f"═══ Pipeline START ({len(self._nodes)} agents) ═══")
            for node in self._nodes:
                node.execute(state)
                if state.get("pipeline_error"):
                    self.logger.error("Pipeline halted due to error.")
                    break
            self.logger.info("═══ Pipeline END ═══")
            return state


# ─────────────────────────────────────────────────────────────────────────────
# SECTION 3: SECURITY GUARDRAIL MODULE
# ─────────────────────────────────────────────────────────────────────────────

COMMAND_BLACKLIST = [
    "rmdir /s", "del /f", "format", "reg delete", "chmod 777",
    "rm -rf", "mkfs", "dd if=", ":(){:|:&};:",
]


def apply_consumer_guardrails(command_string: str) -> bool:
    """
    Security validation gate. Returns True if safe, False if blocked.
    Normalizes whitespace to prevent bypass via extra spaces.
    """
    normalized = " ".join(command_string.strip().lower().split())

    for dangerous_token in COMMAND_BLACKLIST:
        if dangerous_token.lower() in normalized:
            logger.critical(
                f"🛑 GUARDRAIL BLOCK: '{dangerous_token}' in '{command_string}'"
            )
            return False
    return True


def execute_repair_silently(command_string: str) -> Dict[str, Any]:
    """Execute a verified repair command invisibly (no CMD window flash)."""
    if not apply_consumer_guardrails(command_string):
        return {"success": False, "error": "Command blocked by security guardrails."}

    try:
        if sys.platform == "win32":
            result = subprocess.run(
                command_string, shell=True, capture_output=True, text=True,
                timeout=30, creationflags=subprocess.CREATE_NO_WINDOW,
            )
        else:
            result = subprocess.run(
                command_string, shell=True, capture_output=True, text=True, timeout=30,
            )
        return {
            "success": result.returncode == 0,
            "output": result.stdout.strip(),
            "error": result.stderr.strip() if result.returncode != 0 else None,
        }
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "Command timed out after 30s."}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


# ─────────────────────────────────────────────────────────────────────────────
# SECTION 4: KNOWLEDGE BASE — REPAIR COMMAND ROUTING MATRIX
# ─────────────────────────────────────────────────────────────────────────────

REPAIR_KNOWLEDGE_BASE = {
    "dns_failure": {
        "signatures": [
            "dns", "name resolution", "nslookup", "dns_probe",
            "could not resolve", "dns client", "getaddrinfo failed",
        ],
        "friendly_title": "🌐 DNS Resolution Failure",
        "friendly_message": (
            "Your computer can't look up website addresses right now. "
            "This is why browsers may show 'This site can't be reached' "
            "or pages fail to load.\n\n"
            "The fix below clears the DNS cache so your computer "
            "gets fresh address lookups."
        ),
        "repair_commands": {
            "win32": "ipconfig /flushdns",
            "darwin": "sudo dscacheutil -flushcache",
            "linux": "systemd-resolve --flush-caches",
        },
        "success_message": "DNS cache cleared. Try loading the website again.",
        "category": "network",
    },
    "wifi_disabled": {
        "signatures": [
            "wi-fi adapter is disabled", "wifi is off",
            "wireless adapter disabled", "radio off",
            "wlan state.*off", "interface.*disabled",
        ],
        "friendly_title": "📡 Wi-Fi Adapter Disabled",
        "friendly_message": (
            "Your Wi-Fi adapter is currently turned off. "
            "No wireless connections can be made until it's re-enabled.\n\n"
            "The fix below turns your Wi-Fi adapter back on."
        ),
        "repair_commands": {
            "win32": 'netsh interface set interface "Wi-Fi" enabled',
            "darwin": "networksetup -setairportpower en0 on",
            "linux": "nmcli radio wifi on",
        },
        "success_message": "Wi-Fi adapter re-enabled. You should reconnect shortly.",
        "category": "network",
    },
    "no_internet": {
        "signatures": [
            "no internet", "unreachable", "ping failed",
            "network unreachable", "destination host unreachable",
            "limited connectivity", "no connectivity",
        ],
        "friendly_title": "🔌 No Internet Connection",
        "friendly_message": (
            "Your computer is connected to the network but can't reach "
            "the internet. This often happens after waking from sleep "
            "or due to a DHCP lease issue.\n\n"
            "The fix below refreshes your network address."
        ),
        "repair_commands": {
            "win32": "ipconfig /release & ipconfig /renew",
            "darwin": 'networksetup -setdhcp "Wi-Fi"',
            "linux": "sudo dhclient -r && sudo dhclient",
        },
        "success_message": "Network address refreshed. Try connecting again.",
        "category": "network",
    },
    "tcp_stack_error": {
        "signatures": [
            "tcp", "winsock", "socket error", "connection reset",
            "err_connection", "err_network", "netio",
        ],
        "friendly_title": "🔧 Network Stack Error",
        "friendly_message": (
            "Your computer's internal networking components seem corrupted. "
            "This can cause random connection drops or inability to connect.\n\n"
            "The fix below resets the Winsock catalog (network settings)."
        ),
        "repair_commands": {
            "win32": "netsh winsock reset",
            "darwin": "echo 'Restart required'",
            "linux": "sudo systemctl restart NetworkManager",
        },
        "success_message": "Winsock reset complete. A restart may be needed.",
        "category": "network",
    },
    "proxy_misconfigured": {
        "signatures": [
            "proxy", "err_proxy", "proxy connection failed",
            "proxy server", "winhttp",
        ],
        "friendly_title": "🔀 Proxy Misconfigured",
        "friendly_message": (
            "A proxy server setting is preventing your browser from "
            "connecting directly to websites.\n\n"
            "The fix below resets proxy settings to direct connection."
        ),
        "repair_commands": {
            "win32": "netsh winhttp reset proxy",
            "darwin": 'networksetup -setwebproxystate "Wi-Fi" off',
            "linux": "gsettings set org.gnome.system.proxy mode 'none'",
        },
        "success_message": "Proxy settings reset. Try browsing again.",
        "category": "network",
    },
    "update_stuck": {
        "signatures": [
            "windows update", "wuauserv", "update failed",
            "update service", "windowsupdate",
        ],
        "friendly_title": "🔄 Windows Update Service Stuck",
        "friendly_message": (
            "The Windows Update service has stopped or is stuck. "
            "This can prevent system updates and security patches.\n\n"
            "The fix below restarts the update service."
        ),
        "repair_commands": {
            "win32": "net stop wuauserv & net start wuauserv",
            "darwin": "softwareupdate --schedule on",
            "linux": "sudo systemctl restart packagekit",
        },
        "success_message": "Windows Update service restarted.",
        "category": "system",
    },
    "audio_service_down": {
        "signatures": [
            "audio", "audiosrv", "sound", "no audio output",
            "audio device",
        ],
        "friendly_title": "🔇 Audio Service Stopped",
        "friendly_message": (
            "The Windows Audio service has stopped, so you won't hear "
            "any sound from your computer.\n\n"
            "The fix below restarts the audio service."
        ),
        "repair_commands": {
            "win32": "net stop audiosrv & net start audiosrv",
            "darwin": "sudo killall coreaudiod",
            "linux": "pulseaudio --kill && pulseaudio --start",
        },
        "success_message": "Audio service restarted. Try playing sound.",
        "category": "hardware",
    },
    "print_spooler_down": {
        "signatures": [
            "spooler", "print", "printer",
        ],
        "friendly_title": "🖨️ Print Spooler Stopped",
        "friendly_message": (
            "The Print Spooler service has stopped. You won't be able "
            "to print until it's restarted.\n\n"
            "The fix below restarts the print service."
        ),
        "repair_commands": {
            "win32": "net stop spooler & net start spooler",
            "darwin": "cupsctl",
            "linux": "sudo systemctl restart cups",
        },
        "success_message": "Print Spooler restarted. Try printing again.",
        "category": "system",
    },
    "app_crash": {
        "signatures": [
            "faulting application", "application error", "has stopped working",
            "exception code", "faulting module", "appcrash",
            "application hang", "not responding",
        ],
        "friendly_title": "💥 Application Crash Detected",
        "friendly_message": (
            "An application on your system crashed recently. "
            "This is logged in the Windows Event Log.\n\n"
            "The fix below runs a System File Checker scan to repair "
            "any corrupted system files that might cause crashes."
        ),
        "repair_commands": {
            "win32": "sfc /scannow",
            "darwin": "diskutil verifyVolume /",
            "linux": "sudo fsck -n /",
        },
        "success_message": "System file check initiated. This may take a few minutes.",
        "category": "system",
    },
    "unknown": {
        "signatures": [],
        "friendly_title": "ℹ️ System Event Detected",
        "friendly_message": (
            "A system error was found in the Event Log but we couldn't "
            "match it to a known issue. See the raw log below for details."
        ),
        "repair_commands": {
            "win32": "echo System check completed",
            "darwin": "echo System check completed",
            "linux": "echo System check completed",
        },
        "success_message": "System check complete.",
        "category": "general",
    },
}


# ─────────────────────────────────────────────────────────────────────────────
# SECTION 5: REAL SYSTEM HEALTH SCANNER
# ─────────────────────────────────────────────────────────────────────────────

def _run_cmd(cmd: str, timeout: int = 10) -> Optional[str]:
    """Run a command silently, return stdout or None on failure."""
    try:
        kwargs = {
            "shell": True, "capture_output": True,
            "text": True, "timeout": timeout,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        result = subprocess.run(cmd, **kwargs)
        return result.stdout.strip()
    except Exception:
        return None


def _run_cmd_success(cmd: str, timeout: int = 10) -> bool:
    """Run a command silently, return True if exit code is 0."""
    try:
        kwargs = {
            "shell": True, "capture_output": True,
            "text": True, "timeout": timeout,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        result = subprocess.run(cmd, **kwargs)
        return result.returncode == 0
    except Exception:
        return False


def check_event_logs() -> List[Dict[str, str]]:
    """
    Query the Windows Event Log for recent error/critical entries.
    Returns a list of dicts with 'provider', 'level', 'message', 'time'.
    """
    if sys.platform != "win32":
        return []

    ps_cmd = (
        "Get-WinEvent -FilterHashtable @{"
        "LogName='Application','System'; Level=1,2; "
        "StartTime=(Get-Date).AddMinutes(-5)"
        "} -MaxEvents 5 -ErrorAction SilentlyContinue "
        "| Select-Object ProviderName, LevelDisplayName, "
        "TimeCreated, Message "
        "| ConvertTo-Json -Depth 2"
    )

    output = _run_cmd(f'powershell -NoProfile -Command "{ps_cmd}"', timeout=15)
    if not output:
        return []

    try:
        data = json.loads(output)
        # Single result comes as dict, multiple as list
        if isinstance(data, dict):
            data = [data]
        entries = []
        for item in data:
            msg = item.get("Message", "") or ""
            # Skip very common, non-actionable entries
            provider = item.get("ProviderName", "") or ""
            if provider in ("VSS", "ESENT", "SideBySide"):
                continue
            entries.append({
                "provider": provider,
                "level": item.get("LevelDisplayName", "Error"),
                "message": msg[:500],  # Cap length
                "time": str(item.get("TimeCreated", "")),
            })
        return entries
    except (json.JSONDecodeError, TypeError):
        return []


def check_dns() -> Dict[str, Any]:
    """Test DNS resolution. Fast — 3s timeout."""
    if sys.platform == "win32":
        output = _run_cmd("nslookup google.com", timeout=3)
        if output and "address" in output.lower():
            return {"ok": True, "detail": "DNS resolving normally"}
        return {"ok": False, "detail": "DNS resolution failed for google.com"}
    else:
        ok = _run_cmd_success("host google.com", timeout=3)
        return {"ok": ok, "detail": "DNS ok" if ok else "DNS resolution failed"}


def check_internet() -> Dict[str, Any]:
    """Test internet connectivity via ping. Fast — 1.5s timeout."""
    if sys.platform == "win32":
        ok = _run_cmd_success("ping 8.8.8.8 -n 1 -w 1500", timeout=3)
    else:
        ok = _run_cmd_success("ping -c 1 -W 2 8.8.8.8", timeout=3)
    return {
        "ok": ok,
        "detail": "Internet reachable" if ok else "Cannot reach internet (ping 8.8.8.8 failed)",
    }


def check_wifi_status() -> Dict[str, Any]:
    """
    Check actual Wi-Fi adapter state.
    Returns {'status': 'connected'|'disconnected'|'disabled'|'unknown', 'detail': str}
    """
    if sys.platform != "win32":
        return {"status": "unknown", "detail": "Wi-Fi check not available on this OS"}

    output = _run_cmd("netsh wlan show interfaces", timeout=5)
    if not output:
        return {"status": "unknown", "detail": "Could not query Wi-Fi status"}

    # Check if there's an interface at all
    if "there is no wireless interface" in output.lower():
        return {"status": "not_found", "detail": "No Wi-Fi adapter found"}

    # Parse the State field
    state_match = re.search(r"State\s*:\s*(.+)", output, re.IGNORECASE)
    if state_match:
        state_val = state_match.group(1).strip().lower()
        if "connected" in state_val:
            # Also extract SSID
            ssid_match = re.search(r"^\s*SSID\s*:\s*(.+)", output, re.MULTILINE)
            ssid = ssid_match.group(1).strip() if ssid_match else "Unknown"
            return {
                "status": "connected",
                "detail": f"Connected to '{ssid}'",
            }
        elif "disconnected" in state_val:
            return {"status": "disconnected", "detail": "Wi-Fi is on but not connected to any network"}
        elif "disabled" in state_val or "off" in state_val:
            return {"status": "disabled", "detail": "Wi-Fi adapter is disabled"}

    # Check if the adapter is disabled at interface level
    iface_output = _run_cmd('netsh interface show interface name="Wi-Fi"', timeout=5)
    if iface_output and "disabled" in iface_output.lower():
        return {"status": "disabled", "detail": "Wi-Fi adapter is disabled"}

    return {"status": "unknown", "detail": f"Wi-Fi state: {output[:200]}"}


def run_full_health_check(fast_only: bool = False) -> Dict[str, Any]:
    """
    Run system health checks and return a status report.

    Two modes:
      fast_only=True  — Ping + DNS only (~2s). Runs every 3 seconds.
      fast_only=False — Ping + DNS + Event Logs + Wi-Fi (~5-8s). Runs every 5th cycle.

    This two-tier design lets us detect network outages within ~3 seconds
    (e.g., user opens Chrome offline) while still catching event log errors.
    """
    scanner_logger = logging.getLogger("Scanner")
    mode = "fast" if fast_only else "full"
    scanner_logger.info(f"Health check ({mode})...")

    report = {
        "timestamp": datetime.now().isoformat(),
        "platform": sys.platform,
        "event_log_entries": [],
        "dns": {"ok": True, "detail": "Not checked"},
        "internet": {"ok": True, "detail": "Not checked"},
        "wifi": {"status": "unknown", "detail": "Not checked"},
        "issues_found": [],
    }

    # ── FAST CHECKS (every cycle — ~2 seconds total) ─────────────────────

    # 1. Internet connectivity (ping — 1.5s timeout)
    report["internet"] = check_internet()
    if not report["internet"]["ok"]:
        report["issues_found"].append({
            "type": "no_internet",
            "source": "Proactive Connectivity Check",
            "raw_text": report["internet"]["detail"],
            "severity": "error",
            "priority": 10,
        })

    # 2. DNS resolution (3s timeout)
    report["dns"] = check_dns()
    if not report["dns"]["ok"]:
        report["issues_found"].append({
            "type": "dns_failure",
            "source": "Proactive DNS Check",
            "raw_text": report["dns"]["detail"],
            "severity": "error",
            "priority": 10,
        })

    # If network is down, ALWAYS check Wi-Fi adapter even on fast scans to find root cause
    network_down = not report["internet"]["ok"] or not report["dns"]["ok"]

    # ── FULL CHECKS (every 5th cycle — adds ~5 seconds) ──────────────────
    
    if not fast_only or network_down:
        # Wi-Fi adapter status
        report["wifi"] = check_wifi_status()
        if report["wifi"]["status"] == "disabled":
            report["issues_found"].append({
                "type": "wifi_disabled",
                "source": "Wi-Fi Adapter Check",
                "raw_text": report["wifi"]["detail"],
                "severity": "error",
                "priority": 100,  # Root cause priority — trumps general network errors
            })

    if not fast_only:
        # Event Log entries
        report["event_log_entries"] = check_event_logs()
        if report["event_log_entries"]:
            for entry in report["event_log_entries"]:
                report["issues_found"].append({
                    "type": "event_log",
                    "source": f"Event Log ({entry['provider']})",
                    "raw_text": f"[{entry['level']}] {entry['provider']}: {entry['message']}",
                    "severity": "error" if entry["level"] in ("Error", "Critical") else "warning",
                    "priority": 5,
                })

    scanner_logger.info(
        f"Health check ({mode}): {len(report['issues_found'])} issues found"
    )
    return report


# ─────────────────────────────────────────────────────────────────────────────
# SECTION 6: AGENT IMPLEMENTATIONS
# ─────────────────────────────────────────────────────────────────────────────

def ingestion_agent_fn(state: SessionState) -> None:
    """
    INGESTION AGENT — Packages the pre-scanned health report into state.
    The watcher loop already ran the health checks; this agent just
    ensures the data is properly formatted for downstream agents.
    """
    agent_logger = logging.getLogger("Agent.Ingestion")

    # If raw issue data was pre-set by the watcher, use it directly
    if state.get("issue_data"):
        agent_logger.info("Using pre-set issue data from watcher")
    else:
        agent_logger.info("No issue data pre-set — running live health check")
        report = run_full_health_check()
        if report["issues_found"]:
            issue = report["issues_found"][0]  # Process most important
            state.set("issue_data", issue)
            state.set("health_report", report)
        else:
            state.set("issue_data", None)

    state.set("ingestion_timestamp", datetime.now().isoformat())
    state.set("host_platform", sys.platform)


def knowledge_retrieval_agent_fn(state: SessionState) -> None:
    """
    KNOWLEDGE RETRIEVAL AGENT — Matches the detected issue against the
    knowledge base to find the appropriate fix command.
    """
    agent_logger = logging.getLogger("Agent.Knowledge")
    issue_data = state.get("issue_data")
    platform = state.get("host_platform", sys.platform)

    if not issue_data:
        agent_logger.info("No issues to process")
        state.set("matched_issue_id", None)
        return

    raw_text = issue_data.get("raw_text", "").lower()
    issue_type = issue_data.get("type", "")

    best_match_id = "unknown"
    best_match_score = 0

    for entry_id, entry_data in REPAIR_KNOWLEDGE_BASE.items():
        if entry_id == "unknown":
            continue

        score = 0
        # Direct type match gets high score
        if entry_id == issue_type:
            score += 10

        # Signature matching
        for sig in entry_data["signatures"]:
            if sig.lower() in raw_text:
                score += 1

        if score > best_match_score:
            best_match_score = score
            best_match_id = entry_id

    matched = REPAIR_KNOWLEDGE_BASE[best_match_id]
    agent_logger.info(f"Match: '{best_match_id}' (score: {best_match_score})")

    state.set("matched_issue_id", best_match_id)
    state.set("match_confidence", best_match_score)
    state.set("friendly_title", matched["friendly_title"])
    state.set("friendly_message", matched["friendly_message"])
    state.set("success_message", matched["success_message"])
    state.set("issue_category", matched["category"])

    repair_cmd = matched["repair_commands"].get(
        platform, matched["repair_commands"].get("win32", "echo No fix available")
    )
    state.set("repair_command", repair_cmd)
    agent_logger.info(f"Repair command: {repair_cmd}")


def online_bridge_agent_fn(state: SessionState) -> None:
    """
    ONLINE BRIDGE AGENT — Checks network state and whether external
    diagnostic resources could be fetched if needed.
    """
    agent_logger = logging.getLogger("Agent.OnlineBridge")

    if not state.get("issue_data"):
        agent_logger.info("No issue — skipping network evaluation")
        return

    # Use health report if available, otherwise do a quick check
    health_report = state.get("health_report")
    if health_report:
        net_ok = health_report.get("internet", {}).get("ok", False)
        dns_ok = health_report.get("dns", {}).get("ok", False)
    else:
        net_ok = check_internet()["ok"]
        dns_ok = check_dns()["ok"]

    state.set("network_status", {
        "internet_reachable": net_ok,
        "dns_working": dns_ok,
    })
    agent_logger.info(f"Network: internet={net_ok}, dns={dns_ok}")


def gemma_decision_brain_fn(state: SessionState) -> None:
    """
    GEMMA DECISION BRAIN — Translates raw telemetry into plain English.
    Tries Ollama/Gemma first; falls back to knowledge base explanation.
    """
    agent_logger = logging.getLogger("Agent.GemmaBrain")

    issue_data = state.get("issue_data")
    if not issue_data:
        agent_logger.info("No issue to diagnose")
        state.set("consumer_diagnosis", None)
        return

    # Build diagnosis packet
    diagnosis = {
        "title": state.get("friendly_title", "System Issue"),
        "explanation": state.get("friendly_message", "An issue was detected."),
        "repair_command": state.get("repair_command", ""),
        "success_message": state.get("success_message", "Done."),
        "issue_id": state.get("matched_issue_id", "unknown"),
        "confidence": state.get("match_confidence", 0),
        "timestamp": state.get("ingestion_timestamp", ""),
        "platform": state.get("host_platform", sys.platform),
        "source": issue_data.get("source", "Unknown"),
        "raw_text": issue_data.get("raw_text", ""),
        "severity": issue_data.get("severity", "warning"),
    }

    # Try Gemma via Ollama for a better explanation
    raw_text = issue_data.get("raw_text", "")
    gemma_resp = ask_gemma(raw_text)
    if gemma_resp:
        agent_logger.info("Gemma (Ollama) provided explanation — using it")
        diagnosis["explanation"] = gemma_resp
    else:
        agent_logger.info("Gemma unavailable — using KB explanation")

    # Guardrail validation
    repair_cmd = diagnosis["repair_command"]
    if repair_cmd and not apply_consumer_guardrails(repair_cmd):
        agent_logger.critical("Command BLOCKED by guardrails")
        diagnosis["repair_command"] = ""
        diagnosis["explanation"] += (
            "\n\n⚠️ The automatic fix was blocked by our safety system."
        )

    state.set("consumer_diagnosis", diagnosis)
    agent_logger.info(f"Diagnosis: {diagnosis['issue_id']} (fix={bool(diagnosis['repair_command'])})")


def ask_gemma(raw_log: str) -> str:
    """
    Query the local Gemma 3 model via Ollama. Returns empty string on any failure.
    """
    try:
        import requests
        response = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": "gemma3",
                "prompt": (
                    "Explain this system error in one plain sentence a "
                    "non-technical person understands, then suggest what "
                    f"caused it. Error: {raw_log}"
                ),
                "stream": False,
            },
            timeout=8,
        )
        return response.json().get("response", "").strip()
    except Exception:
        return ""


# ─────────────────────────────────────────────────────────────────────────────
# SECTION 7: ADK WORKFLOW PIPELINE ASSEMBLY
# ─────────────────────────────────────────────────────────────────────────────

def build_healer_pipeline() -> WorkflowGraph:
    """
    Pipeline: START → Ingestion → Knowledge → Online Bridge → Gemma Brain → END
    """
    pipeline = WorkflowGraph(name="ConsumerHealerPipeline")
    pipeline.add_node(AgentNode("Ingestion_Agent", ingestion_agent_fn))
    pipeline.add_node(AgentNode("Knowledge_Retrieval_Agent", knowledge_retrieval_agent_fn))
    pipeline.add_node(AgentNode("Online_Bridge_Agent", online_bridge_agent_fn))
    pipeline.add_node(AgentNode("Gemma_Decision_Brain", gemma_decision_brain_fn))
    return pipeline


# ─────────────────────────────────────────────────────────────────────────────
# SECTION 8: DASHBOARD GUI — REAL-TIME SYSTEM MONITOR
# ─────────────────────────────────────────────────────────────────────────────

# Thread-safe message queue: watcher → GUI
_gui_queue: queue.Queue = queue.Queue()


class SystemDashboard:
    """
    Persistent dashboard showing real-time system health.

    - Shows actual system status (healthy / issue detected)
    - Displays detected issues with full transparency
    - Shows the proposed command so the user can review it
    - User clicks "Approve & Fix" to execute with confirmation
    - Activity log shows everything the daemon is doing
    """

    COLORS = {
        "bg": "#0d1117",
        "bg_card": "#161b22",
        "bg_card_hover": "#1c2333",
        "border": "#30363d",
        "text": "#e6edf3",
        "text_dim": "#8b949e",
        "text_accent": "#58a6ff",
        "green": "#3fb950",
        "green_bg": "#0d1f0d",
        "green_border": "#238636",
        "amber": "#d29922",
        "amber_bg": "#1f1d0d",
        "amber_border": "#9e6a03",
        "red": "#f85149",
        "red_bg": "#1f0d0d",
        "btn_primary": "#238636",
        "btn_primary_hover": "#2ea043",
        "btn_danger": "#da3633",
        "btn_secondary": "#21262d",
        "btn_secondary_hover": "#30363d",
        "cmd_bg": "#0d1117",
        "cmd_border": "#58a6ff",
    }

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("System Recovery Assistant")
        self.root.configure(bg=self.COLORS["bg"])
        self.root.resizable(True, True)

        # Window dimensions and centering
        win_w, win_h = 680, 820
        sx = (self.root.winfo_screenwidth() - win_w) // 2
        sy = (self.root.winfo_screenheight() - win_h) // 2
        self.root.geometry(f"{win_w}x{win_h}+{sx}+{sy}")
        self.root.minsize(580, 650)

        # State
        self.current_diagnosis: Optional[Dict[str, Any]] = None
        self.scan_count = 0
        self.issues_fixed = 0
        self.repair_running = False

        # Fonts
        self.fonts = {
            "title": tkfont.Font(family="Segoe UI", size=16, weight="bold"),
            "heading": tkfont.Font(family="Segoe UI", size=13, weight="bold"),
            "body": tkfont.Font(family="Segoe UI", size=11),
            "body_small": tkfont.Font(family="Segoe UI", size=10),
            "mono": tkfont.Font(family="Consolas", size=11, weight="bold"),
            "mono_small": tkfont.Font(family="Consolas", size=9),
            "btn": tkfont.Font(family="Segoe UI", size=12, weight="bold"),
            "btn_small": tkfont.Font(family="Segoe UI", size=10),
            "status": tkfont.Font(family="Segoe UI", size=12, weight="bold"),
            "label": tkfont.Font(family="Segoe UI", size=9),
        }

        self._build_ui()
        self._poll_queue()

    def _build_ui(self):
        """Build the complete dashboard layout."""

        # ── HEADER ───────────────────────────────────────────────────────
        header = tk.Frame(self.root, bg=self.COLORS["bg_card"], height=56)
        header.pack(fill="x")
        header.pack_propagate(False)

        tk.Label(
            header, text="🛡️  System Recovery Assistant",
            font=self.fonts["title"], fg=self.COLORS["text"],
            bg=self.COLORS["bg_card"],
        ).pack(side="left", padx=20)

        tk.Label(
            header, text="v2.0  •  Powered by Google ADK",
            font=self.fonts["label"], fg=self.COLORS["text_dim"],
            bg=self.COLORS["bg_card"],
        ).pack(side="right", padx=20)

        # Thin border
        tk.Frame(self.root, bg=self.COLORS["border"], height=1).pack(fill="x")

        # ── STATUS BAR ───────────────────────────────────────────────────
        status_frame = tk.Frame(self.root, bg=self.COLORS["bg"], pady=12)
        status_frame.pack(fill="x", padx=20)

        # Left side: status indicator
        status_left = tk.Frame(status_frame, bg=self.COLORS["bg"])
        status_left.pack(side="left")

        self.status_dot = tk.Canvas(
            status_left, width=14, height=14,
            bg=self.COLORS["bg"], highlightthickness=0,
        )
        self.status_dot.pack(side="left", padx=(0, 8))
        self.status_dot.create_oval(2, 2, 12, 12, fill=self.COLORS["green"], outline="", tags="dot")

        self.status_label = tk.Label(
            status_left, text="Monitoring — All Systems Healthy",
            font=self.fonts["status"], fg=self.COLORS["green"],
            bg=self.COLORS["bg"],
        )
        self.status_label.pack(side="left")

        # Right side: stats
        stats_frame = tk.Frame(status_frame, bg=self.COLORS["bg"])
        stats_frame.pack(side="right")

        self.scan_label = tk.Label(
            stats_frame, text="Scans: 0",
            font=self.fonts["body_small"], fg=self.COLORS["text_dim"],
            bg=self.COLORS["bg"],
        )
        self.scan_label.pack(side="left", padx=(0, 16))

        self.fixed_label = tk.Label(
            stats_frame, text="Fixed: 0",
            font=self.fonts["body_small"], fg=self.COLORS["text_dim"],
            bg=self.COLORS["bg"],
        )
        self.fixed_label.pack(side="left")

        # ── SCROLLABLE CONTENT AREA ──────────────────────────────────────
        # We use a canvas+frame trick for scrollable content
        content_outer = tk.Frame(self.root, bg=self.COLORS["bg"])
        content_outer.pack(fill="both", expand=True, padx=20, pady=(0, 8))

        # ── ISSUE CARD (hidden when no issues) ───────────────────────────
        self.issue_frame = tk.Frame(
            content_outer, bg=self.COLORS["bg_card"],
            highlightbackground=self.COLORS["border"],
            highlightthickness=1,
        )
        # Not packed initially — shown when issue detected

        # Issue card inner content
        issue_inner = tk.Frame(self.issue_frame, bg=self.COLORS["bg_card"])
        issue_inner.pack(fill="x", padx=20, pady=16)

        # Title row
        self.issue_title = tk.Label(
            issue_inner, text="", font=self.fonts["heading"],
            fg=self.COLORS["amber"], bg=self.COLORS["bg_card"], anchor="w",
        )
        self.issue_title.pack(fill="x")

        # Source + severity
        self.issue_source = tk.Label(
            issue_inner, text="", font=self.fonts["label"],
            fg=self.COLORS["text_dim"], bg=self.COLORS["bg_card"], anchor="w",
        )
        self.issue_source.pack(fill="x", pady=(2, 8))

        # Separator
        tk.Frame(issue_inner, bg=self.COLORS["border"], height=1).pack(fill="x", pady=(0, 10))

        # Explanation
        self.issue_explanation = tk.Label(
            issue_inner, text="", font=self.fonts["body"],
            fg=self.COLORS["text"], bg=self.COLORS["bg_card"],
            anchor="w", justify="left", wraplength=580,
        )
        self.issue_explanation.pack(fill="x", pady=(0, 12))

        # Raw log (collapsible)
        self.raw_log_visible = False
        self.raw_log_btn = tk.Button(
            issue_inner, text="▸ Show raw log entry",
            font=self.fonts["btn_small"], fg=self.COLORS["text_accent"],
            bg=self.COLORS["bg_card"], activebackground=self.COLORS["bg_card"],
            activeforeground=self.COLORS["text_accent"],
            relief="flat", cursor="hand2", anchor="w",
            command=self._toggle_raw_log,
        )
        self.raw_log_btn.pack(fill="x", pady=(0, 4))

        self.raw_log_frame = tk.Frame(issue_inner, bg=self.COLORS["cmd_bg"])
        self.raw_log_text = tk.Text(
            self.raw_log_frame, font=self.fonts["mono_small"],
            fg=self.COLORS["text_dim"], bg=self.COLORS["cmd_bg"],
            relief="flat", height=4, wrap="word", state="disabled",
            selectbackground=self.COLORS["text_accent"],
        )
        self.raw_log_text.pack(fill="x", padx=8, pady=8)
        # raw_log_frame not packed initially

        # Separator
        tk.Frame(issue_inner, bg=self.COLORS["border"], height=1).pack(fill="x", pady=(8, 12))

        # Command preview
        cmd_header = tk.Frame(issue_inner, bg=self.COLORS["bg_card"])
        cmd_header.pack(fill="x")

        tk.Label(
            cmd_header, text="🔧  Proposed Fix Command:",
            font=self.fonts["body_small"], fg=self.COLORS["text_accent"],
            bg=self.COLORS["bg_card"], anchor="w",
        ).pack(side="left")

        # Command box with accent border
        cmd_box = tk.Frame(
            issue_inner, bg=self.COLORS["cmd_bg"],
            highlightbackground=self.COLORS["cmd_border"],
            highlightthickness=1,
        )
        cmd_box.pack(fill="x", pady=(6, 14))

        self.cmd_label = tk.Label(
            cmd_box, text="", font=self.fonts["mono"],
            fg="#79c0ff", bg=self.COLORS["cmd_bg"],
            anchor="w", padx=14, pady=10,
        )
        self.cmd_label.pack(fill="x")

        # Action buttons
        btn_frame = tk.Frame(issue_inner, bg=self.COLORS["bg_card"])
        btn_frame.pack(fill="x")

        self.approve_btn = tk.Button(
            btn_frame, text="✓  Approve & Fix",
            font=self.fonts["btn"], fg="#ffffff",
            bg=self.COLORS["btn_primary"],
            activebackground=self.COLORS["btn_primary_hover"],
            activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=24, pady=8,
            command=self._on_approve,
        )
        self.approve_btn.pack(side="left", padx=(0, 10))

        self.dismiss_btn = tk.Button(
            btn_frame, text="✕  Dismiss",
            font=self.fonts["btn"], fg=self.COLORS["text"],
            bg=self.COLORS["btn_secondary"],
            activebackground=self.COLORS["btn_secondary_hover"],
            activeforeground=self.COLORS["text"],
            relief="flat", cursor="hand2", padx=24, pady=8,
            command=self._on_dismiss,
        )
        self.dismiss_btn.pack(side="left")

        # Hover effects
        self.approve_btn.bind("<Enter>", lambda e: self.approve_btn.configure(bg=self.COLORS["btn_primary_hover"]))
        self.approve_btn.bind("<Leave>", lambda e: self.approve_btn.configure(bg=self.COLORS["btn_primary"]))
        self.dismiss_btn.bind("<Enter>", lambda e: self.dismiss_btn.configure(bg=self.COLORS["btn_secondary_hover"]))
        self.dismiss_btn.bind("<Leave>", lambda e: self.dismiss_btn.configure(bg=self.COLORS["btn_secondary"]))

        # ── HEALTHY STATE MESSAGE (shown when no issues) ─────────────────
        self.healthy_frame = tk.Frame(content_outer, bg=self.COLORS["bg"])
        self.healthy_frame.pack(fill="x", pady=20)

        healthy_card = tk.Frame(
            self.healthy_frame, bg=self.COLORS["green_bg"],
            highlightbackground=self.COLORS["green_border"],
            highlightthickness=1,
        )
        healthy_card.pack(fill="x")

        tk.Label(
            healthy_card,
            text="✅  All Systems Healthy",
            font=self.fonts["heading"], fg=self.COLORS["green"],
            bg=self.COLORS["green_bg"], anchor="w",
        ).pack(fill="x", padx=20, pady=(14, 4))

        tk.Label(
            healthy_card,
            text=(
                "Your system is running normally. The daemon is monitoring "
                "Windows Event Logs and running health checks every 10 seconds. "
                "If something goes wrong, you'll see the issue here with "
                "a suggested fix."
            ),
            font=self.fonts["body_small"], fg=self.COLORS["text_dim"],
            bg=self.COLORS["green_bg"], anchor="w", justify="left",
            wraplength=580,
        ).pack(fill="x", padx=20, pady=(0, 14))

        # ── HEALTH STATUS CHIPS ──────────────────────────────────────────
        self.chips_frame = tk.Frame(content_outer, bg=self.COLORS["bg"])
        self.chips_frame.pack(fill="x", pady=(0, 10))

        # Chips row
        chips_inner = tk.Frame(self.chips_frame, bg=self.COLORS["bg"])
        chips_inner.pack(fill="x")

        self.chip_dns = self._make_chip(chips_inner, "DNS", "●", self.COLORS["text_dim"])
        self.chip_net = self._make_chip(chips_inner, "Internet", "●", self.COLORS["text_dim"])
        self.chip_wifi = self._make_chip(chips_inner, "Wi-Fi", "●", self.COLORS["text_dim"])
        self.chip_events = self._make_chip(chips_inner, "Event Log", "●", self.COLORS["text_dim"])

        # ── ACTIVITY LOG ─────────────────────────────────────────────────
        tk.Frame(content_outer, bg=self.COLORS["border"], height=1).pack(fill="x", pady=(8, 0))

        log_header = tk.Frame(content_outer, bg=self.COLORS["bg"])
        log_header.pack(fill="x", pady=(10, 4))

        tk.Label(
            log_header, text="📋  Activity Log",
            font=self.fonts["body_small"], fg=self.COLORS["text_dim"],
            bg=self.COLORS["bg"], anchor="w",
        ).pack(side="left")

        self.activity_log = tk.Text(
            content_outer, font=self.fonts["mono_small"],
            fg=self.COLORS["text_dim"], bg=self.COLORS["bg_card"],
            relief="flat", height=8, wrap="word", state="disabled",
            selectbackground=self.COLORS["text_accent"],
            highlightbackground=self.COLORS["border"], highlightthickness=1,
        )
        self.activity_log.pack(fill="both", expand=True, pady=(0, 8))

        # Initial log entry
        self._add_activity("Daemon started — monitoring system health...")

    def _make_chip(self, parent, label: str, dot: str, color: str):
        """Create a small status chip (e.g., '● DNS')."""
        frame = tk.Frame(parent, bg=self.COLORS["bg"])
        frame.pack(side="left", padx=(0, 16))

        dot_lbl = tk.Label(
            frame, text=dot, font=self.fonts["body_small"],
            fg=color, bg=self.COLORS["bg"],
        )
        dot_lbl.pack(side="left", padx=(0, 4))

        text_lbl = tk.Label(
            frame, text=label, font=self.fonts["body_small"],
            fg=self.COLORS["text_dim"], bg=self.COLORS["bg"],
        )
        text_lbl.pack(side="left")

        return {"frame": frame, "dot": dot_lbl, "text": text_lbl}

    def _update_chip(self, chip, ok: bool, detail: str = ""):
        """Update a chip's color based on status."""
        color = self.COLORS["green"] if ok else self.COLORS["red"]
        chip["dot"].configure(fg=color)
        if detail:
            chip["text"].configure(text=f"{chip['text'].cget('text').split(' — ')[0]} — {detail}")

    # ── Issue Display ────────────────────────────────────────────────────

    def show_issue(self, diagnosis: Dict[str, Any]):
        """Display an issue card on the dashboard."""
        self.current_diagnosis = diagnosis

        # Hide healthy state
        self.healthy_frame.pack_forget()

        # Update status bar
        self.status_dot.delete("dot")
        self.status_dot.create_oval(2, 2, 12, 12, fill=self.COLORS["amber"], outline="", tags="dot")
        self.status_label.configure(
            text="Issue Detected — Review Required",
            fg=self.COLORS["amber"],
        )

        # Populate issue card
        self.issue_title.configure(text=diagnosis.get("title", "Issue Detected"))
        self.issue_source.configure(
            text=f"Source: {diagnosis.get('source', 'Unknown')}  •  "
                 f"Detected: {datetime.now().strftime('%I:%M:%S %p')}  •  "
                 f"Severity: {diagnosis.get('severity', 'warning').upper()}"
        )
        self.issue_explanation.configure(text=diagnosis.get("explanation", ""))

        # Raw log
        raw = diagnosis.get("raw_text", "")
        self.raw_log_text.configure(state="normal")
        self.raw_log_text.delete("1.0", "end")
        self.raw_log_text.insert("1.0", raw if raw else "(No raw log available)")
        self.raw_log_text.configure(state="disabled")

        # Command
        cmd = diagnosis.get("repair_command", "")
        if cmd:
            self.cmd_label.configure(text=f"> {cmd}")
            self.approve_btn.configure(state="normal", bg=self.COLORS["btn_primary"])
        else:
            self.cmd_label.configure(text="(No automatic fix available)")
            self.approve_btn.configure(state="disabled", bg="#455a64")

        # Reset raw log visibility
        self.raw_log_visible = False
        self.raw_log_frame.pack_forget()
        self.raw_log_btn.configure(text="▸ Show raw log entry")

        # Show the card
        self.issue_frame.pack(fill="x", pady=(10, 0), before=self.chips_frame)

        self._add_activity(f"Issue displayed: {diagnosis.get('issue_id', 'unknown')}")

    def hide_issue(self):
        """Hide the issue card and return to healthy state."""
        self.current_diagnosis = None
        self.issue_frame.pack_forget()

        self.status_dot.delete("dot")
        self.status_dot.create_oval(2, 2, 12, 12, fill=self.COLORS["green"], outline="", tags="dot")
        self.status_label.configure(
            text="Monitoring — All Systems Healthy",
            fg=self.COLORS["green"],
        )

        self.healthy_frame.pack(fill="x", pady=20, before=self.chips_frame)

    # ── Raw Log Toggle ───────────────────────────────────────────────────

    def _toggle_raw_log(self):
        if self.raw_log_visible:
            self.raw_log_frame.pack_forget()
            self.raw_log_btn.configure(text="▸ Show raw log entry")
            self.raw_log_visible = False
        else:
            self.raw_log_frame.pack(fill="x", pady=(0, 8))
            self.raw_log_btn.configure(text="▾ Hide raw log entry")
            self.raw_log_visible = True

    # ── Button Handlers ──────────────────────────────────────────────────

    def _on_approve(self):
        """User approved the fix — execute the command."""
        if self.repair_running or not self.current_diagnosis:
            return

        cmd = self.current_diagnosis.get("repair_command", "")
        if not cmd:
            return

        self.repair_running = True
        self.approve_btn.configure(text="⟳  Running...", state="disabled", bg="#1565c0")
        self._add_activity(f"Executing: {cmd}")

        # Run in background thread
        thread = threading.Thread(target=self._execute_fix, args=(cmd,), daemon=True)
        thread.start()

    def _execute_fix(self, cmd: str):
        """Execute the repair in background, update GUI on main thread."""
        time.sleep(0.5)  # Brief pause for UX
        result = execute_repair_silently(cmd)
        self.root.after(0, self._on_fix_complete, result)

    def _on_fix_complete(self, result: Dict[str, Any]):
        """Handle fix completion on main thread."""
        self.repair_running = False

        if result.get("success"):
            self.issues_fixed += 1
            self.fixed_label.configure(text=f"Fixed: {self.issues_fixed}")

            success_msg = ""
            if self.current_diagnosis:
                success_msg = self.current_diagnosis.get("success_message", "Fix applied.")

            self._add_activity(f"✅ Fix successful: {success_msg}")
            self.approve_btn.configure(text="✓  Fixed!", bg=self.COLORS["green"])

            messagebox.showinfo("Fix Applied", f"🎉 {success_msg}")
            self.hide_issue()
        else:
            error = result.get("error", "Unknown error")
            self._add_activity(f"❌ Fix failed: {error}")
            self.approve_btn.configure(
                text="✓  Approve & Fix", state="normal",
                bg=self.COLORS["btn_primary"],
            )
            messagebox.showwarning(
                "Fix Didn't Work",
                f"The command returned an error:\n\n{error}\n\n"
                f"You may need to run as Administrator or try manually.",
            )

    def _on_dismiss(self):
        """User dismissed the issue."""
        self._add_activity("Issue dismissed by user")
        self.hide_issue()

    # ── Activity Log ─────────────────────────────────────────────────────

    def _add_activity(self, message: str):
        """Add a timestamped entry to the activity log."""
        ts = datetime.now().strftime("%H:%M:%S")
        self.activity_log.configure(state="normal")
        self.activity_log.insert("1.0", f"[{ts}]  {message}\n")
        # Trim to 200 lines max
        line_count = int(self.activity_log.index("end-1c").split(".")[0])
        if line_count > 200:
            self.activity_log.delete("200.0", "end")
        self.activity_log.configure(state="disabled")

    # ── Health Chip Updates ──────────────────────────────────────────────

    def update_health_chips(self, report: Dict[str, Any]):
        """Update the health status chips from a scan report."""
        dns = report.get("dns", {})
        net = report.get("internet", {})
        wifi = report.get("wifi", {})
        events = report.get("event_log_entries", [])

        self._update_chip(self.chip_dns, dns.get("ok", True))
        self._update_chip(self.chip_net, net.get("ok", True))

        wifi_ok = wifi.get("status") in ("connected", "unknown", None)
        self._update_chip(self.chip_wifi, wifi_ok)

        events_ok = len(events) == 0
        self._update_chip(self.chip_events, events_ok)

    # ── Queue Polling ────────────────────────────────────────────────────

    def _poll_queue(self):
        """Check the message queue every 500ms for updates from the watcher."""
        try:
            while True:
                msg = _gui_queue.get_nowait()
                msg_type = msg.get("type", "")

                if msg_type == "issue":
                    diagnosis = msg.get("data")
                    if diagnosis and not self.current_diagnosis:
                        self.show_issue(diagnosis)
                    elif diagnosis and self.current_diagnosis:
                        # Already showing an issue — log the new one
                        self._add_activity(
                            f"Additional issue queued: {diagnosis.get('issue_id', '?')}"
                        )

                elif msg_type == "status":
                    report = msg.get("data", {})
                    self.scan_count += 1
                    self.scan_label.configure(text=f"Scans: {self.scan_count}")
                    self.update_health_chips(report)

                elif msg_type == "activity":
                    self._add_activity(msg.get("message", ""))

        except queue.Empty:
            pass

        self.root.after(500, self._poll_queue)


# ─────────────────────────────────────────────────────────────────────────────
# SECTION 9: PERSISTENT DAEMON — WATCHER LOOP
# ─────────────────────────────────────────────────────────────────────────────

def run_pipeline_on_issue(issue_data: Dict[str, str]) -> Optional[Dict[str, Any]]:
    """
    Run the full agent pipeline on a detected issue.
    Returns the consumer diagnosis dict, or None if pipeline fails.
    """
    pipeline = build_healer_pipeline()
    state = SessionState()

    # Pre-set the issue data so agents can use it
    state.set("issue_data", issue_data)
    state.set("raw_event_log", issue_data.get("raw_text", ""))
    state.set("log_source", issue_data.get("source", "health_check"))

    final_state = pipeline.run(state)
    return final_state.get("consumer_diagnosis")


def watch_loop() -> None:
    """
    Persistent background watcher with TWO-TIER scanning:

      FAST scan (every 3 seconds): Ping + DNS only. Detects network outages
      nearly instantly — e.g., user opens Chrome offline, detected in ~3s.

      FULL scan (every 5th cycle = ~15 seconds): Event Logs + Wi-Fi adapter
      status + all fast checks. Catches app crashes, service failures, etc.

    Uses MD5 dedup to avoid re-alerting on the same error.
    """
    watcher_logger = logging.getLogger("Watcher")
    seen_issues: set = set()
    cycle_count = 0

    watcher_logger.info("Watcher started — fast scan every 3s, full scan every 15s")
    _gui_queue.put({"type": "activity", "message": "Health monitoring active (fast: 3s, full: 15s)"})

    while True:
        try:
            cycle_count += 1

            # Every 5th cycle → full scan; otherwise → fast scan
            is_full_scan = (cycle_count % 5 == 0)
            report = run_full_health_check(fast_only=not is_full_scan)

            # Send status update to GUI (always — even when healthy)
            _gui_queue.put({"type": "status", "data": report})

            issues = report.get("issues_found", [])

            if not issues:
                watcher_logger.debug("No issues found — system healthy")
            else:
                # Process the most severe issue first
                # Prioritize by 'priority' (highest first), then 'severity'
                issues.sort(key=lambda x: (
                    -x.get("priority", 0),
                    0 if x.get("severity") == "error" else 1
                ))
                top_issue = issues[0]

                # Dedup via hash
                issue_hash = hashlib.md5(
                    top_issue["raw_text"].encode()
                ).hexdigest()

                if issue_hash not in seen_issues:
                    seen_issues.add(issue_hash)
                    watcher_logger.info(
                        f"New issue: {top_issue['type']} "
                        f"(hash: {issue_hash[:12]}...)"
                    )

                    _gui_queue.put({
                        "type": "activity",
                        "message": f"⚡ Issue detected: {top_issue['type']} via {top_issue['source']}",
                    })

                    # Run the pipeline
                    diagnosis = run_pipeline_on_issue(top_issue)
                    if diagnosis:
                        _show_notification(diagnosis)
                        _gui_queue.put({"type": "issue", "data": diagnosis})
                    else:
                        _gui_queue.put({
                            "type": "activity",
                            "message": "Pipeline failed to produce diagnosis",
                        })
                else:
                    watcher_logger.debug(f"Known issue skipped: {issue_hash[:12]}")

            # Evict old hashes periodically (keep last 100)
            if len(seen_issues) > 100:
                seen_issues.clear()
                watcher_logger.info("Cleared issue hash cache")

        except Exception as exc:
            watcher_logger.error(f"Watcher error: {exc}")
            _gui_queue.put({
                "type": "activity",
                "message": f"Watcher error: {exc}",
            })

        # Fast 3-second interval — network issues detected nearly instantly
        time.sleep(3)


def _show_notification(diagnosis: Dict[str, Any]):
    """Show a native OS notification for the detected issue."""
    title = diagnosis.get("title", "System Issue")
    try:
        if sys.platform == "win32" and WIN_TOAST_AVAILABLE:
            ToastNotifier().show_toast(title, "Click Fix It to resolve", duration=8, threaded=True)
        elif sys.platform == "darwin":
            subprocess.run(
                ["osascript", "-e", f'display notification "Click to fix" with title "{title}"'],
                capture_output=True, timeout=5,
            )
        elif sys.platform == "linux":
            subprocess.run(["notify-send", title, "System issue detected"], capture_output=True, timeout=5)
    except Exception:
        pass  # Notifications are best-effort


# ─────────────────────────────────────────────────────────────────────────────
# SECTION 10: APPLICATION ENTRY POINT
# ─────────────────────────────────────────────────────────────────────────────

def main():
    """
    Entry point — starts the watcher daemon and the dashboard GUI.
    The watcher runs in a background thread; the GUI runs on the main thread.
    """
    logger.info("=" * 70)
    logger.info("  AUTONOMOUS CONSUMER SYSTEM RECOVERY UTILITY  v2.0")
    logger.info(f"  Platform: {sys.platform}")
    logger.info(f"  ADK Available: {ADK_AVAILABLE}")
    logger.info(f"  Python: {sys.version.split()[0]}")
    logger.info("=" * 70)

    # Start the watcher daemon thread
    watcher_thread = threading.Thread(target=watch_loop, daemon=True)
    watcher_thread.start()
    logger.info("Watcher daemon started")

    # Create the dashboard GUI on the main thread
    root = tk.Tk()
    dashboard = SystemDashboard(root)
    logger.info("Dashboard GUI launched")

    root.mainloop()
    logger.info("Shutdown. Goodbye!")


# ─────────────────────────────────────────────────────────────────────────────
# EXECUTION GATE
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    main()
