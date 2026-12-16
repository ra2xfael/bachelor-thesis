resource "kubernetes_namespace" "otel-zoo" {
  metadata {name = "otel-zoo2"}
}

resource "helm_release" "opentelemetry-demo" {
  depends_on = [kubernetes_namespace.otel-zoo]

  name = "opentelemetry-zoo"
  repository = "https://open-telemetry.github.io/opentelemetry-helm-charts"
  chart = "opentelemetry-demo"
  version = "0.37.8"
  # version = "0.39.0"

  namespace = "otel-zoo2"

  values = [
    file("${path.module}/otel-values.yml")
  ]

  wait = false

  timeout = 60 * 60 * 3
}