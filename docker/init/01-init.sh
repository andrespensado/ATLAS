#!/bin/sh
set -eu
psql -v ON_ERROR_STOP=1 -v reader_password="$ATLAS_READER_PASSWORD" --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -f /docker-entrypoint-initdb.d/02-demo.sql.template
