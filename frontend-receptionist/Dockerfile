# Multi-stage Dockerfile for Salon360 Receptionist Portal
FROM node:20-alpine AS base
WORKDIR /app

FROM base AS dependencies
COPY frontend-receptionist/package.json ./frontend-receptionist/
COPY packages/portal-shared ./packages/portal-shared
WORKDIR /app/frontend-receptionist
RUN npm install

FROM base AS builder
COPY --from=dependencies /app/frontend-receptionist/node_modules ./frontend-receptionist/node_modules
COPY packages/portal-shared ./packages/portal-shared
COPY frontend-receptionist ./frontend-receptionist
WORKDIR /app/frontend-receptionist
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM base AS runner
ENV NODE_ENV=production
ENV PORT=3003
ENV HOSTNAME="0.0.0.0"
WORKDIR /app
COPY --from=builder /app/frontend-receptionist/public ./public
COPY --from=builder /app/frontend-receptionist/.next/standalone ./
COPY --from=builder /app/frontend-receptionist/.next/static ./.next/static
EXPOSE 3003
CMD ["node", "server.js"]
