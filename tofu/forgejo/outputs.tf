output "mirror_targets" {
  description = "Forgejo teststuffstash-mirror/<repo> push targets, one per GitHub teststuffstash repo."
  value       = sort([for r in forgejo_repository.mirror_target : r.full_name])
}

output "forgejo_repos" {
  description = "The Forgejo-only repos this root manages."
  value       = sort(keys(local.forgejo_repo_resources))
}
