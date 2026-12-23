# ArgoCD — the GitOps seam (ADR forthcoming; see docs/secrets.md + argocd/README.md).
#
# This file is the *entire* imperative footprint of the GitOps layer. Everything it
# does is one of three bootstrap jobs that ArgoCD cannot do for itself because they
# are UPSTREAM of ArgoCD's own ability to run:
#
#   1. Install ArgoCD (the controller) + expose its UI on a BGP VIP.
#   2. Seed the ONE secret set ESO can't bootstrap itself — Infisical's encryption/auth
#      keys + its Postgres credentials — from the KeePass wallet (scripts/keepass-env.sh).
#   3. Give ArgoCD a read credential to the (private) git repo, and point it at GitHub.
#
# After this applies, the app-of-apps takes over: ArgoCD reconciles argocd/platform/
# (CNPG → Postgres → Infisical → ESO) from git, and every downstream secret flows
# Infisical → ESO → namespace Secret. We bootstrap against GitHub on purpose (public-
# readable later, no Forgejo dependency yet) and cut the repoURL over to Forgejo once
# that path is real — FU-007, see argocd/README.md "Forgejo cutover".

locals {
  argocd_lb_ip    = "192.168.40.17" # BGP-advertised VIP (.16 = garage; .17/.18 free)
  infisical_lb_ip = "192.168.40.18"

  # Infisical talks to its CNPG cluster over the in-cluster -rw service. sslmode=disable:
  # the node-pg client rejects CNPG's self-signed server cert with sslmode=require
  # (SELF_SIGNED_CERT_IN_CHAIN), and CNPG permits non-TLS host connections. Traffic is
  # pod-to-pod on the cluster network; revisit if Cilium transparent-encryption matters.
  infisical_db_uri = "postgresql://infisical:${var.infisical_db_password}@infisical-pg-rw.infisical.svc.cluster.local:5432/infisical?sslmode=disable"
}

