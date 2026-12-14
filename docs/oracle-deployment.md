# Oracle deployment guide

This repository is packaged for Docker Compose on an Oracle Cloud Infrastructure
(OCI) compute instance. **The guide prepares a deployment; it does not deploy
anything by itself.** You need an OCI tenancy, a host/domain, Neon credentials,
and an OpenRouter API key.

## 1. Prepare the OCI host

Provision a supported Linux compute instance and install Docker Engine with the
Compose plugin using the official instructions for that distribution. In the
OCI Network Security Group/security list and host firewall:

- Allow SSH only from your administration IP range.
- Allow public HTTPS (443), and HTTP (80) if required for certificate issuance
  or redirection.
- Do not expose container ports 3000 or 8000 publicly.
- Keep Neon access on its TLS-enabled connection; do not open a database port
  on the instance.

Place a TLS-terminating reverse proxy in front of the containers. A starter
Nginx virtual-host template is in [`deploy/oracle/nginx.conf`](../deploy/oracle/nginx.conf);
replace the hostname and certificate paths. It routes `/` to the frontend and
`/api/` plus `/health` to FastAPI. The proxy should append/overwrite
`X-Forwarded-For` safely rather than blindly trusting a client-supplied value.

## 2. Configure secrets on the host

Clone the repository and create a root-owned environment file. Do not commit or
copy this file into a public artifact:

```bash
cp .env.example .env
chmod 600 .env
```

Set at least:

- `DATABASE_URL`: Neon PostgreSQL connection string with `sslmode=require`.
- `RATE_LIMIT_HMAC_SECRET`: a randomly generated, stable secret; changing it
  resets the effective daily quota buckets.
- `OPENROUTER_API_KEY`: provider credential.
- `CORS_ALLOWED_ORIGINS`: the exact public frontend origin(s), for example
  `https://leads.example.com`.
- `TRUSTED_PROXY_IPS`: only the direct proxy peer IP/CIDR as seen by the API
  container. When a proxy/load balancer chain is present, configure each
  forwarding hop deliberately; do not trust a broad network range without
  understanding which workloads can send traffic from it.
- `API_SERVER_ORIGIN`: for the Docker Compose build, this is set to
  `http://api:8000` so Next.js server-side rewrites can reach FastAPI on the
  private Compose network. It is not exposed to the browser.

For managed deployments, prefer storing database/provider credentials in OCI
Vault and injecting them into the backend runtime. Never pass secrets as Docker
build arguments or add them to frontend environment variables.

## 3. Build and start

```bash
docker compose --env-file .env build
docker compose --env-file .env up -d
docker compose ps
curl http://127.0.0.1:8000/health
```

Compose binds the API and frontend to loopback by default. Configure the
reverse proxy to reach `127.0.0.1:3000` and `127.0.0.1:8000`. Confirm that
forwarded-IP trust matches the peer address the API actually sees from the
proxy; do not assume the public load-balancer address is also the container's
direct peer.

The first qualification/history API request idempotently initializes the Neon
schema and seed CRM rows. `/health` is a liveness check and does not prove that
Neon or the model provider is ready.

## 4. Verify and operate

- Open the HTTPS frontend and submit one of the synthetic presets.
- Confirm that the response opens `/dashboard?run_id=<uuid>` and that refresh
  preserves the selected run.
- Check `/api/v1/leads` and `/api/v1/leads/{run_id}` through the reverse proxy.
- Confirm backend logs and proxy access logs do not include Neon credentials,
  provider keys, or unnecessary lead details.
- Check `docker compose logs --tail=100 api frontend` during diagnosis. Never
  paste environment dumps into tickets or public logs.
- Keep the instance patched and take database backups/retention decisions in
  Neon; the application does not implement a backup service.

To update, fetch the reviewed revision, rebuild, and recreate the containers:

```bash
git pull --ff-only
docker compose --env-file .env build
docker compose --env-file .env up -d
```

This is a low-volume portfolio deployment recipe, not a production availability
or security certification. The public dashboard intentionally exposes
submissions; only use synthetic demo data.
