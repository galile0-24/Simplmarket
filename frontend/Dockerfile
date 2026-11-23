FROM node:22-alpine AS construction
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

# Image nginx sans droits root : écoute sur 8080 avec l'utilisateur 101.
FROM nginxinc/nginx-unprivileged:1.27-alpine
# Les modèles de /etc/nginx/templates sont complétés avec les variables d'environnement au démarrage.
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY securite.conf /etc/nginx/securite.conf
COPY --from=construction /app/dist /usr/share/nginx/html
# Le Service Kubernetes et le service docker compose portent tous deux le nom « api ».
ENV API_URL=http://api:8000
EXPOSE 8080
