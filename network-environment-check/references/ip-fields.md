# Reading the IP report

The base command collects the public IP page, its lookup data and the RIPEstat route. Add `--details` for the five additional datasets. The feeds are used by the site's own frontend and can change. A provider HTTP error affects the corresponding source. Import locally saved HTML or JSON to retain available evidence across provider outages.

| Report feature | Where to look | How to interpret it |
| --- | --- | --- |
| Address, country, region, city, coordinates, map | `page.data.cached_snapshot`, `lookup.data.geography` | Report labels and precision from each geolocation database. Coordinates locate a database estimate. The page map can display that point. |
| Network type, operator, “native” or “broadcast”, registered country | `lookup.data.network`, `geography`, `reputation` | Compare registration country to observed geolocation. A match says nothing about residential use. Hosting, mobile, ASN classification, and organization are different fields. |
| Prefix, ASN, capacity, allocation, RPKI, PTR, special-use | `lookup.data.network`, `ripe_route`, optional BGP details | RIPE RIS provides an independent announcing-ASN view. RPKI concerns route origin authorization. The ASN's reported capacity describes the network as a whole. |
| Trust score, VPN/proxy/Tor/crawler flags, historical abuse, honeypot, VPN provider | `provider_trust_scores`, `lookup.data.reputation` | Distinguish an observed false flag from missing data. Preserve disagreement between the HTML table, page metadata and lookup. |
| TikTok, social media, AI score rings | Snapshot “场景评估” or saved rendered card | Preserve the provider's scale of ten and wording. An AI score does not measure access to Claude. The site omits these ratings for IPv6. |
| Human and automated traffic | Snapshot “人机流量”, `provider_details.radar` | The rendered share may use an ASN-level 28-day estimate adjusted using IP signals, or a type-based estimate. The Radar feed returns the unadjusted ASN percentages. |
| Subnet heat and map | Snapshot or `provider_details.heat`; coordinates under geography | The daily curve and two seven-day periods are relative popularity observations for IPv4. Preserve dates when showing a change. |
| BGP upstream graph and date selector | `provider_details.bgp.data` | Read current origins, first/second-hop upstreams, shares and path counts. Select a record in `snapshots` by its provider timestamp for historical comparison. Shares describe observed paths. |
| Threat and email DNS blocklists | `provider_details.dnsbl.data.results` | Group by category as needed. Show listed, explicitly unlisted, mail-policy and unknown counts. DNS errors and rate limits can appear beside a false listed flag. A mail-policy listing alone does not establish malicious use. |
| Providers, customers, related domains, same-ASN neighbors | `provider_details.asn_companies`, `lookup.data.context` | Filter companies by reported type for the site's IDC view. Related domains are published associations. The CLI returns a count for neighboring addresses; existing rendered cards can be viewed locally. |
| Location, ASN and organization history | `lookup.data.history` or rendered cards | Use provider observation dates. A single entry is not evidence of a move. Public anycast services can have many locations, and the site may suppress history. |
| Global latency, ports and ping verdict | Cached “全球 Ping 延迟” row or a supplied populated results card | Report source cities, target and units. Use the site's pre-existing observations, including saved port cells. Pending and missing results remain unknown. The CLI never starts a port scan or an on-demand probe of a supplied host. |
| External lookups, copy, mask and adjacent addresses | Cross-check with RIPEstat, print selected fields, or use `--share` | The page also has UI conveniences for copying, masking, maps, theme selection and neighbor navigation. Only profile another address when it is explicitly requested. A full JSON report contains identifiers; the reduced summary uses a fixed field allowlist. |

A saved dynamic report can be exported as its serialized populated DOM using an authorized browser's DOM read facility. Treat exports as private. Do not save cookies, storage, a network archive or the browser profile for this task.

[Net.Coffee IP report](https://ip.net.coffee/ip/) · [RIPEstat Network Info](https://stat.ripe.net/docs/data-api/api-endpoints/network-info.html)
