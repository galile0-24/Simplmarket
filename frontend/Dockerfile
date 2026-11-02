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
# Sans mot de passe par défaut (docker compose en local) ; Kubernetes l'active.
ENV API_URL=http://api:8000 AUTH_BASIC=off AUTH_FILE=/dev/null
EXPOSE 8080
