#!/usr/bin/env bash
# Lets this repo's notification sender into the vLin Labs database. Run once in Google Cloud Shell.
# It makes no keys or passwords: Google trusts the sender only while it runs in victor-v-lin/Brief on the main branch.
# It is safe to run again. To undo it, delete the "notify" service account.
main() {
  set -euo pipefail
  local project=vlin-630d0 number=601965684490 repo=victor-v-lin/Brief
  local account="notify@$project.iam.gserviceaccount.com" pool="projects/$number/locations/global/workloadIdentityPools/github"
  export CLOUDSDK_CORE_DISABLE_PROMPTS=1
  say() { printf '\n%s\n' "$*"; }
  # A new account can take a few seconds to be recognized.
  again() { local i; for i in 1 2 3 4 5 6; do "$@" >/dev/null 2>/tmp/vlin_err && return 0; sleep 5; done; cat /tmp/vlin_err >&2; return 1; }

  if [ "$(gcloud projects describe "$project" --format='value(projectNumber)' 2>/dev/null)" != "$number" ]; then
    say "This Google account can't open the project $project. Switch to the account you use for Firebase, then run this again."; exit 1
  fi
  say "1 of 4: switching on the sign-in services (free)"
  gcloud services enable iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com firestore.googleapis.com --project "$project"
  say "2 of 4: making the notify account"
  gcloud iam service-accounts describe "$account" --project "$project" >/dev/null 2>&1 \
    || gcloud iam service-accounts create notify --project "$project" --display-name "vLin Labs notifications"
  again gcloud projects add-iam-policy-binding "$project" --member "serviceAccount:$account" --role roles/datastore.user --condition None
  say "3 of 4: trusting only $repo on main"
  gcloud iam workload-identity-pools describe github --project "$project" --location global >/dev/null 2>&1 \
    || gcloud iam workload-identity-pools create github --project "$project" --location global --display-name GitHub
  gcloud iam workload-identity-pools providers describe brief --project "$project" --location global --workload-identity-pool github >/dev/null 2>&1 \
    || again gcloud iam workload-identity-pools providers create-oidc brief --project "$project" --location global --workload-identity-pool github \
      --issuer-uri https://token.actions.githubusercontent.com \
      --attribute-mapping "google.subject=assertion.sub,attribute.repository=assertion.repository" \
      --attribute-condition "assertion.repository == '$repo' && assertion.ref == 'refs/heads/main'"
  say "4 of 4: letting it use the notify account"
  again gcloud iam service-accounts add-iam-policy-binding "$account" --project "$project" --role roles/iam.workloadIdentityUser \
    --member "principalSet://iam.googleapis.com/$pool/attribute.repository/$repo"
  say "All set. Notifications turn on by themselves the next time the sender runs, usually within an hour."
}
main "$@"
