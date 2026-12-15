# Prod dev environment — runs the app locally against the hosted Firestore.
# Run: pnpm dev:prod
# Firestore uses your Google login: gcloud auth application-default login

# Public values
GCP_PROJECT_ID=cogent-silicon-274007
NEXT_PUBLIC_SITE_URL=http://localhost:3000
DETECTION_SERVICE_URL=https://go-board-detection-795978602142.asia-southeast1.run.app

# Secrets
DETECTION_API_KEY=op://Development/go-recorder-prod/DETECTION_API_KEY
OWNER_KEY=op://Development/go-recorder-prod/OWNER_KEY
