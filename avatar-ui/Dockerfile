# Edna avatar UI — build the React app, serve the static bundle with nginx.
# Build context is avatar-ui/. Standalone-only: the primary serving path is
# the fitme backend at /avatar/ (merged topology). Equivalently:
#   cd avatar-ui && docker build .
# .dockerignore keeps host node_modules/ and dist/ out of the context.

FROM node:22-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY . ./
RUN npm run build

FROM nginx:alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/dist /usr/share/nginx/html
EXPOSE 80
