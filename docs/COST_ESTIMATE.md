# AWS cost estimate and approval gate

**Status: planning estimate only. No AWS resources, domain or paid services
have been created.** This document is the basis for owner approval before the
first `terraform apply`.

## 1. Scope and assumptions

| Item | Assumption |
| --- | --- |
| Region | `eu-west-1` (Ireland) |
| Currency | USD |
| Pricing | AWS on-demand list prices, excluding VAT/tax and currency conversion |
| Month | 730 hours, 24/7 operation |
| Compute | Linux/x86 Fargate, 0.5 vCPU and 1 GiB per task |
| Database | RDS PostgreSQL 16, `db.t4g.micro`, 20 GiB gp3 |
| Traffic | Small pilot: 10–100 GB/month egress, low request volume |
| Support plan | **Not included** (AWS Business Support is a separate, significant cost) |
| Domain | **Not purchased**; estimate assumes an optional `.com` at $12–20/year |

AWS list prices and exchange rates change. Treat these figures as a budget
range, not a quote. Confirm the final number in the AWS Pricing Calculator
before approving spend.

## 2. Monthly estimate — staging

Staging is deliberately small: one application task, one NAT gateway and a
single-AZ database.

| Service | Configuration | Monthly (USD) |
| --- | --- | ---: |
| ECS Fargate | 1 task, 0.5 vCPU / 1 GiB, 730 h | 18 |
| Application Load Balancer | 1 ALB + small LCU usage | 19 |
| NAT gateway | 1 gateway + public IPv4 + ~10 GB | 37 |
| RDS PostgreSQL | `db.t4g.micro`, single-AZ, 20 GiB gp3, 7-day backups | 15 |
| CloudFront | PriceClass_100, low traffic | 0–5 |
| S3 | ~20 GiB documents, versioning, requests | 1–3 |
| ECR, Secrets Manager, SNS | 1 repo, 1 secret, email alerts | 1 |
| CloudWatch | ~5 GB logs, 9 alarms, 30-day retention | 2–5 |
| Route 53 | Hosted zone, only if a domain is used | 0.50 |
| **Subtotal** | | **~94–104** |
| **Planning figure with 15–20% reserve** | | **110–125** |

**Recommended staging ceiling: $125/month.** If the default two-task
configuration is used instead of one task, add roughly $18/month.

## 3. Monthly estimate — production

Production adds a second task, Multi-AZ RDS and (recommended) a second NAT
gateway. The table shows one NAT to make the trade-off explicit; the
recommended two-NAT total is below it.

| Service | Configuration | Monthly (USD) |
| --- | --- | ---: |
| ECS Fargate | 2 tasks, 0.5 vCPU / 1 GiB each | 36 |
| Application Load Balancer | 1 ALB + moderate LCU usage | 20–25 |
| NAT gateway | 1 gateway + public IPv4 + ~50 GB | 37–41 |
| RDS PostgreSQL | `db.t4g.micro`, Multi-AZ, 20 GiB gp3, 14-day backups | 31–38 |
| CloudFront | PriceClass_100, 100 GB + ~2M requests | 2–10 |
| S3 | ~100 GiB documents/versions, requests | 3–8 |
| ECR, Secrets Manager, SNS | 1 repo, 1 secret, email alerts | 1 |
| CloudWatch | ~10 GB logs, alarms, 30-day retention | 5–10 |
| Route 53 | Hosted zone | 0.50 |
| Snapshots / extra backup storage | Manual snapshots and copies | 2–5 |
| **Subtotal with one NAT** | | **~138–175** |
| **Subtotal with two NATs (recommended)** | | **~175–216** |
| **Planning figure with 15–20% reserve** | | **200–250** |

**Recommended production ceiling: $250/month** with two NAT gateways and the
baseline configuration. Use **$300/month** if Container Insights or a larger
database is enabled.

### Production growth scenarios

| Change | Approx. added monthly cost |
| --- | ---: |
| Each additional Fargate task (0.5 vCPU / 1 GiB) | +$18 |
| Second NAT gateway (AZ resilience) | +$37–41 |
| `db.t4g.small` Multi-AZ instead of `db.t4g.micro` | +$20–35 |
| Container Insights enabled | +$10–20 |
| 1 TB/month CloudFront egress instead of 100 GB | +$50–80, depending on geography |
| 100 GB extra S3 Standard storage | +$2.30 |

