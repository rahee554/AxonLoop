"""`axonloop mcp`: the AxonLoop MCP server on stdio (register it with `.mcp.json`; see protocols/commands.md)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'core'))
if __name__ == '__main__':
    import mcp_server
    mcp_server.serve()
