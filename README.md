# Doneshot

Foto machen. Arbeit bewiesen.

## Starten

```powershell
copy .env.example .env      # BASE_URL anpassen
docker compose up -d --build
docker compose logs web     # hier steht lokal der Anmeldelink
```

Dann BASE_URL öffnen (Standard: http://localhost:8000).

## Tests

```powershell
docker compose run --rm --build test
```

## Vor dem Livegang

HTTPS per Reverse Proxy, SMTP in `.env`, eigenes `POSTGRES_PASSWORD`, Backups der Volumes.
Hinter einem Proxy `--proxy-headers --forwarded-allow-ips=<Proxy-IP>` an uvicorn geben,
sonst teilen sich alle Besucher ein Rate Limit.
