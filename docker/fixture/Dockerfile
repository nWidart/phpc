ARG BUILDER=scratch
ARG RUNTIME=scratch
FROM ${BUILDER} AS build
COPY . .
RUN --network=none composer --no-plugins --no-scripts dump-autoload --no-dev --optimize
RUN --network=none phpc build --web --auto-extensions --extension curl --extension pdo_sqlite -o /site

FROM ${RUNTIME}
COPY --from=build --chmod=0555 /site /app/site
