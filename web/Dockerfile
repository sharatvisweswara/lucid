FROM node:22-alpine@sha256:1314fb30ec37592d5845e5a160d522c0e680972aa534549940b8d73bde88481a AS build

WORKDIR /app/web

# Only a public initial suggestion. Every client can choose its own saved origin.
ARG VITE_DEFAULT_BACKEND_ORIGIN=http://127.0.0.1:8000
ENV VITE_DEFAULT_BACKEND_ORIGIN=${VITE_DEFAULT_BACKEND_ORIGIN}

# Alpine splits the SVG/MSVG decoder used by icon generation from the CLI.
RUN apk add --no-cache imagemagick imagemagick-svg py3-pillow python3
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY src-tauri/icons ../src-tauri/icons
COPY web/ ./
RUN npm run build

# Serve built assets without npm, dev dependencies or Vite's preview server.
FROM nginx:stable-alpine@sha256:901e593c95dc85f5a729f5765516321366ef4ac401821431d408897e95287d0a
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/web/dist /usr/share/nginx/html
ARG LUCID_REVISION=unknown
ARG LUCID_VERSION=dev
LABEL org.opencontainers.image.source="https://github.com/sharatvisweswara/lucid" \
      org.opencontainers.image.revision="${LUCID_REVISION}" \
      org.opencontainers.image.version="${LUCID_VERSION}"

EXPOSE 4173
