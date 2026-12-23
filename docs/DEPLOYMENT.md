# Deployment

## Docker

1. Create `.env` with `python -m legalmind setup` and fill it in.
2. Run `docker compose up --build`.
3. Open http://localhost:8501. The API is described at http://localhost:8501/docs.

The web app and the API are one container. When updating from the version with a separate `ui` container, add `--remove-orphans` once.

The search models are built into the image, so the first build downloads about 180 MB more. After changing `EMBEDDING_MODEL` or `RERANKER_MODEL`, change them in the image too, because the container does not download models.

### Password reset

Without email, people who forget their password are told to ask you for a link. Make one with:

```powershell
docker compose exec api python -m legalmind reset-link someone@example.com
```

It works once, for 30 minutes. To send links by email instead, fill in the `SMTP_` settings in `.env`. The reply to a reset request is the same whether or not the account exists.

### If the page stops opening

On a computer with little free memory, Windows can stop Docker's virtual machine. Docker starts the app again by itself, but http://localhost:8501 may stay closed. Close some programs and run `docker compose restart`.

### With a local database

`docker compose --profile local-db up --build` starts MongoDB with search included. Set this in `.env`:

```
MONGODB_URI=mongodb://mongo:27017/?directConnection=true
```

This image needs about 2 GB of free memory.

## Before others can reach it

- Set `APP_ENV=production`. The API then refuses to start with a weak `JWT_SECRET`.
- Put a reverse proxy with HTTPS in front. Set `APP_URL` to the public address, because reset links use it. The login cookie is then sent over HTTPS only.
- Block `/metrics` and `/health/ready` from the internet.
- Give the database user access to this database only, and limit which addresses can connect.
- Back up the database and the `app-data` volume, which holds the uploaded files.

## Health

| Address | Meaning |
|---|---|
| `/health/live` | The process runs |
| `/health/ready` | The database and at least one AI model are reachable |
| `/metrics` | Prometheus metrics: response time, model time, tokens, search stages |
