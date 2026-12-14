"""`axonloop mcp`: the AxonLoop MCP server on stdio (register it with `.mcp.json`; see protocols/commands.md)."""
if __name__ == '__main__':
    from axonloop.core import mcp_server
    mcp_server.serve()
