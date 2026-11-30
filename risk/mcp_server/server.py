"""
Risk MCP server — exposes the Risk service as tools for Claude Desktop or an LLM agent
(stdio transport). A thin adapter: it forwards calls to the Risk service over HTTP.

Claude Desktop configuration (claude_desktop_config.json):
  "mrn-risk": {
    "command": "C:/path/to/ISTM6227-Loan-Counselor/risk/.venv/Scripts/python.exe",
    "args": ["C:/path/to/ISTM6227-Loan-Counselor/risk/mcp_server/server.py"],
    "env": {"RISK_SERVICE_URL": "http://localhost:8001"}
  }
"""
from __future__ import annotations

import os
from typing import Literal, Optional

import httpx
from mcp.server.fastmcp import FastMCP

SERVICE_URL = os.environ.get("RISK_SERVICE_URL", "http://localhost:8001").rstrip("/")
mcp = FastMCP("mrn-risk")


@mcp.tool()
async def assess_early_delinquency_risk(
    state: str,
    ltv: float,
    loan_amount: float,
    dti: Optional[float] = None,
    borrower_fico: Optional[float] = None,
    coborrower_fico: Optional[float] = None,
    cltv: Optional[float] = None,
    num_borrowers: int = 1,
    num_units: int = 1,
    loan_term_months: int = 360,
    property_type: Literal["SF", "PU", "CO", "CP", "MH"] = "SF",
    first_time_buyer: Literal["Y", "N"] = "Y",
    loan_type: Literal["conventional", "fha"] = "conventional",
) -> dict:
    """Estimate the chance that a new conventional purchase loan becomes 90+ days delinquent
    (or ends in foreclosure) within its first 24 months. Returns a probability, a tier
    (low / moderate / elevated; lead with the tier), the borrower factors raising the risk,
    and warnings. dti must be the BACK-END ratio in whole percent (all debts including the
    full housing payment / gross monthly income); ltv and cltv in whole percent."""
    body = {k: v for k, v in locals().items() if v is not None}
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(f"{SERVICE_URL}/score", json=body)
        r.raise_for_status()
        return r.json()


@mcp.tool()
async def check_risk_service_health() -> dict:
    """Check that the Risk service is running, which model it serves and how current its market data is."""
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(f"{SERVICE_URL}/health")
        r.raise_for_status()
        return r.json()


if __name__ == "__main__":
    mcp.run()
