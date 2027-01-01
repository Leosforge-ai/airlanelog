# Contributing

AirLaneLog is a portfolio and learning project, maintained by one person with AI assistance. **Issues are welcome. Pull requests may not be merged**, even good ones, because the design and the data rules are decided by the maintainer.

The code is under the [PolyForm Noncommercial 1.0.0](LICENSE) licence: you can read, run and learn from it, and use it for noncommercial purposes. Commercial use needs written permission (contact@leosforge.xyz).

## Where to write what

| You want to | Do this |
| --- | --- |
| Report a wrong figure, route or flag | Open an issue with the page, the route or type, and what you expected |
| Report a bug in the site or code | Open an issue with steps, expected and actual result |
| Suggest an improvement | Open an issue |
| Ask for a removal or raise a privacy concern | Email contact@leosforge.xyz or use the [contact form](https://airlanelog.leosforge.xyz/contact); do not open a public issue |
| Report a security problem | See [SECURITY.md](SECURITY.md); do not open a public issue |

Please write in English or German, be decent, and leave out personal details, secrets, tokens and private addresses.

## If you still send a pull request

- Open an issue first and link it.
- Keep it to one topic and say what you changed and why.
- Run `make test` (pytest, Ruff, site tests and type check).
- Never add data files, `.env` files, keys, or any third-party document (GLEC, ISO, ICAO).
- Add or update tests for behaviour you change.

## Working agreements

- Work on a branch and open a pull request against `main`; nothing is committed straight to `main`.
- Merges, releases and deploys happen only with the maintainer's approval.
- [AGENTS.md](AGENTS.md) holds the rules for AI agents. Commits made with an assistant carry a `Co-Authored-By:` trailer.
