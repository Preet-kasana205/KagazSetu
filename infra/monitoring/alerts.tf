# KagazSetu — Cloud Monitoring PromQL Alerting Policies for Cloud Run
# NOTE: notification_channels defaults to [] — attach your email/Slack/PubSub channel IDs before applying.

terraform {
  required_version = ">= 1.5.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = ">= 5.30.0"
    }
  }
}

variable "scoping_project_id" {
  description = "GCP project ID hosting Cloud Monitoring metrics scope"
  type        = string
  default     = "geminisprint26del-4686"
}

variable "service_name" {
  description = "Cloud Run service name to monitor"
  type        = string
  default     = "kagazsetu-api"
}

variable "max_instances" {
  description = "Configured Cloud Run max_instances ceiling (cost guardrail)"
  type        = number
  default     = 3
}

variable "error_5xx_ratio_threshold" {
  description = "Maximum allowable 5xx error ratio over a 5m window (default 5%)"
  type        = number
  default     = 0.05
}

variable "latency_p95_threshold_ms" {
  description = "P95 request latency threshold in milliseconds (default 15000ms for multimodal + voice pipeline)"
  type        = number
  default     = 15000
}

variable "saturation_warning_ratio" {
  description = "Active instance saturation warning threshold relative to max_instances (default 80%)"
  type        = number
  default     = 0.80
}

variable "memory_saturation_ratio" {
  description = "P95 container memory utilization critical threshold to prevent OOMKilled (default 90%)"
  type        = number
  default     = 0.90
}

variable "notification_channels" {
  description = "List of Cloud Monitoring notification channel resource names (attach before production use)"
  type        = list(string)
  default     = []
}

# 1. 5xx Error Rate Alert (with min-volume guard to suppress scale-to-zero noise)
resource "google_monitoring_alert_policy" "kagazsetu_5xx_error_rate" {
  project      = var.scoping_project_id
  display_name = "[KagazSetu] Cloud Run 5xx Error Rate (> ${var.error_5xx_ratio_threshold * 100}%) - ${var.service_name}"
  combiner     = "OR"

  conditions {
    display_name = "5xx ratio exceeds ${var.error_5xx_ratio_threshold * 100}% on ${var.service_name}"
    condition_prometheus_query_language {
      query = <<-EOT
        (
          sum(rate(run_googleapis_com:request_count{monitored_resource="cloud_run_revision", service_name="${var.service_name}", response_code_class="5xx"}[5m])) by (service_name, location)
          /
          sum(rate(run_googleapis_com:request_count{monitored_resource="cloud_run_revision", service_name="${var.service_name}"}[5m])) by (service_name, location)
          > ${var.error_5xx_ratio_threshold}
        )
        and
        (
          sum(rate(run_googleapis_com:request_count{monitored_resource="cloud_run_revision", service_name="${var.service_name}"}[5m])) by (service_name, location) > 0.05
        )
      EOT
      duration = "300s"
    }
  }

  user_labels = {
    severity                    = "critical"
    service                     = var.service_name
    tier                        = "availability"
    "created-with-google-skill" = "cloud-monitoring-alert-configuration"
  }

  notification_channels = var.notification_channels
}

# 2. P95 Request Latency Alert (target < 15s end-to-end)
resource "google_monitoring_alert_policy" "kagazsetu_p95_latency" {
  project      = var.scoping_project_id
  display_name = "[KagazSetu] Cloud Run P95 Latency (> ${var.latency_p95_threshold_ms}ms) - ${var.service_name}"
  combiner     = "OR"

  conditions {
    display_name = "P95 request latency exceeds ${var.latency_p95_threshold_ms}ms on ${var.service_name}"
    condition_prometheus_query_language {
      query = <<-EOT
        histogram_quantile(0.95,
          sum(
            rate(run_googleapis_com:request_latencies_bucket{monitored_resource="cloud_run_revision", service_name="${var.service_name}"}[5m])
          ) by (le, service_name, location)
        ) > ${var.latency_p95_threshold_ms}
      EOT
      duration = "300s"
    }
  }

  user_labels = {
    severity                    = "warning"
    service                     = var.service_name
    tier                        = "latency"
    "created-with-google-skill" = "cloud-monitoring-alert-configuration"
  }

  notification_channels = var.notification_channels
}

# 3. Container Instance Saturation Warning (> 80% of max_instances=3 budget cap)
resource "google_monitoring_alert_policy" "kagazsetu_instance_saturation_warning" {
  project      = var.scoping_project_id
  display_name = "[KagazSetu] Container Instance Saturation Warning (> 80% of max=${var.max_instances}) - ${var.service_name}"
  combiner     = "OR"

  conditions {
    display_name = "Active instances exceed ${var.saturation_warning_ratio * 100}% of ${var.max_instances} on ${var.service_name}"
    condition_prometheus_query_language {
      query = <<-EOT
        sum(
          max_over_time(run_googleapis_com:container_instance_count{monitored_resource="cloud_run_revision", service_name="${var.service_name}", state="active"}[5m])
        ) by (service_name, location) / ${var.max_instances} > ${var.saturation_warning_ratio}
      EOT
      duration = "300s"
    }
  }

  user_labels = {
    severity                    = "warning"
    service                     = var.service_name
    tier                        = "saturation"
    "created-with-google-skill" = "cloud-monitoring-alert-configuration"
  }

  notification_channels = var.notification_channels
}

# 4. Container Memory Saturation Critical (P95 >= 90% OOMKilled prevention)
resource "google_monitoring_alert_policy" "kagazsetu_memory_saturation_critical" {
  project      = var.scoping_project_id
  display_name = "[KagazSetu] Container Memory Saturation Critical (P95 >= 90%) - ${var.service_name}"
  combiner     = "OR"

  conditions {
    display_name = "P95 container memory utilization >= 90% on ${var.service_name}"
    condition_prometheus_query_language {
      query = <<-EOT
        histogram_quantile(0.95,
          sum(
            rate(run_googleapis_com:container_memory_utilizations_bucket{monitored_resource="cloud_run_revision", service_name="${var.service_name}"}[5m])
          ) by (le, service_name, location)
        ) >= ${var.memory_saturation_ratio}
      EOT
      duration = "300s"
    }
  }

  user_labels = {
    severity                    = "critical"
    service                     = var.service_name
    tier                        = "saturation"
    "created-with-google-skill" = "cloud-monitoring-alert-configuration"
  }

  notification_channels = var.notification_channels
}
