# Changelog

All notable changes to BuildPilot are recorded here. The project follows
[Semantic Versioning](https://semver.org/).

## [0.1.0] — 2026-12-15

First public MVP snapshot.

### Added

- Multi-tenant company workspaces with seven roles and server-enforced
  permissions.
- Project portfolio, project detail and programme board with priorities, due
  dates and overdue flags.
- Versioned budgets, bill of quantities with contingency, expenses and
  commitments, forecast and CSV registers.
- Supplier directory, purchase requests, local purchase orders and
  amount-based approval routing.
- Sequential approval workflows with owner override and an append-only audit
  trail.
- Daily site reports with workforce, weather, materials, issues and photo
  attachments.
- Private document register with category, project linking, allowlist and size
  limits.
- Role-aware dashboards and company-scoped CSV data packs.
- Dependency-free interactive 3D massing viewer with editable floors.
- Argon2id authentication, JWT sessions, login throttling and tenant isolation.
- Alembic migration for the 23-table schema, Docker assets and backup/restore
  scripts.
- Terraform stack for AWS (VPC, ECS Fargate, ALB, RDS, S3, CloudFront, Secrets
  Manager, CloudWatch alarms and AWS Budget), validated but not deployed.
- Documentation for deployment, environment variables, cost approval and
  acceptance testing.
- GitHub Actions CI for pytest and Terraform formatting/validation.

### Notes

- No AWS resources, domains or paid services are included or provisioned.
- AWS deployment requires explicit budget approval; see
  [docs/COST_ESTIMATE.md](docs/COST_ESTIMATE.md).
