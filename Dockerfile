# Loomspire — static build served by nginx.
#
# The planner URL is baked in at build time (Vite inlines VITE_*), so it is a build arg:
# the compose file sets it to `/planner/plan`, which nginx proxies to the planner service
# on the same origin — no CORS, no key, nothing leaving the machine.

# ---------------------------------------------------------------- build the app
FROM node:22-alpine AS build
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
FROM nginx:1.27-alpine AS runtime
RUN rm -f /etc/nginx/conf.d/default.conf
COPY deploy/nginx.conf /etc/nginx/conf.d/loomspire.conf
COPY --from=build /app/dist /usr/share/nginx/html

# the base image already drops privileges for worker processes; keep the default user
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1/ || exit 1
CMD ["nginx", "-g", "daemon off;"]
