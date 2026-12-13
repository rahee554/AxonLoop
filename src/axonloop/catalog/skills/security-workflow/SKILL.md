---
name: security-workflow
description: "Review security and supply-chain risks before release and high-risk changes."
---

Threat model assets and trust boundaries. Test authentication, authorization, injection, SSRF, unsafe paths, secrets, dependency integrity, rate limits, privacy and logging. Use isolated fixtures and least privilege. Review dangerous scripts and permissions. Findings include evidence, severity, minimum fix and regression test. Do not expose secrets or mutate production. Critical/high issues block release until fixed or explicit owner acceptance for non-exploitable residual risk.
