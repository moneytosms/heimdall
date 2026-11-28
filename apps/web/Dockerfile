FROM node:22-alpine AS build
WORKDIR /app
RUN corepack enable && corepack prepare pnpm@12.23.0 --activate
COPY apps/web/package.json apps/web/pnpm-lock.yaml apps/web/pnpm-workspace.yaml ./apps/web/
WORKDIR /app/apps/web
RUN pnpm install --frozen-lockfile
COPY apps/web/ ./
COPY contracts/ /app/contracts/
ENV NEXT_TELEMETRY_DISABLED=1
RUN pnpm build

FROM node:22-alpine AS run
WORKDIR /app/apps/web
RUN corepack enable && corepack prepare pnpm@12.23.0 --activate
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
COPY --from=build /app/apps/web ./
EXPOSE 3000
CMD ["pnpm", "start", "--", "--hostname", "0.0.0.0", "--port", "3000"]
