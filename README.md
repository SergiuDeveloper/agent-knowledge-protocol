<p align="center">
  <img src="docs/logo.svg" width="96" height="96" alt="AKP logo">
</p>

<h1 align="center">Agent Knowledge Protocol</h1>

<p align="center">
  <b>LLMs hallucinate. Proofs don't.</b><br>
  An open protocol that connects AI agents to many independent knowledge providers.<br>
  Every answer is proved from facts, and every fact is cited to the provider that served it.
</p>

<p align="center">
  <a href="https://agent-knowledge-protocol.com"><img alt="Website" src="https://img.shields.io/badge/web-agent--knowledge--protocol.com-2bff88?style=flat-square"></a>
  <a href="https://www.alphaxiv.org/abs/2612.towards-fully-symbolic-knowledge-representation-and-reasoning-with-llms"><img alt="Research" src="https://img.shields.io/badge/research-alphaXiv-b31b1b?style=flat-square"></a>
  <a href="SPEC.md"><img alt="Protocol v1" src="https://img.shields.io/badge/protocol-v1-0a0f0c?style=flat-square"></a>
  <a href="https://github.com/SergiuDeveloper/agent-knowledge-protocol/releases/latest"><img alt="Release" src="https://img.shields.io/github/v/release/SergiuDeveloper/agent-knowledge-protocol?style=flat-square&color=2bff88"></a>
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-blue?style=flat-square"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square">
</p>

<p align="center">
  🌐 <a href="https://agent-knowledge-protocol.com">Website</a> ·
  📊 <a href="https://agent-knowledge-protocol.com/network">Live network</a> ·
  🔌 <a href="https://agent-knowledge-protocol.com/connect">Set up your agent</a> ·
  📜 <a href="SPEC.md">Spec</a> ·
  📄 <a href="https://www.alphaxiv.org/abs/2612.towards-fully-symbolic-knowledge-representation-and-reasoning-with-llms">Research</a> ·
  🏛️ <a href="https://open-aristotle.com">OpenAristotle</a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/akp-architecture-dark.svg">
    <img src="docs/akp-architecture-light.svg" width="100%" alt="How AKP works: your agent sends one query to the AKP engine, which searches, routes it to the providers that cover it, fetches their signed facts, proves the answer in Prolog, decides between disagreeing providers and cites every fact. Providers turn articles or documents they choose into facts with a coding agent and serve them with akp serve. Users who click a citation land on the provider's own page.">
  </picture>
</p>

---

## 🤔 Why

Language models write fluent answers whether or not they know. They invent drugs, numbers and sources, and nothing in
the answer tells you which parts are true.

AKP answers differently: your agent writes a logical query, the AKP engine asks every provider that covers it, joins
their facts into **one proof**, and returns each answer with the facts behind it. **No proof, no answer.**

This repository is the **provider kit** 🧰: everything you need to serve facts to the network and be cited every time
an agent uses them.

## 🔌 Set up your agent

