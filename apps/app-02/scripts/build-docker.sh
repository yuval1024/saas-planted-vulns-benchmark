#!/usr/bin/env bash

version=$(<version.txt)

# Base image
docker buildx build --target app102 --platform linux/amd64,linux/arm64,linux/arm/v7 \
  -f docker/default.Dockerfile \
  -t example/app-02:latest \
  -t example/app-02:$version \
  --push .

docker buildx build --target app102 --platform linux/amd64,linux/arm64,linux/arm/v7 \
  -f docker/alpine.Dockerfile \
  -t example/app-02:latest-alpine \
  -t example/app-02:$version-alpine \
  --push .

# Plus image with support for single-file snapshots
# Needs checking if this works with ARMv7, excluded for now
docker buildx build --target app102-plus --platform linux/amd64,linux/arm64 \
  -f docker/default.Dockerfile \
  -t example/app-02:latest-plus \
  -t example/app-02:$version-plus \
  --push .

docker buildx build --target app102-plus --platform linux/amd64,linux/arm64 \
  -f docker/alpine.Dockerfile \
  -t example/app-02:latest-plus-alpine \
  -t example/app-02:$version-plus-alpine \
  --push .
