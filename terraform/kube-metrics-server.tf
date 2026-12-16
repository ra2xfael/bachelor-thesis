resource "helm_release" "metrics_server" {
  name       = "metrics-server"
  namespace  = "kube-system"
  repository = "https://kubernetes-sigs.github.io/metrics-server/"
  chart      = "metrics-server"
  version    = "3.13.0"

  values = [
    yamlencode({
      # Needed for correct routing
      hostNetwork = {
        enabled = true
      }

      containerPort = 4443

      args = [
        "--kubelet-insecure-tls",
        "--kubelet-preferred-address-types=InternalIP",
        "--cert-dir=/tmp"
      ]
    })
  ]

  timeout = 60 * 60 * 3
}