# Dufflepud

A media server for the Coracle nostr client.

# Installation Guide

First, get the repository and install dependencies. You'll need to have [uv](https://docs.astral.sh/uv/) installed.

```
git clone https://github.com/coracle-social/dufflepud.git
cd dufflepud
uv sync
```

Next, fill out the environment file by running `cp env.template env.local` and adding values for the linkpreview api and database url. If you're running this on a PaaS, you'll want to use their environment settings since env.local is not committed to version control.

Finally, enter `uv run ./start` to start the server.

# Docker

The image runs redis alongside the app, so it needs no other services. Mount a volume at `/data` to keep the kv store across containers, set `PORT` so gunicorn listens on all interfaces, and leave `REDIS_URL` unset so the app uses the bundled redis.

```
docker run -p 8000:8000 -e PORT=8000 -e MAX_CONTENT_LENGTH=33554432 -e BASE_URL=... -v dufflepud-data:/data ghcr.io/coracle-social/dufflepud
```
