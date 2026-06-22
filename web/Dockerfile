FROM node:22-alpine AS build

WORKDIR /app/web

ARG VITE_DEFAULT_BACKEND_ORIGIN=http://127.0.0.1:8000
ENV VITE_DEFAULT_BACKEND_ORIGIN=${VITE_DEFAULT_BACKEND_ORIGIN}

RUN apk add --no-cache imagemagick py3-pillow python3

COPY web/package.json web/package-lock.json ./
RUN npm ci

COPY src-tauri/icons ../src-tauri/icons
COPY web/ ./

RUN npm run build

FROM node:22-alpine

WORKDIR /app/web

COPY --from=build /app/web/package.json ./
COPY --from=build /app/web/node_modules ./node_modules
COPY --from=build /app/web/dist ./dist

EXPOSE 4173

CMD ["npm", "run", "preview", "--", "--host", "0.0.0.0", "--port", "4173"]
