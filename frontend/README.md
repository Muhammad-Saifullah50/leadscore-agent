# Lead qualifier frontend

The Next.js App Router UI submits synthetic leads to FastAPI and displays public
qualification reports and traces. Browser requests use the same origin; a
Next.js rewrite proxies `/api/*` to FastAPI. By default, the development proxy
targets `http://127.0.0.1:8000`. Set `API_SERVER_ORIGIN` in `.env.local` if the
backend is elsewhere, then restart Next.js. See the repository-root
[`README.md`](../README.md) for local setup, API configuration, and tests.

The production Docker image uses Next.js standalone output:

```bash
npm ci
npm run lint
npm run build
```