# ---------------------------------------------------------------------------
# 1 · ArgoCD controller
# ---------------------------------------------------------------------------
resource "helm_release" "argocd" {
  name             = "argocd"
  namespace        = "argocd"
  create_namespace = true
  repository       = "https://argoproj.github.io/argo-helm"
  chart            = "argo-cd"
  version          = var.argocd_chart_version
  timeout          = 900
  # Release history capped at 3 (FU-304, 2026-10-05: 9 revisions / 5.9 MiB of release Secrets on
  # the apiserver; the provider default 0 = unbounded) — see cilium.tf.
  max_history = 3

  values = [yamlencode({
    global = { domain = "argocd.teststuff.net" }

    configs = {
      params = {
        # TLS is terminated at the OPNsense HAProxy edge (auto-renewed ACME cert);
        # argocd-server serves plain HTTP on the backend. Avoids the gRPC/HTTP TLS
        # double-termination dance and matches grafana/forgejo.
        "server.insecure" = true
      }
      cm = {
        # The ESO admission webhook defaults a pile of spec fields (remoteRef.*Strategy/Policy,
        # target.creation/deletionPolicy) that aren't in git, so EVERY ExternalSecret reads
        # OutOfSync (though Healthy). Ignore those defaulted paths globally — clears the drift
        # across all ESO-delivering apps (crossplane-providers, sleep, openrouter-operator, …).
        "resource.customizations.ignoreDifferences.external-secrets.io_ExternalSecret" = yamlencode({
          jqPathExpressions = [
            ".spec.target.creationPolicy",
            ".spec.target.deletionPolicy",
            ".spec.data[]?.remoteRef.conversionStrategy",
            ".spec.data[]?.remoteRef.decodingStrategy",
            ".spec.data[]?.remoteRef.metadataPolicy",
            ".spec.data[]?.remoteRef.nullBytePolicy",
          ]
        })
        # App-of-apps children: `spec.source.directory.recurse: false` is the default, which ArgoCD
        # drops from the desired state but the live Application keeps → every child Application reads
        # OutOfSync (so `platform`/`sleep` do too). Ignore that one defaulted field.
        "resource.customizations.ignoreDifferences.argoproj.io_Application" = yamlencode({
          jqPathExpressions = [".spec.source.directory"]
        })
      }
    }

    # The UI/API Service stays ClusterIP; the BGP VIP is a separate labelled Service
    # below (the chart's service template can't carry the bgp=advertise label, same as
    # garage.tf). Redis/repo-server keep their defaults.
    server = {
      service   = { type = "ClusterIP" }
      resources = { requests = { cpu = "50m", memory = "128Mi" }, limits = { memory = "256Mi" } } # ~39Mi
    }

    # FU-082: requests-only, same rationale as grafana in monitoring.tf — BestEffort made the
    # controller a serial Talos-OOMController victim on wk-01 (26 kills); ~500Mi steady-state.
    controller = { resources = { requests = { cpu = "250m", memory = "512Mi" } } }

    # FU-082: the remaining argo-cd components were all BestEffort. Requests + modest memory limits
    # (steady usage from `kubectl top`, ×~3 headroom). repoServer spikes on manifest render, so no
    # memory limit there — a spike degrades instead of OOM-killing mid-sync.
    repoServer     = { resources = { requests = { cpu = "50m", memory = "128Mi" } } }                                # ~68Mi, render spikes
    applicationSet = { resources = { requests = { cpu = "50m", memory = "128Mi" }, limits = { memory = "256Mi" } } } # ~40Mi
    # FU-044 (deterministic revert half, 2026-07-27): a post-sync Degraded app rings the
    # agent-loop EventSource; the deploy-revert Sensor/Workflow decides revert-eligibility
    # deterministically (agents/coordinator/deploy-revert-argo.yaml). oncePer revision = the
    # notification-level dedup; the workflow's cm ledger is the belt. The template carries
    # repo+path so the workflow needs NO ArgoCD read RBAC.
    notifications = {
      resources = { requests = { cpu = "25m", memory = "64Mi" }, limits = { memory = "192Mi" } } # ~24Mi
      notifiers = {
        "service.webhook.agent-loop" = <<-EOT
          url: http://agent-loop-eventsource-svc.agent-coordinator.svc.cluster.local:12000/deploy-degraded
          headers:
            - name: Content-Type
              value: application/json
        EOT
      }
      templates = {
        "template.deploy-degraded" = <<-EOT
          webhook:
            agent-loop:
              method: POST
              body: |
                {"app": "{{.app.metadata.name}}", "health": "{{.app.status.health.status}}", "revision": "{{.app.status.sync.revision}}", "repo": "{{.app.spec.source.repoURL}}", "path": "{{.app.spec.source.path}}"}
        EOT
      }
      triggers = {
        # oncePer keys the dedup on the synced revision — once per DEPLOY, which is the contract the
        # revert chain relies on. A MULTI-source app (oracle-fleet-ingester: two sources) has no
        # `status.sync.revision`, only `status.sync.revisions`; with the bare field the key was the
        # literal `<nil>` (seen in the app's `notified.notifications.argoproj.io` annotation,
        # 2026-10-13), so such an app notified ONCE in its life and never again — the ingester's
        # Degraded at 17:05Z that day was "already sent". Key on whichever the app has.
        # The oncePer expression is QUOTED: the ternary's `: ` is a YAML mapping indicator, and unquoted
        # (#2538 as merged) the trigger failed to unmarshal, so EVERY app lost the hop from the 18:12Z
        # apply until the live cm was patched ~18:30Z (2026-10-13; caught by the planned acceptance
        # read of the controller log — `tofu validate` and the helm verdict both pass a bad trigger).
        "trigger.on-health-degraded" = <<-EOT
          - when: app.status.health.status == 'Degraded'
            oncePer: 'app.status.sync.revision != nil ? app.status.sync.revision : join(app.status.sync.revisions, ",")'
            send: [deploy-degraded]
        EOT
      }
      # The recipient is the webhook SERVICE'S NAME (`service.webhook.agent-loop` → `agent-loop`), not
      # `webhook:agent-loop`: with the latter the controller looked for a service called "webhook"
      # ("notification service 'webhook' is not supported") and EVERY delivery since 2026-07-27 failed —
      # argocd_notifications_deliveries_total{succeeded="false"} 150 / succeeded 0 on 2026-10-04, found
      # when the controllers were first scraped (argocd/resources/argocd-metrics/). The chain below this
      # hop was unit-exercised and replay-pinned; the hop itself was dead. ArgoCDNotificationDeliveryFailing
      # now alerts on this class.
      subscriptions = [
        { recipients = ["agent-loop"], triggers = ["on-health-degraded"] },
      ]
    }
    dex   = { resources = { requests = { cpu = "25m", memory = "64Mi" }, limits = { memory = "128Mi" } } } # ~25Mi
    redis = { resources = { requests = { cpu = "25m", memory = "64Mi" }, limits = { memory = "128Mi" } } } # ~13Mi
  })]
}

