#!/bin/bash

set -euo pipefail

# Remove previous container if exists
docker rm -f app102-postgres-test || true

# Run postgres container
docker run -d \
  -e POSTGRES_DB=app102 \
  -e POSTGRES_USER=app102 \
  -e POSTGRES_PASSWORD=app102 \
  -p 5432:5432 \
  --name app102-postgres-test \
  postgres

# Wait until postgres has started
echo >&2 "$(date +%Y%m%dt%H%M%S) Waiting for postgres container"
sleep 15

# Run tests using postgres
export LD_DB_ENGINE=postgres
export LD_DB_USER=app102
export LD_DB_PASSWORD=app102

make test
make e2e

# Remove postgres container
docker rm -f app102-postgres-test || true
