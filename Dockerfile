# Loomspire — static build served by unprivileged nginx.
#
# The planner URL is baked in at build time (Vite inlines VITE_*), so it is a build arg:
# the compose file sets it to `/planner/plan`, which nginx proxies to the planner service
# on the same origin — no CORS, no key, nothing leaving the machine.

# ---------------------------------------------------------------- build the app
FROM node:22.13.0-alpine3.21 AS build
WORKDIR /app

# dependencies first, for layer caching
COPY package.json package-lock.json ./
RUN npm ci

COPY index.html vite.config.js ./
COPY src ./src

# The planner waits as long as a local model needs: 20 s, not the 4 s a hosted API justifies.
ARG VITE_PLANNER_URL=/planner/plan
ARG VITE_PLANNER_KEY=
ARG VITE_PLANNER_TIMEOUT_MS=20000
ENV VITE_PLANNER_URL=${VITE_PLANNER_URL}
ENV VITE_PLANNER_KEY=${VITE_PLANNER_KEY}
ENV VITE_PLANNER_TIMEOUT_MS=${VITE_PLANNER_TIMEOUT_MS}

RUN npm run build

# --------------------------------------------------------------- serve the app
# `nginx-unprivileged` is the same nginx, listening on 8080 as uid 101: no root process, no
# /var/run write, no capability to bind a privileged port.
FROM nginxinc/nginx-unprivileged:1.27.4-alpine AS runtime
# The base image ships a default server on :8080. Remove it so it cannot become the default
# virtual host and intercept requests before loomspire.conf (including /healthz).
RUN rm -f /etc/nginx/conf.d/default.conf
COPY deploy/nginx.conf /etc/nginx/conf.d/loomspire.conf
COPY --from=build /app/dist /usr/share/nginx/html

USER 101
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1

STOPSIGNAL SIGQUIT
CMD ["nginx", "-g", "daemon off;"]
