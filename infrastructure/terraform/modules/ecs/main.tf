terraform {
  required_version = ">= 1.6.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.70"
    }
  }
}

data "aws_region" "current" {}

resource "aws_iam_role_policy" "ecs_task_least_priv" {
  name = "${var.name_prefix}-ecs-task-app-policy"
  role = var.ecs_task_role_id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:ListBucket"]
        Resource = [var.model_bucket_arn, "${var.model_bucket_arn}/*"]
      },
      {
        Effect   = "Allow"
        Action   = ["sqs:SendMessage", "sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
        Resource = [var.sqs_queue_arn]
      },
      {
        Effect   = "Allow"
        Action   = ["kms:Decrypt", "kms:GenerateDataKey"]
        Resource = [var.kms_key_arn]
      }
    ]
  })
}

resource "aws_cloudwatch_log_group" "backend" {
  name              = "/ecs/${var.name_prefix}/backend"
  retention_in_days = 90
  kms_key_id        = var.kms_key_arn
}

resource "aws_cloudwatch_log_group" "worker" {
  name              = "/ecs/${var.name_prefix}/worker"
  retention_in_days = 90
  kms_key_id        = var.kms_key_arn
}

resource "aws_ecs_cluster" "this" {
  name = "${var.name_prefix}-cluster"
  setting {
    name  = "containerInsights"
    value = var.enable_container_insights ? "enabled" : "disabled"
  }
}

resource "aws_lb" "this" {
  name                       = "${var.name_prefix}-alb"
  internal                   = false
  load_balancer_type         = "application"
  security_groups            = [var.alb_sg_id]
  subnets                    = var.public_subnet_ids
  drop_invalid_header_fields = true
}

resource "aws_wafv2_web_acl_association" "this" {
  count        = var.waf_acl_arn != null ? 1 : 0
  resource_arn = aws_lb.this.arn
  web_acl_arn  = var.waf_acl_arn
}

resource "aws_lb_target_group" "backend" {
  name        = "${var.name_prefix}-api-tg"
  port        = 8000
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = var.vpc_id

  health_check {
    path                = "/health/ready"
    protocol            = "HTTP"
    matcher             = "200"
    interval            = 20
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.this.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type = "redirect"
    redirect {
      port        = "443"
      protocol    = "HTTPS"
      status_code = "HTTP_301"
    }
  }
}

resource "aws_lb_listener" "https" {
  count             = var.acm_certificate_arn != "" ? 1 : 0
  load_balancer_arn = aws_lb.this.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = var.acm_certificate_arn

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.backend.arn
  }
}

resource "aws_route53_record" "api" {
  count   = var.route53_zone_id != "" && var.api_domain_name != "" ? 1 : 0
  zone_id = var.route53_zone_id
  name    = var.api_domain_name
  type    = "A"

  alias {
    name                   = aws_lb.this.dns_name
    zone_id                = aws_lb.this.zone_id
    evaluate_target_health = true
  }
}

resource "aws_ecs_task_definition" "backend" {
  family                   = "${var.name_prefix}-backend"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = tostring(var.backend_cpu)
  memory                   = tostring(var.backend_memory)
  execution_role_arn       = var.ecs_execution_role_arn
  task_role_arn            = var.ecs_task_role_arn

  container_definitions = jsonencode([{
    name                   = "backend"
    image                  = var.backend_image
    essential              = true
    readonlyRootFilesystem = true
    portMappings           = [{ containerPort = 8000, protocol = "tcp" }]
    environment = [
      { name = "ENVIRONMENT", value = "production" },
      { name = "DB_POOL_SIZE", value = tostring(var.db_pool_size) },
      { name = "DB_MAX_OVERFLOW", value = tostring(var.db_max_overflow) },
      { name = "ML_MODEL_ARTIFACT_S3_BUCKET", value = var.model_bucket_id },
      { name = "ML_MODEL_REGISTRY_PATH", value = "/app/ml/registry" },
      { name = "MLFLOW_ENABLED", value = "false" },
      { name = "OUTBOX_SQS_QUEUE_URL", value = var.sqs_queue_url },
      { name = "INSTITUTIONAL_IDP_ISSUER", value = var.oidc_issuer_url },
      { name = "INSTITUTIONAL_IDP_JWKS_URL", value = var.oidc_jwks_url },
    ]
    secrets = [
      { name = "SECRET_KEY", valueFrom = "${var.app_runtime_secret_arn}:SECRET_KEY::" },
      { name = "DATABASE_URL", valueFrom = "${var.app_runtime_secret_arn}:DATABASE_URL::" },
      { name = "GOVERNANCE_ASSERTION_SIGNING_KEY_ID", valueFrom = "${var.app_runtime_secret_arn}:GOVERNANCE_ASSERTION_SIGNING_KEY_ID::" },
      { name = "GOVERNANCE_ASSERTION_SIGNING_SECRET", valueFrom = "${var.app_runtime_secret_arn}:GOVERNANCE_ASSERTION_SIGNING_SECRET::" },
      { name = "FEATURE_SNAPSHOT_ENCRYPTION_KEY_B64", valueFrom = "${var.app_runtime_secret_arn}:FEATURE_SNAPSHOT_ENCRYPTION_KEY_B64::" },
    ]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.backend.name
        awslogs-region        = data.aws_region.current.name
        awslogs-stream-prefix = "ecs"
      }
    }
  }])
}

