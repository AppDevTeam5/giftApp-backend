# Deploying on a Google Cloud VM

The app runs as one Docker container. SQLite lives on a named volume, so a
new image does not wipe the database. No Docker Hub account was published for
this repo, so the image name in `docker-compose.yml` is
`appdevteam5/giftapp-backend` (the GitHub org, lowercased). Push there, or
change the image line to the account you actually use.

## One-time setup

1. Create a small Compute Engine VM (Debian or Ubuntu) and open TCP port 8000
   in the VPC firewall, limited to the people who should reach the API.
2. Install Docker Engine and the Docker Compose plugin.
3. Clone this repository onto the VM and `cd` into it.
4. Copy `.env.example` to `.env` and set real values. `DATABASE_FILE` in
   `.env` is ignored by Compose: the compose file sets it to
   `/data/giftapp.db`, which is the file on the volume. Put `LLM_API_KEY` and
   `LLM_MODEL` in `.env`. Do not commit `.env`.
5. Build and push the image from a machine that is logged in to Docker Hub
   (or from the VM):

```
docker build -t appdevteam5/giftapp-backend:latest .
docker push appdevteam5/giftapp-backend:latest
```

6. On the VM:

```
docker compose up -d
```

The container runs `flask db upgrade` before gunicorn, and the app runs it
again on startup. The first boot creates `/data/giftapp.db`.

7. Check the health URL. A live database returns `{"status": "ok"}`.

```
curl http://127.0.0.1:8000/
```

8. Load the shared festivals once:

```
docker compose exec backend python scripts/seed_festivals.py
```

Running that again does not create duplicates.

## A new version

On the build machine, build and push a new image (tag `latest`, or a version
tag and point `docker-compose.yml` at it). On the VM:

```
docker compose pull
docker compose up -d
```

`flask db upgrade` runs on startup, so a new migration is applied before
gunicorn takes traffic. The volume keeps the sqlite file.

## Back up the database

The sqlite file is the only data. Copy it while the app is stopped so the
copy is not half-written:

```
docker compose stop backend
docker compose run --rm --no-deps --entrypoint cat backend /data/giftapp.db > giftapp-backup.db
docker compose start backend
```

That reads the file off the volume through a one-off container, so the copy
is not taken while gunicorn is writing. Keep the backup off the VM. To
restore, stop the app, copy the file back onto the volume at
`/data/giftapp.db`, and start again.

## Logs

Request lines go to stdout (method, path, status, duration). The path does
not include the query string. Follow them with:

```
docker compose logs -f backend
```
