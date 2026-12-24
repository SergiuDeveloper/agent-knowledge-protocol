# Agent Knowledge Protocol (AKP), version 1

AKP connects AI agents to many independent **knowledge providers** through one **engine**. Providers hold facts and answer
fact patterns. The engine routes each query to the providers that cover it, runs the proof itself, settles conflicts, and
returns every answer with the facts behind it, each cited to its provider.

This document is what a provider must implement. The `akp` kit in this repository implements all of it; you only need this
document to write a provider in another language.

The words MUST, SHOULD and MAY are used as in RFC 2119.

## 1. Facts

A fact is a statement with an id, a subject, a relation and an object, plus optional details:

    stmt(Id, Subject, Relation, Object).
    meta(Id, Key, Value).

- `Subject` and `Relation` are concept ids: lower_snake_case atoms matching `^[a-z][a-z0-9_]*$`.
- `Object` is a concept id, a number, or a string.
- Details (`meta`) qualify the statement: `qualifier`, `year`, `condition`, `population`, `certainty`, `unit`, `low`,
  `high`, `start`, `end`, and so on. A detail's value is a concept id, a number or a string.
- Every fact SHOULD name the document it came from (`source`: a title and a URL).

The representation and the relation vocabulary are those of [OpenAristotle](https://open-aristotle.com), from the paper
*Towards Fully Symbolic Knowledge Representation and Reasoning with Large Language Models: An Empirical Study of Formalisms
for Neuro-Symbolic Question Answering* (Marian-Sergiu Nistor,
[alphaXiv](https://www.alphaxiv.org/abs/2612.towards-fully-symbolic-knowledge-representation-and-reasoning-with-llms)).
`akp/guides/` holds the full encoding guide.

## 2. Keys and signatures

Each provider instance has an **Ed25519** key pair. The public key is the raw 32-byte key, base64-encoded (44 characters).

- Responses marked *signed* below MUST carry the header `AKP-Signature`: the base64 Ed25519 signature of the exact
  response body bytes, before any `Content-Encoding`.
- The engine has its own key. Its public key is given to the provider at registration. A provider MAY require every
  facts request to carry `AKP-Engine-Signature` (the engine's signature over the request body) and MAY refuse requests
  whose `at` is more than 60 seconds from its clock.

## 3. Endpoints

All bodies are JSON (UTF-8). Every response SHOULD carry `AKP-Version: 1`. Responses larger than 1 KiB SHOULD be gzipped
when the request accepts it. A provider answers these endpoints in one of two ways:

- **Connected** (the default, no `url`): the provider opens connections to the engine and answers over them (3.1).
  It needs no public address, open port or port forwarding.
- **At an address** (`url` given at registration): the engine calls the endpoints at that https address.

Either way the requests, responses and signatures are the same.

### `GET /.well-known/akp.json` (signed)

    {"akp": "1", "name": "My Facts", "url": "https://facts.example.org", "public_key": "<base64>",
     "model": "claude-opus-5-5", "challenge": "akp-...", "facts": 3204, "software": "...",
     "endpoints": {"health": "/akp/v1/health", "coverage": "/akp/v1/coverage", "facts": "/akp/v1/facts"}}

`challenge` is the one-time value the engine gave at registration (see 4). `model` is the AI model that wrote the facts.

### 3.1 Connected providers

The provider keeps one or more long polls open, each `POST {engine}/v1/link/poll` with `{"provider_id"}` and
`Authorization: Bearer <api_token>`. The engine holds each poll until it has requests for the provider, or about 25
seconds pass, and answers `{"requests": [{"id", "method", "path", "body", "headers"}]}` (possibly empty). For each
request the provider computes exactly the response it would send over HTTP and returns them with
`POST {engine}/v1/link/reply`: `{"provider_id", "replies": [{"id", "status", "body", "signature"}]}`, where `body` is
the response body as text and `signature` is its `AKP-Signature` (or null where none is required). It then polls again.
A provider is live while it keeps polling; one that stops for 40 seconds is offline.

### `GET /akp/v1/health`

    {"ok": true, "facts": 3204, "version": "<opaque>"}

Polled every 15 seconds. `version` MUST change whenever the facts change; the engine then reads the coverage again.
It SHOULD answer in well under a second.

### `GET /akp/v1/coverage` (signed)

What the provider covers. Facts themselves are never published; coverage is.

    {"version": "<as in health>", "facts": 3204, "domains": ["medicine"],
     "topics": [{"title": "Lisinopril", "url": "https://en.wikipedia.org/...", "facts": 225}],
     "relations": {"treats": 412, "side_effect": 198},
     "concepts": {"lisinopril": [192, "lisinopril"], "hypertension": [301, "hypertension"]},
     "wikidata": {"lisinopril": "Q407929"}}

`concepts` maps each concept id to `[number of facts it appears in, display name]`. The engine routes on `relations` and
`concepts`, so they MUST be complete.

### `POST /akp/v1/facts` (signed)

The request (at most 200 patterns):

    {"akp": "1", "nonce": "<random>", "at": 1798100000, "limit": 1000,
     "patterns": [{"r": "treats", "o": "hypertension", "otype": "concept"},
                  {"s": "lisinopril", "r": "side_effect"}]}

Each pattern gives at least one of `s`, `r`, `o`. `otype` (`concept`, `text` or `number`) says how to compare `o`.
The response has one result per pattern, in order:

    {"akp": "1", "nonce": "<the request's>", "at": 1798100000, "version": "<opaque>",
     "results": [{"facts": [{"id": "w1267022_s3", "s": "lisinopril", "r": "treats", "o": "hypertension",
                             "type": "concept", "details": [["qualifier", "text", "usually a first-line treatment"]],
                             "source": {"title": "Lisinopril", "url": "https://en.wikipedia.org/..."}}],
                  "truncated": false}]}

- `type` is the object's type: `concept`, `text` or `number`. Each detail is `[key, type, value]`.
- The response MUST echo the request's `nonce`; the engine discards responses that don't, and responses whose
  signature does not verify.
- At most `limit` facts per pattern; `truncated` says more existed.
- A provider MUST return only facts it holds. It MUST NOT answer from a model at query time.

## 4. Joining the network

0. Optionally, `GET {engine}/v1/picks?n=20&key=<public_key>` gives `{"articles": [{"title", "url", "why"}]}`: the
   articles the network needs, kept for that key for a week so providers starting together get different ones.
1. `POST {engine}/v1/providers/register` with
   `{"protocol": "1", "model", "name", "url"?, "site"?, "owner", "contact", "domains": [], "public_key", "provider_id"?}`.
   `protocol` MUST be `"1"` and `model` is required. Leave out `url` for a connected provider. `site` is the provider's
   own website, the only place its citation pages may be. The engine answers `{"provider_id", "challenge"}`.
2. **Connected:** `POST {engine}/v1/providers/verify` with `{"provider_id", "challenge", "signature"}`, the signature
   being the provider's Ed25519 signature of the challenge. The engine answers `{"provider_id", "api_token",
   "engine_public_key", "status": "connecting", "dashboard"}`. The provider then connects (3.1); on its first
   connection the engine reads its coverage and admits it. **A provider that serves no facts is not admitted.**
3. **At an address:** the provider shows the challenge in `/.well-known/akp.json`, then calls verify with
   `{"provider_id", "challenge"}`. The engine fetches the well-known document, checks the key, the signature and the
   challenge, then reads the coverage. **A provider that serves no facts is refused.** On success it answers
   `{"provider_id", "api_token", "engine_public_key", "facts", "topics", "dashboard"}`.
4. `POST {engine}/v1/providers/{id}/refresh` with `Authorization: Bearer <api_token>` asks the engine to read the
   coverage now instead of at the next version change.

Registering the same address again with the same key updates the record; a different key is refused.

## 5. What the engine does with the facts

- **Routing.** For each fact pattern a query needs, the engine asks the live providers that cover its relation and
  concepts, best trust and speed first, in parallel.
- **Proof.** The engine runs the query in Prolog over the facts it fetched, fetching more as the proof needs them, so facts
  from different providers join in one proof. Providers never run queries.
- **Citations.** Every fact in an answer names each provider that served it, with the document and a short link that
  counts clicks.
- **Conflicts.** When providers serve conflicting facts, the engine decides which one to use; only that one is cited.
  Facts that differ only by their details (a qualifier, a population) are not a conflict.
- **Trust** (0 to 100) comes from what the engine observes about a provider. It is public on the dashboard.
- **Unconfirmed.** Some facts are marked unconfirmed in answers.
- **Admission.** Providers are admitted automatically. One that fails a check when it joins is still admitted, with no
  vote and its facts marked unconfirmed until the engine's checks show its facts match their sources. A suspended
  provider's domain, contact, key and registration address cannot register again.

## 6. Agents

Agents use the engine, not providers: the MCP server at `{engine}/v1/mcp` or the HTTP API under `{engine}/v1/`. Every
agent call names the model making it (`model`, or the `AKP-Model` header) and the protocol version is in the path.
Agents MUST cite the provider of every fact they use.

## 7. Versions

This is version 1. A request or response for another version MUST be refused with a message naming the version spoken.

## No warranty, no liability

Everything served through AKP, by the engine and by providers, is provided as is, with no warranty of any kind. Neither the
engine's operators nor any provider is liable for anything arising from its use. Registering a provider means accepting the
terms at https://agent-knowledge-protocol.com/terms.
