resource "kubernetes_namespace" "chaos-mesh" {
  metadata {
    name = "chaos-mesh"
  }
}

resource "helm_release" "chaos-mesh" {
  depends_on = [kubernetes_namespace.chaos-mesh]

  name = "chaos-mesh"
  repository = "https://charts.chaos-mesh.org"
  chart = "chaos-mesh"
  # version = "2.7.2"

  namespace = "chaos-mesh"

  set = [
    {
      name  = "chaosDaemon.runtime"
      value = "containerd"
    },
    {
      name  = "chaosDaemon.socketPath"
      value = "/run/containerd/containerd.sock"
    }
  ]

  timeout = 60 * 60
}

# resource "kubernetes_manifest" "chaos_physical_machine_ba11" {
#   depends_on = [helm_release.chaos-mesh]
#   manifest = {
#     apiVersion = "chaos-mesh.org/v1alpha1"
#     kind       = "PhysicalMachine"
#     metadata = {
#       name      = "ba11"
#       namespace = "chaos-mesh"
#     }
#     spec = {
#       address = "http://192.168.226.11:31767"
#     }
#   }
# }
#
# resource "kubernetes_manifest" "chaos_physical_machine_ba12" {
#   depends_on = [helm_release.chaos-mesh]
#   manifest = {
#     apiVersion = "chaos-mesh.org/v1alpha1"
#     kind       = "PhysicalMachine"
#     metadata = {
#       name      = "ba12"
#       namespace = "chaos-mesh"
#     }
#     spec = {
#       address = "http://192.168.226.12:31767"
#     }
#   }
# }