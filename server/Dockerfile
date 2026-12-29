# The local planner service: plain node, no dependencies, no build step.
FROM node:22-alpine

WORKDIR /srv
COPY planner.mjs ./

# run as the image's own unprivileged user
USER node
EXPOSE 8787

HEALTHCHECK --interval=20s --timeout=4s --start-period=10s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:'+(process.env.PORT||8787)+'/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"

CMD ["node", "planner.mjs"]
