# Verify Slack integration

This guide verifies the Slack OAuth setup flow and the channel-selection
validation in a local Hermione development environment. The Tauri desktop
client is a frontend client; the API and worker run separately.

## Automated checks

From the repository root:

```sh
task test -- tests/test_slack_adapter.py tests/test_api.py
cd web
npm test
npx tsc -p tsconfig.app.json --noEmit
npm run lint
git diff --check
```

The Slack/API backend tests should pass, the web suite should report all tests
passing, and TypeScript should report no errors. Lint may report the existing
warnings in `VirtualList.tsx` and `QuarantinePage.tsx`.

## Configure a Slack development app

1. Open the Slack app manifest at
   [`slack-app-manifest.yml`](slack-app-manifest.yml).
2. In [Slack app management](https://api.slack.com/apps), create an app from
   the manifest, or copy its values into an existing app.
3. Confirm the OAuth redirect URL exactly matches the running backend:

   ```text
   http://127.0.0.1:8000/api/streams/slack/oauth/callback
   ```

4. Copy the app's Client ID and Client Secret into the backend environment.
   For a manual local API process, add them to `.env`:

   ```dotenv
   SLACK_OAUTH_CLIENT_ID=your-client-id
   SLACK_OAUTH_CLIENT_SECRET=your-client-secret
   SLACK_OAUTH_REDIRECT_URI=http://127.0.0.1:8000/api/streams/slack/oauth/callback
   ```

   Do not put the secret in the web app, Tauri frontend, local storage, or
   source control.

## Start the local flow

Start Postgres and apply the schema, then run the API and web client in
separate terminals:

```sh
task db:up
task migrate
task api
```

In another terminal:

```sh
task web:dev
```

Open the Vite URL, set the backend origin to `http://127.0.0.1:8000` during
onboarding, and open Command Center → Slack.

## OAuth verification

1. Click **Connect Slack**.
2. Confirm the browser navigates to Slack's authorization page and the URL
   contains no access token.
3. Approve the requested read-only scopes in a Slack development workspace.
4. Confirm Slack redirects to the API callback and Hermione returns to the
   Slack setup view with a pending stream.
5. Confirm the stream is disabled until channels are selected.
6. Enter one to three channels the authorizing Slack user can access, then
   click **Activate snapshots**.
7. Confirm the stream becomes active and the selected channel names are shown.

For private channels, the authorizing user must already be a member. The
OAuth flow uses these user scopes: `channels:read`, `groups:read`,
`channels:history`, `groups:history`, and `users:read`.

## Channel validation verification

On the pending Slack setup screen, verify:

| Input | Expected result |
| --- | --- |
| Empty input | An accessible validation alert is visible; activation is disabled. |
| One ID, with surrounding whitespace | Activation is enabled and the submitted ID is trimmed. |
| Three IDs, including a duplicate | Activation is enabled and the request contains three unique trimmed IDs. |
| Four unique IDs | An accessible validation alert is visible; activation is disabled; no request is sent. |

Use a screen reader or browser accessibility tree to confirm the validation
message has `role="alert"`. For an API failure, temporarily make
`selectSlackChannels` reject in the focused component test and confirm the
error alert receives focus without changing the OAuth or active-stream flow.

## Security and callback checks

- Search backend logs and browser storage for `xoxp-`, `xoxb-`, the client
  secret, or raw Slack messages; none should appear.
- Confirm the API stores only the encrypted credential and bounded stream
  configuration; the browser receives stream metadata, never the bearer token.
- For a hosted deployment, replace the local callback with an HTTPS callback
  under your control and set the same URL in both Slack and
  `SLACK_OAUTH_REDIRECT_URI`.
