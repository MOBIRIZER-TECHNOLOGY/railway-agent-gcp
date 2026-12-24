#!/usr/bin/env bash
# Look for known holes in everything inside a container image: the system packages and the Python packages.
# A high or critical hole that already has a fix stops the pipeline. The scanner sees only a copy of the image.
set -euo pipefail
scanner=anchore/grype@sha256:4a04a5aa499cf7b31034a7a64adc098d642ab35b76535db878503dfacf8e9a77 # 0.124.0
folder=$(mktemp -d)
trap 'rm -rf "$folder"' EXIT
docker save "$1" -o "$folder/image.tar"
chmod 755 "$folder"; chmod 644 "$folder/image.tar"
docker run --rm -v "$folder/image.tar:/image.tar:ro" -e GRYPE_CHECK_FOR_APP_UPDATE=false "$scanner" \
  docker-archive:/image.tar --only-fixed --fail-on high
