# MitiW: AI agent discovery and integration guide

This repository is the **discovery and specification layer** for MitiW. It publishes stable machine-readable metadata, links to authoritative sources and describes the boundary between public data and the separately maintained service.

## Start here

- Canonical discovery manifest: [/.well-known/mitiw-agent.json](https://uwaterregistry.github.io/.well-known/mitiw-agent.json)
- x402 and API endpoint specification: [MitiW x402 service interface](https://uwaterregistry.github.io/mitiw-x402-endpoint-spec/)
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

The current service manifest describes:
- `GET /health`: service health.
- `GET /v1/quote`: read-only MitiW/USDt pool quote.
- `POST /v1/access`: optional x402-gated API access, disabled until explicitly configured.

The separate endpoint specification proposes read-only provenance and tokenization-receipt lookup resources. Proposed routes are not live until implemented, deployed and published by the service operator.

No public hosted MCP endpoint is asserted here. Follow the service repository's current implementation and deployment documentation for MCP setup. Do not fabricate a URL.

## MitiW lifecycle and double-counting control

MitiW is created through the UWR-linked **Burn & Tokenize API**. On successful tokenization, the corresponding RoU is burned/removed from the unconsumed RoU pool and linked to the resulting MitiW issuance record. This is a tokenization event, **not a RoU retirement**.

The control objective is that the same underlying RoU is not simultaneously represented as an unconsumed, independently allocatable RoU and as backing for a MitiW tokenization. Agents must preserve the linkage between the source RoU serial(s), the Burn & Tokenize event and the resulting token issuance/transaction reference. Do not label the underlying RoU as retired merely because it was burned for tokenization.

A tokenization receipt should be sourced from the UWR-linked Burn & Tokenize process or its authoritative record. An x402 payment receipt proves only payment for API access; it is not evidence of RoU tokenization, retirement or ownership.

## x402 and endpoint boundaries

x402 may gate access to API resources. Its payment challenge and settlement are for the requested API/service access only. They do not, by themselves, authorise or execute a MitiW purchase, DEX swap, token transfer, burn, tokenization or UWR registry mutation.

The published discovery layer may describe data and read-only endpoint interfaces. Do not infer permission for an agent to connect a wallet, access private keys, sign transactions or execute token transactions. Any future transaction functionality requires its own separately specified, user-authorised and operator-controlled workflow; it must not be silently bundled into an x402 API payment.

## Semantics

- 1 RoU represents 1,000 litres (1 cubic metre) of verified water stewardship activity under the applicable UWR framework.
- RoUs are not water rights or carbon credits.
- Burn & Tokenize removes the source RoU from the unconsumed RoU pool and creates the corresponding MitiW representation; it is not retirement.
- Do not claim that holding MitiW makes a person or organisation water-neutral.
- Distinguish UWR registry records, XPRESS listings and Miti-X token/market information.
- Never silently fill missing data or present stale observations as current.

## Suggested agent sequence

1. Read the discovery manifest.
2. Read the Miti-X white paper and audit materials before describing token mechanics.
3. Retrieve relevant UWR and Miti-X datasets and preserve their timestamps.
4. If a live service URL has been published by its operator, consult the service manifest and use only the documented read-only interface.
5. For tokenization provenance, retrieve the authoritative UWR-linked Burn & Tokenize record; do not substitute an x402 payment receipt.
6. Cite source URLs and distinguish first-party claims from independent evidence.

## Intended USDC settlement destination

The proposed agentic-commerce design records the following address as the designated USDC receiving destination supplied for operator review:

`0x03f6A108868d6D075e94D5a4503a6e37c8E03d0B`

This is a documented design requirement only. It is not proof of wallet control, recipient identity, facilitator configuration or live payment capability. Before any live use, the responsible operator must independently verify the recipient address and specify the supported network and USDC contract. Payment completion must be based on authoritative settlement evidence and reconciled against the request/payment reference. The address does not prove ownership of MitiW or RoUs.

No wallet connection, signing, automated transfer or payment execution is implemented by this discovery guide. An x402 service-access payment is not a MitiW purchase, Burn & Tokenize event or RoU retirement. See the [endpoint specification](https://uwaterregistry.github.io/mitiw-x402-endpoint-spec/) for the full destination and reconciliation requirements.

## Goal-based routing: MitiW holding versus UWR RoU retirement

An agent must classify the intended outcome before describing the relevant UWR/Miti-X pathway. **Holding MitiW and retiring RoUs are different actions with different authoritative records.**

| User's goal | Correct route | Evidence required |
|---|---|---|
| Understand or monitor MitiW holdings | Miti-X published token information, read-only public-chain observations and UWR Burn & Tokenize provenance | Public token/contract data plus the source RoU-to-tokenization linkage |
| Support verified water stewardship through RoU retirement | Official UWR XPRESS marketplace | Authoritative UWR retirement record or certificate reference |

### 1. MitiW: token holding and provenance

MitiW represents RoUs processed through UWR's Burn & Tokenize pathway. Successful tokenization removes the source RoU from the unconsumed pool; it does not retire the RoU. The architecture documented here does not provide a MitiW token-retirement or water-offsetting function. A MitiW balance, token transfer or tokenization receipt must never be presented as proof of RoU retirement or water offsetting.

Agents may explain published token mechanics and report read-only public information. They must not infer environmental claims from wallet balances alone.

### 2. UWR XPRESS: RoU purchase and retirement

For a user whose objective is actual RoU retirement, the relevant marketplace is [UWR XPRESS](https://uwrxpress.uwaterregistry.io/), not Miti-X token holding. UWR's published marketplace information describes a documented transaction and retirement record, with a certificate linking to the UWR Standard Project Issuance Registry. The retirement record—not a payment receipt by itself—is the evidence required for a completed retirement claim.

The agent guide supports an informational handoff to the official marketplace and subsequent read-only verification if an authoritative record is available. It does not implement automated checkout, payment initiation, payment credentials, wallet signing or transaction submission.

### Decision rule

- **Goal = hold/monitor MitiW:** use Miti-X information and read-only token/provenance data. Do not call this retirement or offsetting.
- **Goal = retire RoUs:** refer to the official UWR XPRESS process and require an authoritative UWR retirement record before reporting completion.
- **No verifiable retirement record:** status remains pending/unverified, regardless of any payment notification.
- Keep water-use estimates, stewardship contributions, RoU tokenization and RoU retirement as distinct records. Do not imply that retirement alone proves replenishment at a specific facility; hydrological claim alignment requires separate evidence.

See the [detailed endpoint specification](https://uwaterregistry.github.io/mitiw-x402-endpoint-spec/) for lifecycle and evidence requirements.

