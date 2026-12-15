# Security policy

## Supported versions

BuildPilot is an MVP under active development. Security fixes are applied to the
`main` branch only; there are no maintained release branches yet.

| Version | Supported |
| --- | --- |
| `main` (latest) | ✅ |
| Older commits / tags | ❌ |

## Reporting a vulnerability

Please **do not open a public issue** for security problems.

Use GitHub's private vulnerability reporting:

1. Open the repository's **Security** tab.
2. Choose **Report a vulnerability** (private security advisory).
3. Include:
   - a description of the issue and its impact;
   - steps to reproduce, or a proof of concept;
   - the affected endpoint, file or configuration;
   - your environment (browser, Python version, local or deployed).

You will receive an acknowledgement in the advisory thread. Please allow time
for triage before any public disclosure, and avoid accessing, changing or
deleting data that does not belong to you.

## Scope

In scope:

- authentication and session handling (JWT, token versioning, throttling);
- authorization and tenant isolation (`company_id` scoping, role checks);
- approval workflow bypasses and audit-trail gaps;
- document storage and download authorization;
- injection, SSRF, path traversal and unsafe file handling;
- CSV export injection;
- secrets exposure in the repository or build artifacts;
- infrastructure misconfiguration in `infra/terraform/`.

Out of scope:

- findings that require a compromised host, browser extension or physical
  access;
- denial of service through unrealistic resource exhaustion;
- missing hardening headers with no demonstrated impact;
- issues in third-party dependencies that are already publicly disclosed (report
  those upstream, but a heads-up is welcome);
- social engineering.

## Safe harbour

Good-faith research that follows this policy, stays within the scope above and
avoids privacy violations or service disruption will not be pursued. Do not
test against deployments you do not own, and do not use real customer data.

## Repository hygiene

- No credentials, tokens or private keys are committed. `.env*` files other than
  the documented examples are ignored.
- Local databases, uploads, logs, virtual environments and Terraform state are
  ignored by git.
- Staging and production refuse to start with development defaults
  (`SECRET_KEY`, SQLite, local storage or `DEBUG=true`).
- No AWS resources are deployed from this repository. Any deployment requires
  the owner's explicit approval; see [docs/COST_ESTIMATE.md](docs/COST_ESTIMATE.md).
