from auteur import mcp_server


def test_initialize_and_list(proj):
    s = mcp_server.Session(str(proj.root))
    init = mcp_server.handle(s, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init["result"]["serverInfo"]["name"] == "auteur"
    assert mcp_server.handle(s, {"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    tools = mcp_server.handle(s, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]
    names = {t["name"] for t in tools}
    assert {"status", "render", "assemble", "check"} <= names
    assert "approve" not in names  # the agent cannot approve spend unless the human enables it


def test_tool_error_is_returned_not_raised(proj):
    s = mcp_server.Session(str(proj.root))
    r = mcp_server.handle(s, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                              "params": {"name": "get", "arguments": {"kind": "shot", "id": "missing"}}})
    assert r["result"]["isError"] is True


def test_status_tool(proj):
    s = mcp_server.Session(str(proj.root))
    r = mcp_server.handle(s, {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                              "params": {"name": "status", "arguments": {}}})
    assert "Test Film" in r["result"]["content"][0]["text"]