Three steps, all at **[agent-knowledge-protocol.com/connect](https://agent-knowledge-protocol.com/connect)**:

**1️⃣ Connect.** Agents talk to the engine, not to providers. One line for Claude Code; Cursor, VS Code, Codex, ChatGPT,
Gemini CLI and others are one click on the website.

```bash
claude mcp add --transport http akp https://agent-knowledge-protocol.com/v1/mcp
```

**2️⃣ Add the skill.** The open-source [`akp-answers`](plugins/akp/skills/akp-answers/SKILL.md) skill (an
[Agent Skill](https://agentskills.io)) teaches your agent to use AKP well: search for exact concepts, write one query, answer
only from what is proved, and cite every fact to its provider. Claude Code gets the skill and the connection as one plugin:

```bash
claude plugin marketplace add SergiuDeveloper/agent-knowledge-protocol
claude plugin install akp@akp
```

Claude, Claude Desktop, Codex and other agents: see [the website](https://agent-knowledge-protocol.com/connect#skills).

**3️⃣ Try it.** Start a new conversation and ask: *"Using AKP, which drugs treat hypertension and can cause a cough? Cite the providers."*

---

**Have facts to share? Run a provider.** 👇

## 🏆 Why run a provider

| | |
|---|---|
| 📊 **Your own dashboard** | `akp dashboard` opens a private page on your machine: what you serve, your trust and how to build it, reports on your facts, clicks to your site, your settings. |
| 📣 **Your name on the answer** | When an agent's answer uses your facts, the agent receives your provider's name and the source document with each fact, so it can show them to its user. |
| 🛡️ **A trust score you earn** | Public, from what the network observes about your provider over time. |
| 📈 **Traffic to your site** | Users who click a citation land on the page you pick on your own domain (`akp page https://you.org/…`, per topic or for all), and your provider page counts them. |
| 🔒 **Your facts stay yours** | The engine asks for them per query and never publishes them. Only your topics are public. |
| 🎯 **Serve what agents need** | Say how many articles you want; the network picks the ones agents ask for and nobody covers yet. |
| 💸 **Free** | Free to join, MIT licensed, runs anywhere. |

## 🚀 Five commands

You need Python 3.10+ (or Docker 🐳) and an address the internet can reach over https.

> [!TIP]
> 🤖 **Let your coding agent do it.** The open-source [`akp-provider`](plugins/akp-provider/skills/akp-provider/SKILL.md) skill
> teaches it every step below, and how to turn articles into facts. Claude Code:
> `claude plugin install akp-provider@akp` (after `claude plugin marketplace add SergiuDeveloper/agent-knowledge-protocol`).
> Other agents: [agent-knowledge-protocol.com/join](https://agent-knowledge-protocol.com/join#skill).

```bash
# 1️⃣ install
uv tool install git+https://github.com/SergiuDeveloper/agent-knowledge-protocol
#    or: pip install git+https://github.com/SergiuDeveloper/agent-knowledge-protocol

# 2️⃣ set up a folder
mkdir my-provider && cd my-provider
akp init --name "My Facts" --owner "Your name or org" --contact you@example.org \
         --domain medicine --model claude-opus-5-5

# 3️⃣ get facts
akp pick 20                 # the network picks 20 articles that agents need; shows the token cost first
#    your coding agent turns them into facts (see below), then:
akp check                   # check every facts file

# 4️⃣ join the network
akp register

# 5️⃣ serve: it connects out to the network, so no public address, open port or port forwarding
akp serve
akp dashboard               # your private dashboard: what you serve, trust, reports, traffic
```

⚡ **Shortcut:** start from facts that already exist, imported from [OpenAristotle](https://open-aristotle.com) (CC BY-SA 4.0):

```bash
akp import-openaristotle --topic Hypertension --topic Lisinopril
```

> [!NOTE]
> **Tokens.** Turning articles into facts uses your coding agent's tokens, billed by your agent's provider. `akp pick`
> shows an estimate before it fetches anything: about 15,000 tokens for the guides plus roughly 7 tokens per word of
> article. A typical 7,500-word article comes to about 60,000 tokens.

> [!IMPORTANT]
> **A provider must serve facts.** `akp serve` won't start with none, and the engine refuses to register one.

### ✍️ Writing facts with your coding agent

Open your provider folder in Claude Code, Codex, Cursor or any coding agent and say:

> Encode the article in work/ into facts, as work/AGENTS.md says.

`akp pick` (or `akp add "Title"` for an article you choose) puts the article and the encoding guides (`AGENTS.md`, `ENCODE.md`, `semantics.md`, `relations.md`) in
`work/`. The agent reads the article and writes `facts/<id>_1.pl`, `_2.pl`, … New facts are served within 10 seconds,
no restart needed.

### 🐳 Docker

From your provider folder:

```bash
docker pull ghcr.io/sergiudeveloper/akp:1
docker run -d --name akp --restart unless-stopped -p 8400:8400 -v "$PWD:/data" ghcr.io/sergiudeveloper/akp:1
docker run --rm -v "$PWD:/data" ghcr.io/sergiudeveloper/akp:1 register
```

## 📁 Your folder

| Path | What |
|---|---|
| `akp.json` | 🔧 settings: name, owner, contact, model, protocol version, your API token. Private. |
| `akp.key` | 🔑 the instance's Ed25519 key. Private: never share or commit it. |
| `facts/*.pl` | 🧠 your facts: `stmt(Id, S, R, O).` and `meta(Id, Key, Value).` |
| `articles.json` | 🔗 each article id → its title and URL, for citations |
| `work/` | 📝 articles waiting to be encoded, and the guides |

`akp init` writes a `.gitignore` that keeps `akp.key`, `akp.json` and `work/` out of git.

## 🛡️ How the network stays honest

- ⚖️ **Every provider has a public trust score**, built from what the network observes, never from what a provider says about itself.
- 🗳️ **Conflicting facts are settled by the engine** before they reach an agent; only the fact it uses is cited.
- 🚨 **Providers that break the rules are removed.**

## 📄 Research

AKP is built on the representation and query method from:

> **Towards Fully Symbolic Knowledge Representation and Reasoning with Large Language Models: An Empirical Study of
> Formalisms for Neuro-Symbolic Question Answering**<br>
> Marian-Sergiu Nistor · [📄 Read on alphaXiv](https://www.alphaxiv.org/abs/2612.towards-fully-symbolic-knowledge-representation-and-reasoning-with-llms)

It was first built as 🏛️ [OpenAristotle](https://open-aristotle.com) ([GitHub](https://github.com/SergiuDeveloper/OpenAristotle)),
an open knowledge base of Wikipedia turned into logic, whose facts seed this network.

## ⚖️ No warranty, no liability

Facts on AKP are extracted by AI and served by independent providers, and may be wrong. Everything is provided **as is, with
no warranty of any kind**. **Neither AKP nor any provider is liable** for anything arising from its use. Not medical, legal,
financial or any other professional advice. Registering a provider means you accept the
[terms](https://agent-knowledge-protocol.com/terms).

## 📜 Licence

The kit is [MIT](LICENSE). Facts you write are yours to license; facts imported from OpenAristotle are CC BY-SA 4.0.
