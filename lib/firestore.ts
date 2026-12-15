import { Firestore } from "@google-cloud/firestore";
import { ExternalAccountClient, GoogleAuth } from "google-auth-library";
import { getVercelOidcToken } from "@vercel/oidc";

// One Firestore client per server process.
//
// - FIRESTORE_EMULATOR_HOST set (local runs, E2E): the client talks to the emulator, no credentials.
// - On Vercel: Vercel's OIDC token is swapped for Google credentials through Workload Identity Federation,
//   so no service-account key is stored anywhere. Needs the GCP_* variables below.
// - Otherwise: Application Default Credentials (gcloud auth application-default login on a Mac).
let cachedFirestore: Firestore | undefined;

function vercelAuthClient() {
    const projectNumber = process.env.GCP_PROJECT_NUMBER;
    const poolId = process.env.GCP_WORKLOAD_IDENTITY_POOL_ID;
    const providerId = process.env.GCP_WORKLOAD_IDENTITY_POOL_PROVIDER_ID;
    const serviceAccount = process.env.GCP_SERVICE_ACCOUNT_EMAIL;

    if (!projectNumber || !poolId || !providerId || !serviceAccount) {
        return undefined;
    }

    const client = ExternalAccountClient.fromJSON({
        type: "external_account",
        audience: `//iam.googleapis.com/projects/${projectNumber}/locations/global/workloadIdentityPools/${poolId}/providers/${providerId}`,
        subject_token_type: "urn:ietf:params:oauth:token-type:jwt",
        token_url: "https://sts.googleapis.com/v1/token",
        service_account_impersonation_url: `https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/${serviceAccount}:generateAccessToken`,
        subject_token_supplier: {
            getSubjectToken: () => getVercelOidcToken(),
        },
    });

    if (!client) {
        throw new Error("Could not set up Google credentials from Vercel OIDC");
    }

    return client;
}

// Credentials for other Google Cloud APIs (starting the review job): the same identity Firestore uses.
export async function getGoogleAccessToken() {
    const vercel = vercelAuthClient();
    const client =
        vercel ??
        (await new GoogleAuth({ scopes: ["https://www.googleapis.com/auth/cloud-platform"] }).getClient());
    const { token } = await client.getAccessToken();

    if (!token) {
        throw new Error("Could not get a Google access token");
    }

    return token;
}

function createFirestore() {
    const projectId = process.env.GCP_PROJECT_ID;

    if (!projectId) {
        throw new Error("Missing GCP_PROJECT_ID");
    }

    const useEmulator = Boolean(process.env.FIRESTORE_EMULATOR_HOST);
    const authClient = useEmulator ? undefined : vercelAuthClient();

    return new Firestore({
        projectId,
        databaseId: process.env.FIRESTORE_DATABASE_ID || "(default)",
        ignoreUndefinedProperties: true,
        // REST instead of gRPC: faster cold starts on serverless functions. The emulator path is gRPC only:
        // over REST the client still asks for Google credentials.
        preferRest: !useEmulator,
        ...(authClient ? { authClient } : {}),
    });
}

export function getFirestore() {
    if (!cachedFirestore) {
        cachedFirestore = createFirestore();
    }

    return cachedFirestore;
}
