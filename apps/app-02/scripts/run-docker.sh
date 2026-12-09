#!/usr/bin/env bash

variant="${1:-default}"

docker build -f "docker/$variant.Dockerfile" --target app102 -t example/app-02:local .

docker rm -f app102-local || true

docker run --name app102-local --rm -p 9090:9090  \
  -e LD_SUPERUSER_NAME=admin \
  -e LD_SUPERUSER_PASSWORD=admin \
  -e LD_SUPERVISOR_MANAGED=True \
  example/app-02:local
