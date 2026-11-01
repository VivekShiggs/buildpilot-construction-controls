# AWS deployment guide

This guide takes BuildPilot from the local MVP to a working staging deployment
and then, after sign-off, to production. **Do not run any paid step until the
owner approves the cost estimate and the AWS account has billing alerts.**

The Terraform stack creates:

- VPC with public/private subnets across two AZs, one or two NAT gateways, S3 gateway endpoint
- ECR repository with image scanning and lifecycle policy
- ECS Fargate cluster, service, autoscaling and CloudWatch logs
- Application Load Balancer (reachable only from CloudFront's origin prefix list)
- RDS PostgreSQL 16 in private subnets, encrypted, automated backups
- Private S3 bucket for documents (versioning, AES-256, public access blocked)
- Secrets Manager secret for `DATABASE_URL` and `SECRET_KEY`
- CloudFront distribution with HTTPS, security headers and separate cache rules
- Optional Route 53 aliases + ACM certificates (CloudFront in `us-east-1`, ALB origin in the application region)
- CloudWatch alarms, SNS email alerts and a monthly AWS Budget

---

## 1. Prerequisites

| Tool | Version | Notes |
| --- | --- | --- |
| AWS account | — | Root MFA enabled; do not use the root user for deployment |
| AWS CLI v2 | latest | `aws sts get-caller-identity` must work |
| Terraform | ≥ 1.5 | Validated with 1.9 and AWS provider 5.100 |
| Docker | latest | Build/push the application image |
| PostgreSQL client | 16 | `pg_dump` and `pg_restore` for backup/restore drills |
| Git | any | Image tags should be commit SHAs |

Create a deployment IAM user/role with the permissions the stack needs
(VPC, ECS, ECR, RDS, S3, CloudFront, IAM roles, Secrets Manager, CloudWatch,
SNS, Budgets, Route 53/ACM when a domain is used). For a first pass, an
administrator role in a dedicated account is acceptable; tighten it afterwards.

Set a profile:

```bash
export AWS_PROFILE=buildpilot
export AWS_REGION=eu-west-1
aws sts get-caller-identity
```

## 2. Approve the budget first

1. Read [COST_ESTIMATE.md](COST_ESTIMATE.md).
2. Confirm the monthly ceiling and the alert email with the owner.
3. Create the AWS Budget **before** the first apply (the stack also creates one,
   but a manual budget catches mistakes in the bootstrap account).

No resources have been created by this repository, and no domain has been
purchased.

## 3. Remote state (recommended)

```bash
BUCKET=buildpilot-terraform-state-$RANDOM
aws s3api create-bucket --bucket "$BUCKET" --region eu-west-1 \
  --create-bucket-configuration LocationConstraint=eu-west-1
aws s3api put-bucket-versioning --bucket "$BUCKET" --versioning-configuration Status=Enabled
aws dynamodb create-table --table-name buildpilot-terraform-locks \
  --attribute-definitions AttributeName=LockID,AttributeType=S \
  --key-schema AttributeName=LockID,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST
```

Uncomment the `backend "s3"` block in `infra/terraform/versions.tf` and set the
bucket/key for the environment:

```hcl
backend "s3" {
  bucket         = "buildpilot-terraform-state-xxxx"
  key            = "buildpilot/staging/terraform.tfstate"
  region         = "eu-west-1"
  dynamodb_table = "buildpilot-terraform-locks"
  encrypt        = true
}
```

Use a different `key` per environment.

## 4. Configure staging

```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars
```

Edit at least:

```hcl
environment         = "staging"
alert_email         = "owner@example.com"
monthly_budget_usd  = 125
nat_gateway_count   = 1
app_desired_count   = 0   # first apply only, until an image exists
rds_deletion_protection = false
```

Optional custom domain (requires Route 53):

```hcl
domain_name      = "staging.buildpilot.example"
hosted_zone_name = "buildpilot.example"
```

## 5. Create the infrastructure

```bash
terraform init
terraform fmt -check
terraform validate
terraform plan -out staging.tfplan
terraform apply staging.tfplan
```

Notes:

- The first apply has no image in ECR, so keep `app_desired_count = 0`; the ECS
  service exists but launches no tasks until step 6.
- RDS creation takes 5–10 minutes. CloudFront takes 5–15 minutes to deploy.
- The Secrets Manager secret is created with a generated database password and
  signing key. Nothing sensitive is stored in git.

Record the outputs:

```bash
terraform output
```

## 6. Build and push the image

```bash
REPO=$(terraform output -raw ecr_repository)
TAG=$(git rev-parse --short HEAD)
REGISTRY=${REPO%%/*}

aws ecr get-login-password --region "$AWS_REGION" \
  | docker login --username AWS --password-stdin "$REGISTRY"

docker build -t "$REPO:$TAG" ../..
docker push "$REPO:$TAG"
```

## 7. Start the application

```bash
# Roll the service with the real tag and desired capacity
terraform apply -var "app_image_tag=$TAG" -var "app_desired_count=1"
```

The container entrypoint waits for the database, runs `alembic upgrade head`,
then starts Uvicorn. Watch the rollout:

```bash
aws ecs wait services-stable \
  --cluster "$(terraform output -raw ecs_cluster)" \
  --services "$(terraform output -raw ecs_service)"

aws logs tail "/ecs/buildpilot-staging" --follow
```

## 8. Smoke test staging

```bash
APP_URL=$(terraform output -raw app_url)

curl -fsS "$APP_URL/api/health"          # status ok, database ok, storage s3
curl -sI "$APP_URL" | grep -i strict-transport-security
```

Then in a browser:

1. Open `$APP_URL` and create the first company account (this becomes Owner).
2. Invite/verify a second user and confirm role-restricted navigation.
3. Create a project, task, budget with a BOQ item, expense and site report.
4. Upload a document; confirm download works through a presigned URL.
5. Submit an expense above the workflow minimum and approve it.
6. Confirm the document appears only in the correct company (second account).

## 9. Custom domain and TLS

The stack supports one public hostname. With `domain_name` and
`hosted_zone_name` set:

1. Terraform creates a CloudFront certificate in `us-east-1` and a regional
   ALB certificate for the origin hostname `origin.<domain>`.
2. It creates DNS validation records, a Route 53 alias from the public hostname
   to CloudFront, and an alias from `origin.<domain>` to the ALB.
3. The ALB serves HTTPS on 443. CloudFront connects to the origin with
   `https-only`, so viewer-to-origin traffic is encrypted end to end.
4. The task `ALLOWED_HOSTS` value is set automatically to the public hostname,
   the origin hostname and the ALB DNS name.
5. Wait for both `aws_acm_certificate_validation` resources to finish (part of
   apply), then `terraform output app_url` returns the HTTPS domain.

Without a domain, the CloudFront hostname provides HTTPS with a valid
`*.cloudfront.net` certificate. In that mode the CloudFront-to-ALB leg uses
HTTP because the ALB has no certificate for its AWS hostname; the ALB accepts
traffic only from CloudFront's origin-facing prefix list. Use a custom domain
for the pilot production deployment.

If DNS is managed outside Route 53, create the validation and public aliases
manually, or set `domain_name` only after the hosted zone is delegated to
Route 53.

## 10. Database migrations

- Automatic on every container start because `RUN_MIGRATIONS=1`.
- Never set `AUTO_CREATE_TABLES=true` outside development.
- Generate migrations locally, commit them, rebuild the image and deploy.
- Migrations must be backwards compatible during a rolling deploy (add columns
  before backfilling, remove only after the old tasks are gone).

Manual run (emergency only):

```bash
aws ecs run-task --cluster "$(terraform output -raw ecs_cluster)" \
  --task-definition "$(terraform output -raw ecs_cluster)-app" \
  --launch-type FARGATE \
  --network-configuration 'awsvpcConfiguration={subnets=[...],securityGroups=[...],assignPublicIp=DISABLED}' \
  --overrides '{"containerOverrides":[{"name":"app","command":["alembic","upgrade","head"]}]}'
```

## 11. Backups and restore testing

RDS automated backups: 7 days by default (`rds_backup_retention_days`). Take a
manual snapshot before each release:

```bash
aws rds create-db-snapshot \
  --db-instance-identifier buildpilot-staging-postgres \
  --db-snapshot-identifier "buildpilot-staging-pre-$(date -u +%Y%m%d%H%M)"
```

Logical backup (portable, also works for local restore). Run these commands
from the repository root:

```bash
SECRET_ARN=$(terraform output -raw database_secret_arn)
cd ../..

export DATABASE_URL=$(aws secretsmanager get-secret-value \
  --secret-id "$SECRET_ARN" \
  --query SecretString --output text | python3 -c 'import json,sys; print(json.load(sys.stdin)["DATABASE_URL"])')

./scripts/backup_postgres.sh
# Prefer a dedicated backup bucket; a separate prefix is the minimum.
BACKUP_S3_URI=s3://buildpilot-staging-backups-xxxx/postgres ./scripts/backup_postgres.sh
```

Restore into a scratch database and verify counts:

```bash
SOURCE_DATABASE_URL="$DATABASE_URL" \
SCRATCH_DATABASE_URL="postgresql+psycopg://user:pass@host:5432/buildpilot_restore_test" \
  ./scripts/verify_restore.sh ./backups/buildpilot-XXXX.dump
```

Create the backup bucket separately with public access blocked, versioning and
default encryption; do not store database dumps in the documents bucket.

Documents: S3 versioning protects overwrites/deletes. Additionally run
`scripts/backup_documents.sh` to copy objects to a separate backup bucket.

**Restore test is a release gate.** Record the date, operator and row counts in
the acceptance checklist.

## 12. Monitoring and operations

| Signal | Where |
| --- | --- |
| App logs | CloudWatch `/ecs/buildpilot-<env>` |
| 5xx, latency, unhealthy hosts | CloudWatch alarms → SNS email |
| CPU/memory, task count | ECS service metrics |
| Database CPU, storage, connections | RDS metrics and alarms |
| Spend | AWS Budgets (50/80/100% actual, 100% forecast) |

Routine checks: daily error scan, weekly backup verification, monthly cost
review, quarterly restore drill.

### Common failures

| Symptom | Likely cause | Action |
| --- | --- | --- |
| Tasks stop after start | Migration failure or bad `DATABASE_URL` | Check logs; verify secret; roll back image |
| 503 from CloudFront | No healthy targets | Check target group health and security groups |
| 400 Invalid host header | `ALLOWED_HOSTS` missing the public hostname, origin hostname or ALB DNS name | Update env and redeploy |
| 403 on upload | S3 task-role policy or bucket policy | Check task role and bucket prefix |
| Login loops | `SECRET_KEY` changed or expired token | Expected after rotation; sign in again |

## 13. Rollback

1. **Application:** deploy the previous image tag with Terraform, or
   `aws ecs update-service --force-new-deployment` after retagging. ECS circuit
   breaker automatically rolls back failed deployments.
2. **Schema:** Alembic downgrades are provided for reversible changes; for
   destructive changes restore the pre-release snapshot instead.
3. **Infrastructure:** `terraform plan` against the previous commit; avoid
   `terraform destroy` on production.

## 14. Production promotion

Repeat the guide with a separate state key and production values:

```hcl
environment                 = "production"
app_desired_count           = 2
app_min_count               = 2
app_max_count               = 6
nat_gateway_count           = 2
rds_multi_az                = true
rds_deletion_protection     = true
rds_backup_retention_days   = 14
enable_container_insights   = true
monthly_budget_usd          = 300
```

Before the production apply:

- [ ] Staging acceptance tests signed off
- [ ] Budget approved and alerts confirmed
- [ ] Secrets rotation and backup restore tested
- [ ] Custom domain, ACM certificates and HTTPS origin verified
- [ ] Two NAT gateways enabled, or the single-NAT risk accepted in writing
- [ ] Incident contact and rollback owner agreed

## 15. Teardown (staging only)

```bash
# Stop tasks first to reduce spend
terraform apply -var "app_desired_count=0"

# Allow deletion, then destroy
terraform apply -var "rds_deletion_protection=false"
terraform destroy
```

RDS creates a final snapshot by default. Delete old snapshots and the S3 bucket
manually if they are no longer needed. Secrets Manager staging secrets use a
zero-day recovery window, so they delete immediately.
