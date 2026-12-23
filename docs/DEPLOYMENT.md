# Deployment

## Docker

1. Create `.env` with `python -m legalmind setup` and fill it in.
2. Run `docker compose up --build`.
3. Open http://localhost:8501. The API documentation is at http://localhost:8000/docs.

The search models are built into the API image, so the first build downloads about 180 MB more. After changing `EMBEDDING_MODEL` or `RERANKER_MODEL`, change them in the image too, because the container does not download models.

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
- Put a reverse proxy with HTTPS in front. Expose the interface, and the API only if other programs need it.
- Block `/metrics` and `/health/ready` from the internet.
- Give the database user access to this database only, and limit which addresses can connect.
- Back up the database and the `app-data` volume, which holds the uploaded files.

## Health

| Address | Meaning |
|---|---|
| `/health/live` | The process runs |
| `/health/ready` | The database and at least one AI model are reachable |
| `/metrics` | Prometheus metrics: response time, model time, tokens, search stages |
