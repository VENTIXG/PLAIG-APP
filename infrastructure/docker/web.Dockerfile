# syntax=docker/dockerfile:1
FROM node:25-alpine AS deps
WORKDIR /web
COPY apps/web/package.json apps/web/package-lock.json ./
# Optional CA bundle for TLS-intercepting proxies (see python.Dockerfile); never baked into the image.
RUN --mount=type=secret,id=extra_ca,required=false sh -c \
    'if [ -s /run/secrets/extra_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/extra_ca; fi; npm ci --no-audit --no-fund'

FROM node:25-alpine AS build
WORKDIR /web
ENV NEXT_TELEMETRY_DISABLED=1
# Rewrites are resolved at build time: the API origin must be known here.
ARG AG_API_ORIGIN=http://api:8000
ENV AG_API_ORIGIN=$AG_API_ORIGIN
# Largest request body (MB) the /api proxy passes on; it must exceed AG_MAX_UPLOAD_BYTES (next.config.ts).
ARG AG_PROXY_MAX_BODY_MB=110
ENV AG_PROXY_MAX_BODY_MB=$AG_PROXY_MAX_BODY_MB
# Release builds pass the commit; it changes the build tag that tells open tabs a new version is available.
ARG AG_BUILD_ID=
ENV AG_BUILD_ID=$AG_BUILD_ID
COPY --from=deps /web/node_modules ./node_modules
COPY apps/web ./
RUN npm run build

FROM node:25-alpine AS runtime
WORKDIR /web
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
RUN addgroup -S web && adduser -S web -G web
COPY --from=build --chown=web:web /web/.next/standalone ./
COPY --from=build --chown=web:web /web/.next/static ./.next/static
COPY --from=build --chown=web:web /web/public ./public
USER web
EXPOSE 3000
CMD ["node", "server.js"]
