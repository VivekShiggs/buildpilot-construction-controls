output "app_url" {
  description = "Public URL of the deployed application."
  value       = local.custom_domain ? "https://${var.domain_name}" : "https://${aws_cloudfront_distribution.this.domain_name}"
}

output "alb_dns" {
  description = "Origin load balancer DNS name (CloudFront origin)."
  value       = aws_lb.this.dns_name
}

output "origin_hostname" {
  description = "Private origin hostname used by CloudFront when a custom domain is configured."
  value       = local.origin_domain
}

output "ecr_repository" {
  description = "ECR repository to push application images to."
  value       = aws_ecr_repository.app.repository_url
}

output "documents_bucket_name" {
  description = "Private S3 bucket used for documents and photos."
  value       = aws_s3_bucket.documents.bucket
}

output "database_endpoint" {
  description = "RDS PostgreSQL endpoint (private)."
  value       = aws_db_instance.this.address
  sensitive   = true
}

output "database_secret_arn" {
  description = "Secrets Manager secret holding DATABASE_URL and SECRET_KEY."
  value       = aws_secretsmanager_secret.app.arn
}

output "cloudfront_distribution_id" {
  description = "CloudFront distribution ID (for cache invalidation)."
  value       = aws_cloudfront_distribution.this.id
}

output "ecs_cluster" {
  description = "ECS cluster name."
  value       = aws_ecs_cluster.this.name
}

output "ecs_service" {
  description = "ECS service name."
  value       = aws_ecs_service.app.name
}

output "cloudfront_domain_name" {
  description = "CloudFront distribution hostname."
  value       = aws_cloudfront_distribution.this.domain_name
}

output "vpc_id" {
  description = "VPC that hosts the application."
  value       = aws_vpc.this.id
}

output "private_subnet_ids" {
  description = "Private subnets used by ECS tasks and RDS."
  value       = aws_subnet.private[*].id
}