# LAN-reachable VIP for the ArgoCD UI (Cilium BGP via the bgp=advertise label + LB-IPAM
# annotation). HTTP only — HAProxy terminates TLS at argocd.teststuff.net.
resource "kubernetes_service" "argocd_lb" {
  metadata {
    name        = "argocd-server-lb"
    namespace   = "argocd"
    labels      = { bgp = "advertise" }
    annotations = { "lbipam.cilium.io/ips" = local.argocd_lb_ip }
  }
  spec {
    type = "LoadBalancer"
    selector = {
      "app.kubernetes.io/name"     = "argocd-server"
      "app.kubernetes.io/instance" = "argocd"
    }
    port {
      name        = "http"
      port        = 80
      target_port = 8080
      protocol    = "TCP"
    }
  }
  depends_on = [helm_release.argocd]
}

# Repo credential: the homelab repo is private, so ArgoCD needs a read token to pull it
# from GitHub. The PAT comes from KeePass (TF_VAR_argocd_github_pat). This is the only
# git credential ArgoCD needs during bootstrap; post-Forgejo-cutover it's delivered via
# ESO instead.
resource "kubernetes_secret" "argocd_repo_github" {
  metadata {
    name      = "repo-homelab-github"
    namespace = "argocd"
    labels    = { "argocd.argoproj.io/secret-type" = "repository" }
  }
  data = {
    type     = "git"
    url      = var.argocd_repo_url
    username = "git" # fine-grained PAT: username is ignored, token is the password
    password = var.argocd_github_pat
  }
  depends_on = [helm_release.argocd]
}

# Read credential for app repos ArgoCD reconciles (per ADR-004 per-app-repo). Same PAT
# (org-scoped). Add more entries as apps onboard, or switch to an org creds-template.
resource "kubernetes_secret" "argocd_repo_snore_recorder" {
  metadata {
    name      = "repo-snore-recorder-github"
    namespace = "argocd"
    labels    = { "argocd.argoproj.io/secret-type" = "repository" }
  }
  data = {
    type     = "git"
    url      = "https://github.com/teststuffstash/snore-recorder.git"
    username = "git"
    password = var.argocd_github_pat
  }
  depends_on = [helm_release.argocd]
}

# (Removed: repo-sleep-tracking-github credential. FU-025 extracted the sleep stack into the PUBLIC
# sleep-iac repo, so ArgoCD no longer reads the private sleep-tracking.git — the child apps source
# sleep-iac anonymously. The credential is unused; deleted here + from the argocd/README secret table.)

# Read credential for oracle-iac — unlike sleep-iac it is PRIVATE (permanently), so the root
# `oracle` app + its children can't read it anonymously. Same org PAT as the other credentials;
# if the PAT is fine-grained/repo-scoped, oracle-iac must be added to its repository list.
resource "kubernetes_secret" "argocd_repo_oracle_iac" {
  metadata {
    name      = "repo-oracle-iac-github"
    namespace = "argocd"
    labels    = { "argocd.argoproj.io/secret-type" = "repository" }
  }
  data = {
    type     = "git"
    url      = "https://github.com/teststuffstash/oracle-iac.git"
    username = "git"
    password = var.argocd_github_pat
  }
  depends_on = [helm_release.argocd]
}

