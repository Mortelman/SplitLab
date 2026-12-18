FROM node:24-alpine
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY tsconfig.json build.mjs ./
COPY extension extension
COPY sdk sdk
COPY shared shared
COPY web web
COPY landing landing
RUN npm run build
CMD ["sh", "-c", "cp -R dist/. /output/ && chown -R ${LOCAL_UID:-1000}:${LOCAL_GID:-1000} /output/"]
