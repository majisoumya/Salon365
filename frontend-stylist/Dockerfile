# Multi-stage Dockerfile for Salon360 Stylist Portal
FROM node:20-alpine AS base
WORKDIR /app

FROM base AS dependencies
COPY frontend-stylist/package.json ./frontend-stylist/
COPY packages/portal-shared ./packages/portal-shared
WORKDIR /app/frontend-stylist
RUN npm install

FROM base AS builder
COPY --from=dependencies /app/frontend-stylist/node_modules ./frontend-stylist/node_modules
COPY packages/portal-shared ./packages/portal-shared
COPY frontend-stylist ./frontend-stylist
WORKDIR /app/frontend-stylist
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM base AS runner
ENV NODE_ENV=production
ENV PORT=3004
ENV HOSTNAME="0.0.0.0"
WORKDIR /app
COPY --from=builder /app/frontend-stylist/public ./public
COPY --from=builder /app/frontend-stylist/.next/standalone ./
COPY --from=builder /app/frontend-stylist/.next/static ./.next/static
EXPOSE 3004
CMD ["node", "server.js"]
