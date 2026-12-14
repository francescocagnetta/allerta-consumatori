# Expected costs

Public Azure price list of 24 November 2026, US dollars per month. Source: Azure Retail Prices API
(`https://prices.azure.com/api/retail/prices`).

| Service | Estimate |
|---|---|
| gpt-4.1-mini Standard, West Europe (~100 notices, ~2,500 tokens each; $0.528 input / $2.112 output per million) | 0.20 |
| Container Apps jobs: hourly run (~2 min × 720) and replies (~20 s × 8,640), ~130,000 vCPU-seconds, inside the monthly free grant of 180,000 (shared with any other job in the same subscription) | 0–3 |
| From 26/11/2026 replies every minute (Telegram keeps a button tap only 150 s): 43,200 runs, ~2 s of program and ~45 s with the image pull at 0.25 vCPU / 0.5 GiB → ~22,000 to ~490,000 vCPU-seconds, depending on whether the pull is billed; to measure | 0–12 |
| Azure Files (two shares, ~0.2 GB) and operations | less than 0.50 |
| Log Analytics (capped at 0.05 GB/day, 30 days) | 0 |
| Metric alert on tokens | 0.10 |
| Log alert on failed runs (every 15 minutes) | 0.50 |
| GitHub Container Registry | 0 |
| **Total** | **less than 5 (up to ~17 if the image pull of the replies is billed)** |

The original subscription has no spending limit and no budgets: the tokens alert (over 1,000,000 a day, about ten times the
normal use) and the 20,000 tokens-per-minute capacity of the deployment are the brakes. Real consumption is checked
one week after the deployment.
