"""MCP tools for approved AI agents.

    PRIVAI_URL=https://privai.bank.local PRIVAI_API_KEY=pvg_... python -m app.mcp_server

A thin client of the REST API: it holds an agent key and nothing else, so an
agent can do exactly what that key's AGENT role allows. There is no tool that
returns an original value; ``request_detokenization`` only asks a person."""
from __future__ import annotations

import logging
import os
from typing import Any

import httpx
from mcp.server import MCPServer

logging.getLogger("httpx").setLevel(logging.WARNING)
mcp = MCPServer("privai-guard", instructions=(
    "Protects institutional data before an AI sees it. Call tokenize_data first, then execute_approved_ai_task with the job_id. "
    "Tokens such as PERSON_7K2M9QXA stand for people; never try to work out who they are."))


def _api(method: str, path: str, **kw) -> Any:
    ca = os.environ.get("PRIVAI_CA_FILE")
    with httpx.Client(base_url=os.environ.get("PRIVAI_URL", "http://localhost:8080"), timeout=120, trust_env=False,
                      verify=ca or True, headers={"authorization": f"Bearer {os.environ['PRIVAI_API_KEY']}"}) as c:
        r = c.request(method, "/api/v1" + path, **kw)
    if r.status_code >= 400:
        try:
            msg = r.json()["detail"]["message"]
        except Exception:
            msg = f"PrivAI answered with an error ({r.status_code})"
        return {"error": msg}
    return r.json()


@mcp.tool()
def scan_data(data: Any) -> Any:
    """Find sensitive information in text or records. Returns types and locations with masked examples."""
    return _api("POST", "/discovery/scan", json={"data": data})


@mcp.tool()
def assess_risk(source: Any, purpose: str = "MONTHLY_REPORT", provider: str = "builtin") -> Any:
    """Calculate sensitivity before and after protection, without storing anything."""
    return _api("POST", "/risk/assess", json={"source": source, "purpose": purpose, "provider": provider})


@mcp.tool()
def tokenize_data(source: Any, purpose: str = "MONTHLY_REPORT", provider: str = "builtin", instructions: str = "") -> Any:
    """Protect data under the active policy. Returns the safe version, the decision and a job_id."""
    return _api("POST", "/tokenization/transform", json={"source": source, "purpose": purpose, "provider": provider, "instructions": instructions})


@mcp.tool()
def get_policy() -> Any:
    """Read the active policy: which data is kept, tokenised, removed or blocked."""
    return _api("GET", "/policies/active")


@mcp.tool()
def execute_approved_ai_task(job_id: str, model: str = "", wait_seconds: int = 60) -> Any:
    """Run the AI task for data that tokenize_data already approved, and return the inspected report."""
    import time
    job = _api("POST", "/ai/execute", json={"task_id": job_id, "model": model})
    end = time.monotonic() + min(wait_seconds, 600)
    while "error" not in job or not job["error"]:
        if job.get("status") not in ("QUEUED", "RUNNING") or time.monotonic() > end:
            break
        time.sleep(1)
        job = _api("GET", f"/ai/jobs/{job['id']}")
    for a in job.get("artifacts", []):
        if a["release"] == "AVAILABLE":
            job["report"] = _api("GET", f"/artifacts/{a['id']}").get("report")
    return job


@mcp.tool()
def inspect_artifact(job_id: str, text: str) -> Any:
    """Check text you wrote about a protected task for anything that should not be released."""
    return _api("POST", "/artifacts/inspect", json={"task_id": job_id, "text": text})


@mcp.tool()
def request_detokenization(job_id: str, tokens: list[str], reason: str) -> Any:
    """Ask a reviewer to let a person restore these tokens. The values are never returned to you."""
    return _api("POST", "/tokenization/detokenize/request", json={"task_id": job_id, "tokens": tokens, "reason": reason})


if __name__ == "__main__":
    mcp.run()
