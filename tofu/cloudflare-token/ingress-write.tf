# Scoped write token for the PublicRoute composition (FU-039 public ingress, ADR-101) — the
# in-cluster provider-terraform credential. v1 (2026-08-08) = the ROUTES leg only: DNS Write +
# Tunnel Write. v2 (2026-09-03, G-G goal #1302) adds the PROFILE legs the composition now renders
# per claim — zone-phase rulesets (cache / rate-limit / managed-skip / CORS) — because the first
# live consumer-profile apply died at Cloudflare with "Authentication error" while the cf-api-proxy
# allowlist (the OTHER layer) had already been widened. SSL stays out (no profile renders it).
# v3 (FU-250) adds the RUM leg (`cloudflare_web_analytics_site`/`_rule`, account-scoped
# /rum/site_info + /rum/v2/<ruleset>/rule): no group is NAMED Web Analytics/RUM, but the endpoint's
# API reference accepts Account Settings Write — the v2 403 was this token missing it (Cloudflare
# code 10000; the proxy allowlist already passed the paths). The group is account-wide; the
# cf-api-proxy allowlist is the layer that narrows it to RUM. The rule endpoints document no
# permission — the Workspace re-run after the apply proves them (record the outcome here).
# v4 (FU-250) adds Account Settings Read: Cloudflare gates every RUM GET (site list, site read) on
# Read alone — Write does not imply it — so the v3 token could POST but not look a site up or
# refresh one (live 403 10000 on GET /rum/site_info/list, 2026-11-30, after #4023).
# Storing this token in Infisical as CLOUDFLARE_INGRESS_WRITE is the ARMING act for the whole
# capability (the crossplane ExternalSecret stays NotReady until then).
locals {
  # name => id map flattened to the API's per-zone resource keys; one entry per product zone.
  ingress_zone_resources = { for name, id in var.ingress_zone_ids : "com.cloudflare.api.account.zone.${id}" => "*" }
}

resource "cloudflare_api_token" "ingress_write" {
  name = "homelab-ingress-write"

  # ⚠ POLICY ORDER IS LOAD-BEARING AND NOT STABLE ACROSS A MODIFY. Provider 5.x compares policies
  # positionally, and the API returns them in an order that FLIPPED on each of the two v2 modifies
  # (2026-09-03: sent account-first → read back zone-first; sent zone-first → read back
  # account-first — the policies are re-created with fresh ids on every modify, and the
  # read-back order follows those). So: every modify of this resource ends in "Provider produced
  # inconsistent result after apply" while succeeding on the wire (verify with
  # `GET /user/tokens/<id>` through the inventory-read token). The recipe is ONE more plan after
  # the apply and matching the file to the read-back order — never a second apply to "fix" the
  # order, which only flips it again. Account-first is what the API returned after the last
  # modify; keep it until a modify moves it. Upstream: cloudflare/terraform-provider-cloudflare
  # #5548, #5710 (fix PR#6440 covered account_token, not this shape).
  policies = [
    {
      effect = "allow"
      # sort(): the API returns permission_groups ascending by id (see observability-read.tf).
      permission_groups = [for gid in sort([
        data.cloudflare_api_token_permission_groups_list.tunnel_write.result[0].id,
        data.cloudflare_api_token_permission_groups_list.account_settings_write.result[0].id,
        data.cloudflare_api_token_permission_groups_list.account_settings_read.result[0].id,
      ]) : { id = gid }]
      resources = jsonencode(local.account_resource)
    },
    {
      effect = "allow"
      # sort(): the API returns permission_groups ascending by id (see observability-read.tf).
      permission_groups = [for gid in sort([
        data.cloudflare_api_token_permission_groups_list.dns_write.result[0].id,
        data.cloudflare_api_token_permission_groups_list.cache_settings_write.result[0].id,
        data.cloudflare_api_token_permission_groups_list.waf_write.result[0].id,
        data.cloudflare_api_token_permission_groups_list.zone_transform_rules_write.result[0].id,
      ]) : { id = gid }]
      resources = jsonencode(local.ingress_zone_resources)
    },
  ]

  expires_on = var.expires_on # renewal rides the FU-156 belt + the store script
}

output "ingress_write_token" {
  description = "PublicRoute composition credential. Store: wallet cloudflare-ingress-write + Infisical CLOUDFLARE_INGRESS_WRITE (the arming act)."
  value       = cloudflare_api_token.ingress_write.value
  sensitive   = true
}
