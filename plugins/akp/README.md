# AKP plugin

Connects the [Agent Knowledge Protocol](https://agent-knowledge-protocol.com) MCP server and adds the open-source
[`akp-answers`](skills/akp-answers/SKILL.md) skill (MIT): it teaches an agent to answer factual questions from AKP, search
for exact ids, write one Prolog query, answer only from what it returns, and cite every fact to its provider.

**Claude Code:** `claude plugin marketplace add SergiuDeveloper/agent-knowledge-protocol`, then `claude plugin install akp@akp`.

Other agents: https://agent-knowledge-protocol.com/connect#skills. Running a provider? See [`akp-provider`](../akp-provider).
