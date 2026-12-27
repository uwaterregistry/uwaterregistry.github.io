# UWR XPRESS agent interface

## Purpose
A two-stage agent interface: agents discover UWR RoU listings and prepare a non-binding order summary; the buyer then completes checkout directly on UWR XPRESS. XPRESS remains the authority for payment, fulfilment and retirement confirmation.

## Official entry points
- UWR knowledge hub: https://uwaterregistry.github.io/
- Agent manifest: https://uwaterregistry.github.io/.well-known/uwr-agent.json
- Interface design and status: https://uwaterregistry.github.io/xpress-agent-interface.md
- UWR programme and registry: https://www.uwaterregistry.io/
- UWR registry project records: https://www.uwaterregistry.io/RouListing
- XPRESS marketplace: https://uwrxpress.uwaterregistry.io/
- XPRESS live listings: https://uwrxpress.uwaterregistry.io/ProjectListing

## Two-stage workflow
1. Discover listings from the live XPRESS page and the published discovery feed. Treat cached data as discovery only.
2. Validate project information against the relevant UWR registry record.
3. Prepare a non-binding summary: project, quantity requested, displayed unit price, indicative subtotal, source URLs and retrieval time. Do not reserve inventory, guarantee a price or create an order.
4. Hand the customer to the official XPRESS website/listing to review the current terms and complete checkout.
5. XPRESS and its authorised payment provider confirm payment. The agent must not collect or store card details, payment credentials or wallet keys.
6. XPRESS completes the marketplace retirement workflow and provides buyer evidence. The corresponding UWR registry record is the authoritative lifecycle cross-check.
7. Only describe a credit as retired after the marketplace evidence and registry record support that status.

## Payment methods and regional eligibility
The agent interface imposes no geographic allowlist: customers globally may be directed to XPRESS checkout. XPRESS creates the checkout session, and the customer completes payment through the gateway enabled by XPRESS. Actual payment methods, currencies and country acceptance are determined by XPRESS and its payment provider at checkout, subject to provider coverage, sanctions screening and applicable legal or compliance requirements. The agent must not block or pre-classify customers by region, or infer payment eligibility from IP address.

## Capability status
- Published: read-only discovery and user-directed marketplace handoff.
- Design only: structured order summary.
- Not published: order-creation API, payment-status API, retirement-status API and certificate API.
- Not configured: x402 payment endpoint.
This document is an integration design and capability disclosure, not an assertion that the unpublished APIs exist.

## Suggested future service contract (not live endpoints)
When XPRESS publishes authenticated, documented backend services, the interface can map them to:
- `discover`: current listings and listing references.
- `project`: official project and registry details.
- `quote`: a time-stamped, expiring quote from XPRESS.
- `prepare_order`: non-binding order preparation or an XPRESS-created checkout session.
- `checkout_status`: server-confirmed payment/order state.
- `retirement_status`: XPRESS-confirmed retirement state and registry reference.
- `certificate`: buyer certificate URL and registry evidence.

Do not call these names as API routes until XPRESS publishes the actual endpoint, authentication, schemas, error model and service-level rules.

## Required lifecycle states
`available` → `summary_prepared` → `checkout_pending` → `paid` → `retirement_pending` → `retired`
Alternative terminal states: `cancelled`, `payment_failed`, `retirement_failed_or_under_review`.
Only XPRESS may assert payment and retirement states. A payment success must not be conflated with retirement completion.

## Data and claims
- One UWR Rainwater Offset Unit (RoU) represents 1,000 litres, subject to the current applicable UWR standard, methodology, project boundary and evidence.
- An RoU is not a water right, physical water delivery or carbon credit.
- Do not claim that purchasing or retiring RoUs makes a buyer water-neutral.
- Preserve project identifiers, serial references, source URLs, timestamps and evidence.
- Distinguish UWR's programme/registry authority from XPRESS's marketplace and checkout authority.
