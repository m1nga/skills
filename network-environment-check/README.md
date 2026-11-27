# Check IP reputation and diagnose Claude connectivity

Find out what network a public IP belongs to, why reputation scores disagree, or which part of a Claude connection is failing. This agent skill can read a Net.Coffee report, cross-check the route with RIPEstat, and test the affected client's network when requested.

## What it does

- Builds an attributed IP profile from IPv4, IPv6 or a Net.Coffee result URL. Full detail adds BGP history, subnet heat, DNS blocklists, ASN traffic estimates and company records.
- Reads existing latency and port observations from a report. For a local port question it can list TCP listeners and their binding scope on the affected machine. Saved HTML and lookup JSON work offline. A reduced share view omits addresses, prefixes, coordinates and identifying URLs.
- Checks DNS and anonymous HTTPS to the documented Claude web, sign-in, console and API hosts. The official service status provides a separate point of comparison.
- Uses an existing browser to interpret split routes, DNS resolvers, WebRTC, GPT or Claude observations, endpoint availability and Cloudflare results. The browser guide includes a local DOM reader.
- Compares VPS plans by the exact facility, user ISP, forward and return paths, and peak-hour endpoint reliability. Reads supplied measurements and identifies missing evidence before recommending a plan.

## Who it's for

Use this when a site assigns your IP a surprising score, two databases disagree on its location, or the browser and a CLI appear to reach a service differently. A single IP lookup works from any machine. For a personal connection issue, run client checks on the affected device and browser.

## Install

```sh
npx skills add m1nga/network-environment-check
```

Requires Python 3.9 or later. Live IP lookup also needs curl. No API key or paid subscription is required. After installation, invoke `$network-environment-check` in Codex or select the skill in a compatible agent.

## Examples

> Analyze this Net.Coffee IP report. Which findings describe the IP, and which require my browser?

The answer gives an operator and prefix, identifies which provider saw a hosting or VPN flag, and reports conflicting scores separately. If two DNS blocklists timed out, their status stays unknown.

> The Claude website opens on this laptop, but the CLI times out. Check the network here.

The skill compares DNS and anonymous HTTPS to the relevant hosts, shows proxy or certificate errors if observed, and distinguishes those results from an account login. The browser checks can explain differences in routing.

## Design notes

A cached table, a page's structured metadata and its detailed lookup can assign different scores to the same IP. The report preserves their provenance. A service-specific browser route can also differ from the command-line route on the same computer. Each diagnostic identifies its vantage point.

Net.Coffee owns its data, scoring and browser tests. This independent skill reads the available reports. The command-line helpers contact fixed data providers or documented service hosts. Requested public IPs are sent to Net.Coffee and RIPEstat. Browser-based checks inherit the test page's network activity. Full output stays in the current session unless you save it.

## Validation

The IP reporting command was exercised against a live public report and a separate route source, then against saved data and an intentionally mismatched address. Offline checks cover private IP handling, partial provider results, ambiguous reputation data and masking. Host-path error handling is tested with synthetic responses. A successful anonymous HTTP request establishes connectivity for that path; authenticated product access requires its own evidence.

## Author

Built by [Ming](https://github.com/m1nga).