resource "aws_ecs_service" "backend" {
  name                              = "${var.name_prefix}-backend-svc"
  cluster                           = aws_ecs_cluster.this.id
  task_definition                   = aws_ecs_task_definition.backend.arn
  desired_count                     = var.min_capacity
  launch_type                       = "FARGATE"
  health_check_grace_period_seconds = 30

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.ecs_sg_id]
    assign_public_ip = var.assign_public_ip
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.backend.arn
    container_name   = "backend"
    container_port   = 8000
  }

  lifecycle {
    ignore_changes = [desired_count]
  }
}

resource "aws_ecs_task_definition" "worker" {
  family                   = "${var.name_prefix}-worker"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = tostring(var.worker_cpu)
  memory                   = tostring(var.worker_memory)
  execution_role_arn       = var.ecs_execution_role_arn
  task_role_arn            = var.ecs_task_role_arn

  container_definitions = jsonencode([{
    name                   = "worker"
    image                  = var.worker_image
    essential              = true
    readonlyRootFilesystem = true
    environment = [
      { name = "ENVIRONMENT", value = "production" },
      { name = "OUTBOX_SQS_QUEUE_URL", value = var.sqs_queue_url },
      { name = "ML_MODEL_ARTIFACT_S3_BUCKET", value = var.model_bucket_id },
      { name = "ML_MODEL_CACHE_DIR", value = "/tmp/medivora_model_cache" },
      { name = "ML_MODEL_REGISTRY_PATH", value = "/app/ml/registry" },
      { name = "ML_DRIFT_WORKER_ENABLED", value = "true" },
      { name = "ML_DRIFT_WORKER_INTERVAL_SECONDS", value = "3600" },
      { name = "MLFLOW_ENABLED", value = "false" },
    ]
    secrets = [
      { name = "SECRET_KEY", valueFrom = "${var.app_runtime_secret_arn}:SECRET_KEY::" },
      { name = "DATABASE_URL", valueFrom = "${var.app_runtime_secret_arn}:DATABASE_URL::" },
      { name = "GOVERNANCE_ASSERTION_SIGNING_KEY_ID", valueFrom = "${var.app_runtime_secret_arn}:GOVERNANCE_ASSERTION_SIGNING_KEY_ID::" },
      { name = "GOVERNANCE_ASSERTION_SIGNING_SECRET", valueFrom = "${var.app_runtime_secret_arn}:GOVERNANCE_ASSERTION_SIGNING_SECRET::" },
      { name = "FEATURE_SNAPSHOT_ENCRYPTION_KEY_B64", valueFrom = "${var.app_runtime_secret_arn}:FEATURE_SNAPSHOT_ENCRYPTION_KEY_B64::" },
    ]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.worker.name
        awslogs-region        = data.aws_region.current.name
        awslogs-stream-prefix = "worker"
      }
    }
  }])
}

resource "aws_ecs_service" "worker" {
  name            = "${var.name_prefix}-worker-svc"
  cluster         = aws_ecs_cluster.this.id
  task_definition = aws_ecs_task_definition.worker.arn
  desired_count   = 1
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.ecs_sg_id]
    assign_public_ip = var.assign_public_ip
  }
}

resource "aws_ecs_task_definition" "migrate" {
  family                   = "${var.name_prefix}-migrate"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = "256"
  memory                   = "512"
  execution_role_arn       = var.ecs_execution_role_arn
  task_role_arn            = var.ecs_task_role_arn

  container_definitions = jsonencode([{
    name      = "migrate"
    image     = var.backend_image
    essential = true
    command   = ["alembic", "-c", "/app/backend/alembic.ini", "upgrade", "head"]
    environment = [
      { name = "ENVIRONMENT", value = "production" },
    ]
    secrets = [
      { name = "DATABASE_URL", valueFrom = "${var.migration_secret_arn}:MIGRATION_DATABASE_URL::" },
    ]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.backend.name
        awslogs-region        = data.aws_region.current.name
        awslogs-stream-prefix = "migrate"
      }
    }
  }])
}

resource "aws_appautoscaling_target" "backend" {
  count              = var.max_capacity > var.min_capacity ? 1 : 0
  max_capacity       = var.max_capacity
  min_capacity       = var.min_capacity
  resource_id        = "service/${aws_ecs_cluster.this.name}/${aws_ecs_service.backend.name}"
  scalable_dimension = "ecs:service:DesiredCount"
  service_namespace  = "ecs"
}

resource "aws_appautoscaling_policy" "backend_cpu" {
  count              = var.max_capacity > var.min_capacity ? 1 : 0
  name               = "${var.name_prefix}-backend-cpu-scaling"
  policy_type        = "TargetTrackingScaling"
  resource_id        = aws_appautoscaling_target.backend[0].resource_id
  scalable_dimension = aws_appautoscaling_target.backend[0].scalable_dimension
  service_namespace  = aws_appautoscaling_target.backend[0].service_namespace

  target_tracking_scaling_policy_configuration {
    predefined_metric_specification {
      predefined_metric_type = "ECSServiceAverageCPUUtilization"
    }
    target_value       = 65.0
    scale_in_cooldown  = 120
    scale_out_cooldown = 60
  }
}
