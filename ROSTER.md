# AirLaneLog roles and local review

| Role | Responsibility |
| --- | --- |
| Codex (OpenAI) | Implemented M2 (schema and gates), M4 (legs and fuel) and the M5 start. Policy: complex work including privacy, schema, physics, calculations and QA. Not in use since 2026-12-22 (usage limit). |
| Claude Sonnet (Anthropic) | Implemented M5, M5b, M7, M7b and M8a and their fixes, after the owner moved implementation from Codex on 2026-12-22. A separate Claude reviewer reviews every branch and merges it. |
| DeepSeek | Implemented part of M3 (reference loaders). Policy: simpler, isolated changes using only code and synthetic fixtures. |
| Claude (Anthropic) | Independently review every milestone branch, including fixes, before merge. |
| H-01, maintainer | Resolve escalations, approve factors, disclosures and releases, and authorise merges. |
| H-02, legal and privacy review | Review publication, licensing and data protection before launch. |

Never send DeepSeek protected information, personal data, credentials or real
data. Limit its workspace and prompt to code and synthetic fixtures. Exclude
logs, local files and history containing protected material. If isolation is
unavailable, assign the work to Codex.

Use milestone branches from main, push them to `Leosforge-ai/airlanelog` and
open a pull request against main. After `make test` passes and the reviewing
Claude approves the final revision, the pull request is merged with a merge
commit (`git merge --no-ff`), only with the maintainer's approval. Record the
actual contributors and results in the merge commit message using these
trailers. Repeat `Implemented-by:` if both contributed.

```text
Implemented-by: <actual implementer>
Reviewed-by: Claude (Anthropic)
Deterministic-Tests-Passed: <actual test and applicable QA results>
```

All production calculations belong in deterministic code. Future reporting
agent A-01 has read-only access to approved views under AGENTS.md.
