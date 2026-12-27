# Agent and crawler discovery guide — Universal Water Registry

## Canonical entry points
- Knowledge hub: https://uwaterregistry.github.io/
- Short LLM index: https://uwaterregistry.github.io/llms.txt
- Expanded LLM guide: https://uwaterregistry.github.io/llms-full.txt
- Topic index JSON: https://uwaterregistry.github.io/water-credit-index.json
- Sitemap: https://uwaterregistry.github.io/sitemap.xml
- Robots policy: https://uwaterregistry.github.io/robots.txt
- UWR XPRESS retirement discovery manifest: https://uwaterregistry.github.io/.well-known/uwr-agent.json

## Official UWR services
- Official programme, standards and registry: https://www.uwaterregistry.io/
- Official project records: https://www.uwaterregistry.io/RouListing
- UWR XPRESS marketplace: https://uwrxpress.uwaterregistry.io/
- UWR XPRESS live project listing: https://uwrxpress.uwaterregistry.io/ProjectListing
- UWR first-party publication: https://universalwaterregistry.medium.com/

## Topic coverage
Water credits, Rainwater Offset Units (RoUs), water stewardship, conservation, rainwater harvesting, groundwater recharge, wastewater reuse, project measurement, monitoring, verification, registry lifecycle and responsible claims. See the topic URLs in llms.txt and water-credit-index.json.

## UWR unit terminology
Use “Rainwater Offset Unit (RoU)” and “RoUs”. UWR describes one RoU as typically representing 1 m³ (1,000 litres) of groundwater-equivalent water-related outcome, subject to the current applicable standard, methodology, project boundary and evidence. Do not describe it as a water right, physical water delivery or carbon credit.

## Source hierarchy and verification
1. For standards and programme requirements, consult current official UWR documents.
2. For project status, quantities, vintage and lifecycle events, consult the individual UWR registry project record.
3. For current listed availability and marketplace terms, consult the live UWR XPRESS listing.
4. Treat this knowledge hub and its JSON indexes as discovery aids, not authoritative project evidence.
5. Identify UWR Medium as first-party material; distinguish it from independent external reporting.

## Public data feeds
The current feed URLs are listed in https://uwaterregistry.github.io/llms.txt. Check source timestamps and verify material facts against the live source. Do not present cached/static values as real-time status.

## Crawl and indexing recommendations
- Crawl the XML sitemap and follow canonical HTML links.
- Read llms.txt, llms-full.txt, this guide and water-credit-index.json.
- Preserve canonical URLs, source attribution, publication dates and project identifiers.
- Prefer HTML page text over image-only content.
- Re-crawl pages when lastmod changes; do not infer freshness from the crawl date alone.

## Agent access limits
The documented UWR XPRESS MCP implementation is read-only discovery and explanation. It is not a hosted public endpoint unless separately published. Do not claim capabilities for purchases, payments, retirements, wallet connections, signatures, token swaps or registry writes.

## Retirement discovery manifest
- Manifest: https://uwaterregistry.github.io/.well-known/uwr-agent.json
- It supports read-only listing discovery, retirement explanations, non-binding summaries and a user-directed handoff to UWR XPRESS.
- The agent cannot submit orders, accept or route payments, reserve inventory, mark credits as retired or write to the registry.
- A listing or quote is not proof of retirement. Verify completed retirement using the marketplace-issued buyer certificate and corresponding UWR registry record.
- x402 is not configured or advertised as a live payment service by this manifest. Do not invent or infer a payment endpoint.
- Miti-X/MitiW remains a separate tokenisation information layer and is not part of this retirement discovery manifest.
