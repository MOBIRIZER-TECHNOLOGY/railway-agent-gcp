#!/usr/bin/env bash
# Start a model's container as Cloud Run does, with a read-only disk and no network, and ask it one question.
#   bash scripts/check_model.sh fare IMAGE
set -euo pipefail
case "$1" in
  fare) question='{"km":1000,"travel_class":"3A","days_before":30}' answer='"fare":1[0-9]{3}\b' ;;
  *) echo "No such model: $1"; exit 1 ;;
esac
name="model-check-$$"
docker run -d --rm --read-only --network none --name "$name" -e PORT=8080 "$2" >/dev/null
trap 'docker rm -f "$name" >/dev/null' EXIT
ask='import sys, urllib.request as u; print(u.urlopen(u.Request("http://127.0.0.1:8080/predict", sys.argv[1].encode(), {"Content-Type": "application/json"}), timeout=10).read().decode())'
for _ in {1..30}; do
  got=$(docker exec "$name" python -c "$ask" "$question" 2>/dev/null) && break
  sleep 1
done
echo "${got:-no answer}" | grep -E "$answer"
echo "The $1 model answers"
