# Setup prompt

Open this folder in Claude Code, Codex or Cursor on a machine with the Catalyst CLI, and paste this:

```text
Deploy this MCP server to my own Catalyst by Zoho project. Read README.md and AGENTS.md first.

1. Check that the Catalyst CLI is installed and that I am logged in. If not, tell me what to run.
2. Show me my Catalyst projects and ask which one to use. Do not pick one yourself.
3. Run catalyst init for that project. Keep the existing catalyst.json.
4. Create the StockPart table exactly as in README.md, and clear the App User permissions. If you cannot do that, give me the steps for the console and wait. Check with me that part_no is a unique column.
5. Make a Python 3.13 virtual environment, run pip install --no-deps -r requirements-dev.txt and then python -m pytest. Stop if a test fails.
6. Ask me to run the token command from README.md in my own terminal and to keep the token in my password manager. I give you only the hash. Copy mcp_app/app-config.example.json to mcp_app/app-config.json and put the hash in MCP_TOKEN_SHA256. Never ask me for the token.
7. Tell me what will be deployed and where, and ask me before you run, with the virtual environment active: catalyst deploy --only appsail:python-mcp-server
8. After the deploy, call /health, then POST /mcp without a token (it must answer 401).
9. Give me the MCP address and the setup for my client from README.md, with a placeholder for the token.
```
