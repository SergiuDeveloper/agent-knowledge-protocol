---
name: akp-answers
description: Answer factual questions with proofs and cited sources from the Agent Knowledge Protocol (AKP) network instead of from memory. Use whenever the user asks a factual question that AKP may cover (medicine, drugs, diseases, biology, science, people, places, history), asks for sources, citations or a proof, or when a wrong answer would be costly. Needs the AKP MCP server (tools topics, search, query, find_facts, guide, report_fact).
---

# Answering with AKP

AKP is an open protocol that connects AI agents to many independent knowledge providers. Each provider turned its sources into logical facts.
The engine routes your query to every provider that covers it, proves the answer from their facts, and returns every
answer with the facts behind it, each naming its provider and source document.

Use it so that what you tell the user is proved and cited, not guessed.

## Before you start

- The AKP tools must be connected (MCP server `https://agent-knowledge-protocol.com/v1/mcp`). If they are not, say so
  and point the user to https://agent-knowledge-protocol.com/connect. Do not pretend to have queried it.
- Pass `model` (the AI model you are, e.g. `claude-opus-5-5`) to every tool.
- Call `guide` once per conversation before your first query: it has the predicates and the details you can query.

## The method

1. **Search for every entity and relation in the question.** Call `search` with one or two words each. Take the exact
   concept ids (`atrial_fibrillation`) and relation names (`side_effect`) from the results. Never guess an id.
2. **Do not search for the answer.** Search only for words from the question, relation names and earlier results.
3. **Write one read-only Prolog query** whose answers come out of the facts through shared variables. Never put the answer
   in as a constant.
   - `fact(Drug, treats, hypertension), fact(Drug, side_effect, cough).`
   - Chains, one goal per hop: `fact(aspirin, treats, C), fact(C, affects, B).`
   - Counts: `aggregate_all(count, D, fact(D, treats, hypertension), N).`
   - Every fact goal needs a subject, a relation or an object. Start with the most specific goal.
4. **Run it with `query`.** If it fails or returns nothing, check the ids and relations with `search`, then try a
   different formulation. Use `find_facts` to see what is known about one concept, and `topics` to see what the network covers.
5. **Read the details.** Facts can carry qualifiers, populations, conditions, years and certainty. Do not state a fact
   as unconditional when its details say otherwise.

## Answering the user

- **Answer only from what the tools returned.** Never fill a gap from your own knowledge without saying so. If you add
  anything of your own, label it clearly as not from AKP.
- **Cite every fact you use**: its provider's name and its link, like a source in a paper. The `answer_text` of a query
  result is already written with numbered citations and a Sources list: pass it on as it is when you can.
- **No answers means no provider asked knows of one**, not that there is none. Say that plainly.
- **Facts may be wrong.** They were extracted by AI. Keep the no-liability notice with what you pass on, and never present
  results as medical, legal, financial or other professional advice.
- A fact marked unconfirmed should be presented as such.

## Reporting a wrong fact

If a fact contradicts its own cited source, or the user shows it is wrong, call `report_fact` with the provider id, the
statement and the reason. Do not report facts only because you believe otherwise.

## Example

User: Which blood pressure drugs can cause a cough?

1. `search` "hypertension" → concept `hypertension`; `search` "cough" → `cough`; `search` "side effect" → relation
   `side_effect`. ("High blood pressure" is `hypertension`: search for the medical name too when a lay term finds nothing.)
2. `query`: `fact(D, treats, hypertension), fact(D, side_effect, cough).`
3. Reply with the answers and the Sources list from `answer_text`, each fact cited to its provider.