# Read credential for idp-iac — PRIVATE like oracle-iac, same org PAT (idp-iac must be in its
# repository list). It exists before the root `idp` app and the agent-fixer generator that need it:
# an ApplicationSet generator that cannot read its repo stops the whole set from reconciling.
resource "kubernetes_secret" "argocd_repo_idp_iac" {
  metadata {
    name      = "repo-idp-iac-github"
    namespace = "argocd"
    labels    = { "argocd.argoproj.io/secret-type" = "repository" }
  }
  data = {
    type     = "git"
    url      = "https://github.com/teststuffstash/idp-iac.git"
    username = "git"
    password = var.argocd_github_pat
  }
  depends_on = [helm_release.argocd]
}

# OCI Helm credential for the ghcr charts registry. NEW capability: until now every ArgoCD OCI chart
# pull was PUBLIC (sleep-ingester's `charts/sleep-ingester` is a public package, pulled anon), so no
# helm/OCI credential existed. The oracle-fleet-ingester chart is published PRIVATE (inherits the
# private oracle-fleet repo's visibility), so ArgoCD needs to authenticate to pull it. This is a
# `type=helm`/`enableOCI` repository cred keyed on the registry URL, so it covers EVERY app whose
# `repoURL` is `ghcr.io/teststuffstash/charts` — i.e. sleep-ingester's (public) chart pull becomes
# authenticated too. Harmless (the token reads public packages) and avoids a second charts repo. The
# password is a CLASSIC PAT with `read:packages` — fine-grained PATs cannot grant packages scope;
# from KeePass (`homelab-github-actions-runner-read-packages`), TF_VAR-injected like the git PAT.
# (The in-cluster image pull uses a separate ESO dockerconfigjson provisioned in oracle-iac.)
resource "kubernetes_secret" "argocd_repo_ghcr_charts_oci" {
  metadata {
    name      = "repo-ghcr-charts-oci"
    namespace = "argocd"
    labels    = { "argocd.argoproj.io/secret-type" = "repository" }
  }
  data = {
    type      = "helm"
    name      = "ghcr-charts"
    url       = "ghcr.io/teststuffstash/charts"
    enableOCI = "true"
    username  = "teststuffstash" # ghcr: any non-empty user; the classic PAT is the password
    password  = var.ghcr_read_packages_token
  }
  depends_on = [helm_release.argocd]
}

# Forgejo's Helm chart is published ONLY as an OCI artifact (code.forgejo.org/forgejo-helm), so
# ArgoCD needs it registered as an OCI helm repository before it can pull the chart — this is what
# a plain HTTP chart repo (metrics-server, kube-prometheus-stack) needs no equivalent of. Anonymous:
# the registry serves the chart without credentials, so there is no secret here beyond the pointer
# itself. Added 2026-08-04 with FU-136 release 3 (argocd/platform/forgejo.yaml).
resource "kubernetes_secret" "argocd_repo_forgejo_oci" {
  metadata {
    name      = "repo-forgejo-helm-oci"
    namespace = "argocd"
    labels    = { "argocd.argoproj.io/secret-type" = "repository" }
  }
  data = {
    type      = "helm"
    name      = "forgejo-helm"
    url       = "code.forgejo.org/forgejo-helm"
    enableOCI = "true"
  }
  depends_on = [helm_release.argocd]
}

# Kargo's Helm chart is published ONLY as an OCI artifact (ghcr.io/akuity/kargo-charts) — the
# forgejo-helm shape above: an anonymous `enableOCI` pointer, no credential (the package is public).
# Consumer: argocd/platform/kargo.yaml. A DIFFERENT registry path from repo-ghcr-charts-oci
# (ghcr.io/teststuffstash/charts), so that authenticated entry does not cover it.
resource "kubernetes_secret" "argocd_repo_kargo_oci" {
  metadata {
    name      = "repo-kargo-charts-oci"
    namespace = "argocd"
    labels    = { "argocd.argoproj.io/secret-type" = "repository" }
  }
  data = {
    type      = "helm"
    name      = "kargo-charts"
    url       = "ghcr.io/akuity/kargo-charts"
    enableOCI = "true"
  }
  depends_on = [helm_release.argocd]
}

