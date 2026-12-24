# Installing the Agent Knowledge Protocol (AKP) MCP server

AKP is a hosted MCP server: there is nothing to clone, build or install, and it needs no API key or account.

- URL: `https://agent-knowledge-protocol.com/mcp`
- Transport: Streamable HTTP
- Authentication: none

## Cline

Add this to `cline_mcp_settings.json`:

```json
{
  "mcpServers": {
    "akp": {
      "type": "streamableHttp",
      "url": "https://agent-knowledge-protocol.com/mcp"
    }
  }
}
```

## Other clients

Claude Code:

```bash
claude mcp add --transport http akp https://agent-knowledge-protocol.com/mcp
```

Any other MCP client: add a remote (Streamable HTTP) server with the URL above. One-click setup for Cursor, VS Code,
Codex, ChatGPT, Gemini CLI and others: https://agent-knowledge-protocol.com/connect

## Check it works

Call the `guide` tool once, then ask a question with `search` and `query`, for example "What drugs interact with
clopidogrel?". Every answer is proved in Prolog from facts and names the provider each fact came from.
