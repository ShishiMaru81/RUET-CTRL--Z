# Deployment plan

- Build within the announced window in a new GitHub repository. Keep it private during the live round and make it accessible to organizers on the official schedule. Credit OpenAI Codex and every runtime and test dependency.
- Run one Uvicorn worker on one Fly Machine in `sin` with a volume mounted at `/data` and `NIGHTWATCH_DB_PATH=/data/nightwatch.db`. Use the Fly Proxy's HTTPS service and GET health check. Keep automatic stopping off.
- Check the selected organization's Fly allowance, billing eligibility and region before creating resources. The always-on Machine and volume are metered resources. See [Fly pricing](https://fly.io/docs/about/pricing/) and [volume behavior](https://fly.io/docs/volumes/overview/).
- Before the cutoff, run Night 0 over HTTPS, post a synthetic event, restart the Machine and replay that event. Verify the same response and a subsequent balance check.
- Record the app URL, repository URL, deployed commit and explanation video URL. Submission requires explicit approval. Keep deployment and code frozen at the deadline and service available through December 14, 10:00 p.m. Dhaka time.

One Machine and one local volume give transactional recovery on the same volume. A host or volume failure can cause downtime or data loss.
