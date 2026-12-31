# Security

## Reporting a problem

Please report security problems privately, not in a public issue:

- Email: contact@leosforge.xyz (English or German)
- Or use GitHub's private vulnerability reporting for this repository, if it is enabled (Security tab > Report a vulnerability).

Say what you found, where, and how to reproduce it. This is a one-person portfolio project: there is no guaranteed response time and no bug bounty.

## Scope

In scope: the website at airlanelog.leosforge.xyz (including its contact form) and the code in this repository.
Out of scope: attacks on Cloudflare or other third-party services, denial-of-service testing, social engineering, and findings that need physical access.

Please do not access, change or delete data that is not yours, and do not run automated scans that generate heavy traffic.

## What the repository does for security

- Secret scanning: GitHub push protection and a gitleaks workflow on every push and pull request.
- No credentials in the repository; configuration comes from the environment (`.env.example` lists the names only).
- Privacy gate before storage: private, general-aviation, military and state aircraft are dropped before anything is written (see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)).