# ---------------------------------------------------------------------------
# 2 · Infisical bootstrap secrets (seeded here; ArgoCD/CNPG reference them by name)
#     These are NOT in git and NOT ArgoCD-managed, so ArgoCD never prunes them.
# ---------------------------------------------------------------------------
resource "kubernetes_namespace" "infisical" {
  metadata { name = "infisical" }
}

# Backend env (infisical.kubeSecretRef). ENCRYPTION_KEY + AUTH_SECRET must be stable —
# if Infisical auto-generated them they'd rotate under the data and lock you out.
resource "kubernetes_secret" "infisical_secrets" {
  metadata {
    name      = "infisical-secrets"
    namespace = kubernetes_namespace.infisical.metadata[0].name
  }
  data = {
    ENCRYPTION_KEY = var.infisical_encryption_key
    AUTH_SECRET    = var.infisical_auth_secret
    SITE_URL       = "https://infisical.teststuff.net"
  }
}

# DB connection string (postgresql.useExistingPostgresSecret → key DB_CONNECTION_URI).
resource "kubernetes_secret" "infisical_db" {
  metadata {
    name      = "infisical-db"
    namespace = kubernetes_namespace.infisical.metadata[0].name
  }
  data = { DB_CONNECTION_URI = local.infisical_db_uri }
}

# Super-admin credentials for the chart's autoBootstrap job (envFrom this secret →
# `infisical bootstrap`). Creates the first admin non-interactively instead of the
# "Create your first Super Admin Account" screen. Creds live in KeePass.
resource "kubernetes_secret" "infisical_bootstrap_credentials" {
  metadata {
    name      = "infisical-bootstrap-credentials"
    namespace = kubernetes_namespace.infisical.metadata[0].name
  }
  data = {
    INFISICAL_ADMIN_EMAIL    = var.infisical_admin_email
    INFISICAL_ADMIN_PASSWORD = var.infisical_admin_password
  }
}

# App-role password for the CNPG cluster's bootstrap (initdb.secret). basic-auth type;
# username MUST equal the initdb owner. Same password tofu used to build the URI above,
# so the two always agree.
resource "kubernetes_secret" "infisical_pg_app" {
  metadata {
    name      = "infisical-pg-app"
    namespace = kubernetes_namespace.infisical.metadata[0].name
  }
  type = "kubernetes.io/basic-auth"
  data = {
    username = "infisical"
    password = var.infisical_db_password
  }
}

