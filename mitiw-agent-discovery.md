# MitiW: AI agent discovery and integration guide

This repository is the **discovery and specification layer** for MitiW. It publishes stable machine-readable metadata, links to authoritative sources and describes the boundary between public data and the separately maintained service.

## Start here

- Canonical discovery manifest: [/.well-known/mitiw-agent.json](https://uwaterregistry.github.io/.well-known/mitiw-agent.json)
- Miti-X website: https://www.miti-x.io/
- Miti-X white paper: https://www.miti-x.io/white-paper
- Miti-X audit: https://www.miti-x.io/Audit.pdf
- UWR registry: https://www.uwaterregistry.io/
- Service implementation repository: https://github.com/uwaterregistry/mitiw-x402-service
- Service manifest: https://raw.githubusercontent.com/uwaterregistry/mitiw-x402-service/main/x402.json

## Repository responsibilities

| Component | Responsibility |
|---|---|
| `uwaterregistry.github.io` | Discovery documents, public datasets, schemas, definitions and integration specifications |
| `miti-x.io` | Miti-X product information, token documentation and published materials |
| UWR registry and XPRESS | Authoritative UWR project, issuance and marketplace records |
| `mitiw-x402-service` | Service implementation, runtime routes, MCP adapter, x402 protocol integration and deployment |

Do not copy service code into this Pages repository or represent a documented route as a live endpoint unless the service operator publishes a verified deployment URL.

## Public data catalogue

- [Miti-X market snapshot](https://uwaterregistry.github.io/data/mitix.json)
- [UWR XPRESS listings](https://uwaterregistry.github.io/data/xpress.json)
- [UWR registry projects](https://uwaterregistry.github.io/data/registry.json)

These datasets have different meanings. XPRESS availability is not MitiW token supply. Registry project totals are not token balances. Read the dataset timestamps and state the observation date when quoting values.

## Service interface discovery

The service repository's `x402.json` is the service manifest. It describes the runtime and documented routes; it is not executable code and does not itself prove a public deployment exists.

The current manifest describes:
- `GET /health`: service health.
- `GET /v1/quote`: read-only MitiW/USDt pool quote.
- `POST /v1/access`: optional x402-gated API access, disabled until explicitly configured.

No public hosted MCP endpoint is asserted here. Follow the service repository's current implementation and deployment documentation for MCP setup. Do not fabricate a URL.

## Safety and capability boundary

Discovery and quote retrieval are informational. The documented service mode is read-only. Agents must not infer permission to connect a wallet, access private keys, sign transactions, buy or swap MitiW, transfer tokens, write to the UWR registry, or execute retirement.

An x402 payment, if enabled by the service operator, pays for API access only. It is not a MitiW purchase, swap or transfer.

## Semantics

- 1 RoU represents 1,000 litres (1 cubic metre) of verified water stewardship activity under the applicable UWR framework.
- RoUs are not water rights or carbon credits.
- Do not claim that holding MitiW makes a person or organisation water-neutral.
- Distinguish UWR registry records, XPRESS listings and Miti-X token/market information.
- Never silently fill missing data or present stale observations as current.

## Suggested agent sequence

1. Read the discovery manifest.
2. Read the Miti-X white paper and audit materials before describing token mechanics.
3. Retrieve relevant UWR and Miti-X datasets and preserve their timestamps.
4. If a live service URL has been published by its operator, consult the service manifest and use only the documented read-only interface.
5. Cite source URLs and distinguish first-party claims from independent evidence.
