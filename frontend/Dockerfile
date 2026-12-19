# Website image: the built static files plus Caddy. The Caddyfile is NOT baked in:
# the Helm chart mounts it at /etc/caddy/Caddyfile (see k8s/), and deploy/Caddyfile.example
# shows the same configuration for a plain server.
# Build from this directory:  docker build -t portal-web:0.1.0 .

FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts
COPY . .
RUN npm run build

FROM caddy:2.11-alpine
COPY --from=build /app/dist /srv/portal
# Run unprivileged; Caddy needs writable /data and /config, which the chart mounts as volumes.
USER 65532:65532
EXPOSE 8080
CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
