# Build the Slidev deck to a static SPA, then serve it with nginx.
#
# Built with the default root base ("/") so Slidev's hash-routed navigation targets
# stay at the root (#/2, not #/slides/2 — Slidev derives nav paths from BASE_URL).
# Traefik serves the deck under /slides (strip-prefix) and routes the deck's /assets
# to this container, so everything resolves while BASE_URL stays "/".

FROM node:22.22.3-alpine AS build
WORKDIR /slides
COPY slides/package.json ./
RUN npm install --no-audit --no-fund --legacy-peer-deps
COPY slides/ ./
RUN npm run build -- --out dist

FROM nginx:1.31.1-alpine
COPY docker/nginx/slides.conf /etc/nginx/conf.d/default.conf
COPY --from=build /slides/dist /usr/share/nginx/html
