#!/usr/bin/env bash
# Grant an ADK agent on Agent Runtime (Agent Identity) the project roles `agents-cli deploy` asks for, when
# the deploying account cannot read the project's IAM policy itself. Run in Cloud Shell:
#
#   bash scripts/grant_agent_roles.sh <reasoningEngine id> [<reasoningEngine id> ...]
#
# The roles are the ones agents-cli lists: call Gemini (aiplatform.user), use the project's APIs, see the
# project, read the API registry, and write logs and metrics.
set -euo pipefail

PROJECT_ID="${PROJECT_ID:-kpmg-lending-trans-sol}"
REGION="${REGION:-asia-south1}"
PROJECT_NUMBER="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')"
ORG_ID="${ORG_ID:-554362741846}"
ROLES="roles/aiplatform.user roles/serviceusage.serviceUsageConsumer roles/browser roles/cloudapiregistry.viewer roles/logging.logWriter roles/monitoring.metricWriter"

for engine in "$@"; do
  member="principal://agents.global.org-${ORG_ID}.system.id.goog/resources/aiplatform/projects/${PROJECT_NUMBER}/locations/${REGION}/reasoningEngines/${engine}"
  echo "Agent ${engine}"
  for role in $ROLES; do
    gcloud projects add-iam-policy-binding "$PROJECT_ID" --member "$member" --role "$role" \
      --condition None --quiet --format none && echo "  granted ${role}"
  done
done