## 4. One-time and annual costs

| Item | Cost | Notes |
| --- | ---: | --- |
| Domain registration | $12–20/year | Optional; `.com` example. Not purchased. |
| Route 53 hosted zone | $0.50/month | Optional; only with a custom domain. |
| ACM certificates | $0 | Public certificates are free. |
| Terraform state bucket + lock table | <$1/month | Recommended remote state; not in the main stack. |
| Data migration | $0 | No legacy system to migrate for the MVP. |
| AWS Business Support | $100+/month or % of usage | **Not included**; decide separately. |
| Third-party monitoring / email / assets | $0 | The MVP uses no paid third-party service. |

### Steady-state annual view

| Scenario | Monthly | Approx. annual |
| --- | ---: | ---: |
| Staging only, 24/7 | $110–125 | $1,300–1,500 |
| Production only, two NATs | $200–250 | $2,400–3,000 |
| Both, 24/7 | $310–375 | $3,700–4,500 |
| Both, staging destroyed when idle | $200–250 most months | $2,500–3,000 |

These figures exclude tax, support, domain purchase and any optional
penetration test or professional services.

## 5. Cost drivers

1. **NAT gateways** — roughly $37/month each, before data processing. This is
   often the largest fixed line for a small deployment.
2. **RDS** — Multi-AZ roughly doubles database compute and storage.
3. **ALB** — a fixed hourly charge even when no one uses the app.
4. **Fargate** — proportional to tasks and uptime; the second task is a
   reliability decision, not a performance requirement at pilot scale.
5. **CloudFront/S3 data transfer** — small at pilot volume, grows with drawing
   and photo downloads.
6. **CloudWatch Logs** — verbose application logging and Container Insights
   add up quietly.

## 6. Cost controls already in the design

- AWS Budget with alerts at 50%, 80% and 100% actual, plus 100% forecast.
- Consistent `Project`, `Environment`, `Application` and `ManagedBy` tags for
  Cost Explorer and cost allocation reports.
- ECR lifecycle policy keeps only the last 15 images.
- S3 lifecycle rules abort incomplete uploads and expire old object versions.
- S3 gateway endpoint avoids NAT data-processing charges for document traffic.
- CloudFront `PriceClass_100` by default; static assets cached at the edge and
  application responses uncached.
- CloudWatch log retention of 30 days by default.
- Staging uses one NAT gateway, one task and a single-AZ database.
- Autoscaling caps application tasks at four by default.

## 7. Operating rules to stay inside the budget

1. Keep staging at `app_desired_count = 1`; use `0` when idle.
2. If staging will be idle for more than a few days, run `terraform destroy`
   after taking a final snapshot. Keeping only S3 and state costs pennies.
3. RDS can be stopped for up to seven days at a time, but it restarts
   automatically; do not rely on this for long-term savings.
4. Do not enable Container Insights on staging.
5. Do not increase RDS storage, Multi-AZ or task counts without a cost review.
6. Review Cost Explorer and the Budget weekly during the pilot.
7. Use Savings Plans only after three months of stable production usage; do
   not commit before the baseline is known.
8. Treat any Free Tier credit as upside, not as part of the plan.

## 8. Approval gate

The owner must explicitly approve the following before any paid resource is
created:

| Decision | Recommendation | Owner decision |
| --- | --- | --- |
| AWS account and billing alerts | Create a dedicated account; root MFA; Budget before apply | ☐ Approved |
| Staging monthly ceiling | **$125/month** | ☐ Approved |
| Production monthly ceiling | **$250/month** (two NATs, baseline); $300 with growth options | ☐ Approved |
| Domain purchase | Up to **$20/year**, only after staging sign-off | ☐ Approved |
| AWS Support plan | None for the pilot; revisit before production | ☐ Approved |
| Third-party services | None | ☐ Approved |

**No `terraform apply`, domain purchase, paid AWS service or subscription may
start until every row above is approved in writing and the acceptance
checklist has been signed for staging.**

Approval record:

| Field | Value |
| --- | --- |
| Approved by | |
| Role | |
| Date | |
| Staging ceiling | |
| Production ceiling | |
| Domain budget | |
| Conditions / notes | |
