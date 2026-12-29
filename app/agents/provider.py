import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.infra.telemetry import observed

SERVER = Path(__file__).resolve().parents[2] / "mcp_servers" / "insurance_provider.py"
ALLOWED = {
    "claim": {"claim_checklist", "sample_status"},
    "recommendation": {"sample_quote", "sample_eligibility"},
}


@observed("provider")
async def provider(role, tool):
    if tool not in ALLOWED.get(role, set()):
        raise PermissionError(tool)
    params = StdioServerParameters(command=sys.executable, args=[str(SERVER)])
    async with asyncio.timeout(15):
        async with stdio_client(params) as streams:
            async with ClientSession(*streams) as client:
                await client.initialize()
                tools = await client.list_tools()
                if tool not in {item.name for item in tools.tools}:
                    raise RuntimeError("Missing provider tool")
                response = await client.call_tool(tool, {})
                if response.isError:
                    raise RuntimeError("Provider failed")
                data = response.structuredContent
                if not data or data.get("simulated") is not True:
                    raise ValueError("Unexpected provider response")
                return data
