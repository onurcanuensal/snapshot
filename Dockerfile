FROM python:3.13-slim AS css
ADD --chmod=755 https://github.com/tailwindlabs/tailwindcss/releases/download/v4.3.5/tailwindcss-linux-x64 /usr/local/bin/tailwindcss
COPY app /src/app
RUN tailwindcss -i /src/app/tailwind.css -o /src/app.css --minify

FROM python:3.13-slim AS base
WORKDIR /srv
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
COPY --from=css /src/app.css app/static/app.css

FROM base AS test
RUN pip install --no-cache-dir -r requirements-dev.txt
CMD ["pytest", "-q", "-p", "no:cacheprovider"]

FROM base AS web
RUN useradd --system app && mkdir /data && chown app /data
USER app
ENV DATA_DIR=/data
# No access log: URLs contain secret tokens, and IP addresses are not needed.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-access-log"]
