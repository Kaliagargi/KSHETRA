# Chilli check · Gujarat prototype

Open /chilli from the home screen or navigation. The pilot uses the existing session, with an isolated Node route and local SQLite volume. No changes to the soil model, jobs, API contract or fields database are required.

## Start with Docker Compose

1. Set GEMINI_API_KEY in the repository root .env file. Keep the file private. GEMINI_MODEL defaults to gemini-3.5-flash-lite and can be changed to a supported Gemini image model with structured output. The page is viewable without a key. Analysis stays disabled until a key is configured.
2. Run `docker compose up --build -d` from the repository root, then `docker compose logs prepare` for the local demo accounts. Keep those credentials private.
3. Visit http://localhost:3000/chilli and log in as farmer_demo. Use an approved non-identifying photo. Choose a view and optionally add crop details. Check the processing and Gemini consents. Each check can incur API charges. Optionally share rounded coordinates with Open-Meteo for current conditions. Only the weather result is sent to Gemini.
4. Inspect the visible signs and compare possible causes. Select any questions to answer or add more views. Each successful analysis is automatically saved. Use Print / Save PDF for a browser PDF.
5. Share a saved case with reviewers. Open a private browser window and sign in as centre_demo to view the queue. Record an independent opinion before viewing the model output. A request for more information reopens the case for the grower. Reopen the report in My reports to see changes.
6. Research permission is separate. Only reviewed, currently opted-in structured observations are exportable by centre or admin accounts. Withdrawal prevents future exports and cannot recall downloaded copies or previous API submissions. Remove cases separately using Delete.

## Scope

For a single local Docker host with distinct test accounts. The signed-in user's username is hashed with a per-database salt. Never reassign usernames. The separate chilli volume does not participate in irrigation account deletion, export or backup. Delete pilot reports before removing accounts. Photos are re-encoded, stripped of metadata and stored with the case on the local volume. Fields, answers and photos may still identify a grower. Use only approved non-sensitive test data. Restrict access to the host and volume. Do not expose this setup publicly. Cloud deployment needs persistent shared storage, immutable account identities, coordinated deletion and secrets configuration. The existing Lambda deployment is not configured for this prototype.

The UI uses a restricted vocabulary in English, Hindi and Gujarati. Some service errors, staff screens and review labels are English. Google Gemini receives new and prior photos, view types, context, weather if requested and structured replies. It does not receive expert labels. Bounding boxes are approximate model-generated regions. The evidence levels are qualitative and no treatment is prescribed. Cases support six images and ten rounds. The research view describes agreement, not disease accuracy. Do not mix these data with training or held-out datasets.

## Verification

Use Node 22.20 or newer in web. After npm ci run npm run lint, npm run build, npm run typecheck and npm test. To run only the isolated tests use `node --test tests/chilli.check.mjs`. Use the repository's Playwright setup with `npx playwright test e2e/chilli.spec.ts` against the running local stack. This browser check does not contact Gemini.

A separate optional live check sends a real image to Google and may cost money. Set GEMINI_API_KEY in the shell and use `node scripts/chilli-live.mjs --send-to-gemini approved-photo.jpg` from web only after confirming permission. No paid test is triggered by the build.
