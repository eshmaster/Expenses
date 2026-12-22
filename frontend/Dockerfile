# Frontend image — Node 20, runs the Vite dev server for local development.
FROM node:20-alpine

WORKDIR /app

COPY package.json package-lock.json ./
# Exact versions from the lockfile: reproducible, and far quicker than resolving.
RUN npm ci --no-audit --no-fund

COPY . .

EXPOSE 5173

CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
