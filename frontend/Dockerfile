# Frontend image — Node 20, runs the Vite dev server for local development.
FROM node:20-alpine

WORKDIR /app

COPY package.json ./
# No lockfile committed yet; npm install resolves and creates one in the image.
RUN npm install

COPY . .

EXPOSE 5173

CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
