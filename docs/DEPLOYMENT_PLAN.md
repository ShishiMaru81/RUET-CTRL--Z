# Deployment plan

- Build within the announced window in a new GitHub repository. Keep it private during the live round and make it accessible to organizers on the official schedule. Credit OpenAI Codex and every runtime and test dependency.
- Run one Uvicorn worker on one Fly Machine in `sin` with a volume mounted at `/data` and `NIGHTWATCH_DB_PATH=/data/nightwatch.db`. Use the Fly Proxy's HTTPS service and GET health check. Keep automatic stopping off.
- Check the selected organization's Fly allowance, billing eligibility and region before creating resources. The always-on Machine and volume are metered resources. See [Fly pricing](https://fly.io/docs/about/pricing/) and [volume behavior](https://fly.io/docs/volumes/overview/).
- Before the cutoff, run Night 0 over HTTPS, post a synthetic event, restart the Machine and replay that event. Verify the same response and a subsequent balance check.
- Record the app URL, repository URL, deployed commit and explanation video URL. Submission requires explicit approval. Keep deployment and code frozen at the deadline and service available through December 14, 10:00 p.m. Dhaka time.

One Machine and one local volume give transactional recovery on the same volume. A host or volume failure can cause downtime or data loss.

## Provision after account and billing approval

Install the Fly CLI using the [official install instructions](https://fly.io/docs/flyctl/install/), then sign in and choose the intended organization. Confirm the app name in `fly.toml` is available and the organization can provision one 1 GB volume and one shared-CPU Machine with 512 MB RAM in `sin`.

```powershell
fly auth whoami
fly orgs list
$nightApp = 'name-selected-for-night-watch'
$nightOrg = 'organization-selected-for-night-watch'
fly apps create $nightApp --org $nightOrg
fly config validate --app $nightApp
fly volumes create nightwatch_data --size 1 --region sin --app $nightApp
fly deploy --app $nightApp --ha=false
fly machine list --app $nightApp
fly volumes list --app $nightApp
fly checks list --app $nightApp
```

Use the same name in both the CLI and `fly.toml`. Fly mounts the production volume at `/data`. Confirm the container user can write there before recording a verified deployment. The service needs no application secrets.

Verify the deployed commit with `git rev-parse HEAD` and test the public `GET /health`. Run the replay and use a second fresh synthetic session for the restart test. After a pre-deadline Machine restart, retry an already approved transfer with identical data and verify that the same response comes back and the following credit reflects only one debit. Record the deployment proof before freezing the release.

Build and start the container locally with Docker.

```powershell
docker build -t night-watch .
docker run --rm -p 127.0.0.1:8080:8080 -v nightwatch_data:/data night-watch
```