# ---------------------------------------------------------------------------
# 3 · Root app-of-apps — hands control to git (argocd/platform/)
# ---------------------------------------------------------------------------
resource "helm_release" "argocd_apps" {
  name       = "argocd-apps"
  namespace  = "argocd"
  repository = "https://argoproj.github.io/argo-helm"
  chart      = "argocd-apps"
  version    = var.argocd_apps_chart_version
  # Release history capped at 3 (FU-304, 2026-10-05: 6 revisions; the provider default 0 =
  # unbounded) — see cilium.tf.
  max_history = 3

  values = [yamlencode({
    applications = {
      platform = {
        namespace = "argocd"
        project   = "default"
        source = {
          repoURL        = var.argocd_repo_url
          targetRevision = "master"
          path           = "argocd/platform"
          directory      = { recurse = false }
        }
        destination = { server = "https://kubernetes.default.svc", namespace = "argocd" }
        syncPolicy = {
          automated   = { prune = true, selfHeal = true }
          syncOptions = ["CreateNamespace=true", "ApplyOutOfSyncOnly=true"]
        }
      }
      # Root app-of-apps for the sleep stack — now sourced from the standalone **public sleep-iac
      # repo** (FU-025, docs/sleep-iac.md), not homelab's argocd/sleep/. It reconciles the three
      # child Applications in sleep-iac/apps/ (each `project: sleep`, the tenancy boundary above).
      # This root app stays platform-owned (`project: default`) and reads sleep-iac anonymously —
      # the repo is public, so no ArgoCD repository credential. A deploy is now a version-bump PR in
      # sleep-iac; homelab only owns the platform + this pointer. Child NAMES are unchanged, so the
      # source flip adopts the existing Applications/resources in place (no prune, no recreate).
      sleep = {
        namespace = "argocd"
        project   = "default"
        source = {
          repoURL        = "https://github.com/teststuffstash/sleep-iac.git"
          targetRevision = "master"
          path           = "apps"
          directory      = { recurse = false }
        }
        destination = { server = "https://kubernetes.default.svc", namespace = "argocd" }
        syncPolicy = {
          automated   = { prune = true, selfHeal = true }
          syncOptions = ["CreateNamespace=true", "ApplyOutOfSyncOnly=true"]
        }
      }
      # Root app-of-apps for the oracle stack — same three-layer shape as `sleep` above
      # (docs/oracle-iac.md), sourced from the PRIVATE oracle-iac repo (read via the
      # repo-oracle-iac-github credential). Children in oracle-iac/apps/ set `project: oracle`
      # (argocd/platform/oracle-project.yaml). apps/ is a seeded skeleton until the fleet
      # publishes its first chart — an empty directory source syncs clean with zero resources.
      # (Bring-up completed 2026-07-08 in the docs/oracle-iac.md order — content pushed before
      # this root app landed; never flip a root app's source ahead of its content,
      # docs/sleep-iac.md §Risks.)
      oracle = {
        namespace = "argocd"
        project   = "default"
        source = {
          repoURL        = "https://github.com/teststuffstash/oracle-iac.git"
          targetRevision = "master"
          path           = "apps"
          directory      = { recurse = false }
        }
        destination = { server = "https://kubernetes.default.svc", namespace = "argocd" }
        syncPolicy = {
          automated   = { prune = true, selfHeal = true }
          syncOptions = ["CreateNamespace=true", "ApplyOutOfSyncOnly=true"]
        }
      }
      # Root app-of-apps for the circles stack (chainless pilot, bootstrap 2026-08-03) — same
      # three-layer shape as `sleep`: circles-iac is PUBLIC (operator ruling 2026-08-03, the
      # --public-applies-to-the-iac rule), so this root app reads it anonymously — NO repo
      # credential, NO ArgoCD PAT-list entry. Children in circles-iac/apps/ set
      # `project: circles` (argocd/platform/circles-project.yaml); apps/ carries the `circles`
      # infra Application over an empty placeholder dir until the first chart pin lands.
      # Content was pushed 2026-08-03 BEFORE this root app (docs/sleep-iac.md §Risks ordering).
      circles = {
        namespace = "argocd"
        project   = "default"
        source = {
          repoURL        = "https://github.com/teststuffstash/circles-iac.git"
          targetRevision = "master"
          path           = "apps"
          directory      = { recurse = false }
        }
        destination = { server = "https://kubernetes.default.svc", namespace = "argocd" }
        syncPolicy = {
          automated   = { prune = true, selfHeal = true }
          syncOptions = ["CreateNamespace=true", "ApplyOutOfSyncOnly=true"]
        }
      }
      # Root app-of-apps for the idp stack — the `oracle` shape: PRIVATE idp-iac, read via the
      # repo-idp-iac-github credential. Children in idp-iac/apps/ set `project: idp`
      # (argocd/platform/idp-project.yaml). ⚠ Merge only once idp-iac has its apps/ content
      # (docs/sleep-iac.md §Risks): the management box applies this release by itself.
      idp = {
        namespace = "argocd"
        project   = "default"
        source = {
          repoURL        = "https://github.com/teststuffstash/idp-iac.git"
          targetRevision = "master"
          path           = "apps"
          directory      = { recurse = false }
        }
        destination = { server = "https://kubernetes.default.svc", namespace = "argocd" }
        syncPolicy = {
          automated   = { prune = true, selfHeal = true }
          syncOptions = ["CreateNamespace=true", "ApplyOutOfSyncOnly=true"]
        }
      }
    }
  })]

  # Needs the Application CRD installed by the argo-cd chart first.
  depends_on = [helm_release.argocd]
}

output "argocd_url" {
  value = "https://argocd.teststuff.net  (direct: http://${local.argocd_lb_ip})"
}

output "argocd_admin_password_hint" {
  value = "kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d  → store in KeePass"
}

output "infisical_url" {
  value = "https://infisical.teststuff.net  (direct: http://${local.infisical_lb_ip})"
}
