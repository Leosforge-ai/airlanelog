# Local milestone handoff

1. Read README, PROGRESS, AGENTS, ROSTER and all design documents before editing. Select the next milestone and branch locally from main.
2. Follow [ROSTER](../ROSTER.md) for assignment and isolation. Give DeepSeek only code and synthetic fixtures. Never include personal data, credentials, protected material or real data.
3. Keep production math deterministic. Use synthetic fixtures for tests. Verify official sources before activating any factors. Escalate unresolved checks under AGENTS.md.
4. Run `make test` and applicable milestone checks. Record the results, unresolved issues and revision in the handoff. Update PROGRESS.
5. Claude reviews the final branch diff and test evidence. Return fixes for review. Only after approval may the maintainer create a local merge commit with the ROSTER trailers.
