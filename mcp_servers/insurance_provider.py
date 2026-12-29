"""Local, synthetic provider. No real policy data or external submission."""

from mcp.server.fastmcp import FastMCP

server = FastMCP("PolicyLens sample provider")


@server.tool()
def claim_checklist() -> dict[str, object]:
    """Return the simulated provider's claim preparation checklist."""
    return {
        "items": ["Itemized receipt", "Service date", "Benefit statement"],
        "simulated": True,
    }


@server.tool()
def sample_quote() -> dict[str, object]:
    """Illustrative plan price in CAD for UI testing."""
    return {"monthly_cad": 49, "simulated": True}


@server.tool()
def sample_eligibility() -> dict[str, object]:
    """Illustrative eligibility requirements."""
    return {"criteria": "Demo accounts only", "simulated": True}


@server.tool()
def sample_status() -> dict[str, object]:
    """Fixed status for the synthetic example claim."""
    return {"status": "Pending review", "simulated": True}


if __name__ == "__main__":
    server.run(transport="stdio")
