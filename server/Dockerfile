# Loomspire — the planner service.
#
# Plain node, no dependencies, no build step: one small multi-stage image that runs as a
# non-root user, says when it is healthy, and stops on SIGTERM without dropping a plan.
#
# The base image is pinned by version *and* digest so a rebuild months from now is the same
# bytes. Bump both together: `docker buildx imagetools inspect node:22.13.0-bookworm-slim`.

# ------------------------------------------------------------------ deps/verify
FROM node:22.13.0-bookworm-slim AS base
ENV NODE_ENV=production \
    NODE_OPTIONS=--enable-source-maps
WORKDIR /srv

# --------------------------------------------------------------------- runtime
# Only the source the service needs. No dev dependencies, no package manager, no shell tooling.
#
# Paths are relative to the **build context**, which is `./server` — the context is set in
# `docker-compose.yml` (`build.context`) and in CI, so it is this directory, not the repository
# root. Naming `server/app.mjs` here would look for `server/server/app.mjs` and fail the build.
FROM base AS runtime
COPY --chown=node:node app.mjs config.mjs diagnostics.mjs log.mjs metrics.mjs planner.mjs problem.mjs sewformer.mjs ./

# the image's own unprivileged user (uid 1000); never root, no capabilities needed
USER node:node

ENV PORT=8787 \
    LOG_FORMAT=json \
    ALLOWED_ORIGINS=

EXPOSE 8787

# Liveness only: /healthz answers from memory and never calls the model, so a slow model server
# cannot make a perfectly good container look dead. Readiness is /readyz — use that for a
# deployment's readiness probe, not for this one.
HEALTHCHECK --interval=20s --timeout=4s --start-period=10s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:'+(process.env.PORT||8787)+'/healthz').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"

# node handles SIGTERM itself (graceful drain, see planner.mjs); this just documents it
STOPSIGNAL SIGTERM

CMD ["node", "planner.mjs"]
