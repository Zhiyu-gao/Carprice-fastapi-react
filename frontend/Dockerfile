# 1. Build Stage
FROM docker.m.daocloud.io/library/node:20 AS build

WORKDIR /app
COPY package*.json ./
RUN npm ci --registry=https://registry.npmmirror.com --no-audit --no-fund

COPY . .
RUN npm run build

# 2. Nginx Stage
FROM nginx:alpine

COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80
