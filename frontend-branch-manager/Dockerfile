# Multi-stage Dockerfile for Salon360 Branch Manager Portal
FROM node:20-alpine AS base
WORKDIR /app

FROM base AS dependencies
COPY frontend-branch-manager/package.json ./frontend-branch-manager/
COPY packages/portal-shared ./packages/portal-shared
WORKDIR /app/frontend-branch-manager
RUN npm install

FROM base AS builder
COPY --from=dependencies /app/frontend-branch-manager/node_modules ./frontend-branch-manager/node_modules
COPY packages/portal-shared ./packages/portal-shared
COPY frontend-branch-manager ./frontend-branch-manager
WORKDIR /app/frontend-branch-manager
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM base AS runner
ENV NODE_ENV=production
ENV PORT=3002
ENV HOSTNAME="0.0.0.0"
WORKDIR /app
COPY --from=builder /app/frontend-branch-manager/public ./public
COPY --from=builder /app/frontend-branch-manager/.next/standalone ./
COPY --from=builder /app/frontend-branch-manager/.next/static ./.next/static
EXPOSE 3002
CMD ["node", "server.js"]
