# Diagnose slow Wi-Fi and latency spikes with Wi-Fi MAX Optimizer

A download can look fast while a video call keeps freezing. **wifi-MAX-optimizer** helps a local coding agent measure where the delay appears, decide which setting is worth testing, and check whether the change helped.

## What it does

The agent measures the connection from the affected device. It checks the wireless link, delays to the router and to public endpoints, system DNS resolution and, when appropriate, responsiveness during a transfer. It records which traffic crosses a VPN. For a weak room or a mesh system, it guides a same-device comparison at two locations. It leaves the user with measured values, an explanation of their limits and a next action.

## Who it's for

Use it on a Mac, Windows or Linux computer when a call freezes, one room drops out, or a connection slows under load. macOS includes a Python collector using native tools. Windows and Linux use guided native checks. A remote agent can guide a person at the affected computer or interpret their readings.

## Install

```sh
npx skills add m1nga/wifi-max-optimizer
```

In a local agent session, ask:

> Use $wifi-max-optimizer to check my current connection. Start with read-only measurements, keep my VPN as configured and tell me which part of the path explains the lag. Show what you measured and what remains unknown.

For an intermittent fault, add the room, the application and when it happens. The agent asks before applying a configuration change.

To use the diagnostic prompt in another local agent without installing the skill, paste:

> Check this computer's current Wi-Fi from the room where I am using it. Keep my network settings and tunnel in place. Record the radio link, then time the physical gateway and two external paths while idle. Use the current resolver and a small HTTPS request to cross-check the result. If the connection is suitable for load testing, measure upload, download and responsiveness separately. Tell me which segment explains the symptom, which evidence is missing and one comparison that would narrow it down. Before proposing a router or mesh change, identify its role, the original setting and how to recover. Retest approved changes from the same spot against the same endpoint. Omit network identifiers from the report.

## Design notes

Three public examples shaped this skill. A Chinese home-network checklist covers the modem and mesh layout. Bruno Volpato's prompt separates idle measurements from throughput testing. Zemul's skill looks at latency spikes between the computer and its gateway. The combined workflow preserves the route and active client when comparing results. A household's successful channel or channel width stays a local finding. [Home-network checklist](https://x.com/yyyole/status/2131426566832054706) · [Sequential test prompt](https://x.com/brunovolpato/status/2124706069440057360) · [Gateway latency workflow](https://github.com/zemul/wifi-optimizer)

**Example, using illustrative numbers.** A user reports slow calls during backups. In the problem room the router replies in 2–5 ms across 40 idle probes. The external path takes 25 ms idle and 310 ms during upload. Local RF congestion is still possible during a transfer. The next comparison is a wired upload to the same service with the same tunnel settings, alongside a local gateway latency sample. If only the external path degrades on both connections, investigate upstream queuing before experimenting with radio settings.

## Validation

The package includes a macOS collector and offline tests. Windows and Linux are documented native workflows. A snapshot describes the device, path and time measured. Reports keep household identifiers private.

## Author

Built by [Ming](https://github.com/m1nga).
