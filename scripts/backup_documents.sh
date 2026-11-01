#!/usr/bin/env bash
# Copy private document objects to a backup bucket (S3 versioning is the primary
# protection; this adds cross-account / cross-region copies).
#
# Usage:
#   S3_BUCKET=buildpilot-prod-documents ./scripts/backup_documents.sh
#   BACKUP_BUCKET=buildpilot-prod-documents-backup AWS_REGION=eu-west-1 ./scripts/backup_documents.sh
set -euo pipefail

: "${S3_BUCKET:?S3_BUCKET must be set}"
: "${BACKUP_BUCKET:?BACKUP_BUCKET must be set}"
REGION="${AWS_REGION:-eu-west-1}"

echo "[documents] syncing s3://$S3_BUCKET/documents -> s3://$BACKUP_BUCKET/documents"
aws s3 sync "s3://$S3_BUCKET/documents" "s3://$BACKUP_BUCKET/documents" \
  --region "$REGION" \
  --sse AES256 \
  --only-show-errors

echo "[documents] done"
