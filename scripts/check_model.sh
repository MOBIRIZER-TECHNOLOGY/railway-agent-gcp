#!/usr/bin/env bash
# Start the container of a model or of the gateway as Cloud Run does, with a read-only disk and no network, and ask it one question.
#   bash scripts/check_model.sh fare IMAGE
set -euo pipefail
case "$1" in
  fare) path=/predict question='{"km":1000,"travel_class":"3A","days_before":30}' answer='"fare":1[0-9]{3}\b' ;;
  router) path=/route question='{"text":"PNR status for 2342"}' answer='"agent":"|no model here yet' ;; # its model file is in a private bucket
  gateway) path=/v1/models/not-ours:generateContent question='{}' answer='not on the gateway' ;;
  *) echo "No such model: $1"; exit 1 ;;
esac
name="model-check-$$"
docker run -d --rm --read-only --network none --name "$name" -e PORT=8080 "$2" >/dev/null
trap 'docker rm -f "$name" >/dev/null' EXIT
ask='
import http.client, sys
line = http.client.HTTPConnection("127.0.0.1", 8080, timeout=10)
line.request("POST", sys.argv[1], sys.argv[2].encode(), {"Content-Type": "application/json"})
print(line.getresponse().read().decode())'
for _ in {1..30}; do
  got=$(docker exec "$name" python -c "$ask" "$path" "$question" 2>/dev/null) && break
  sleep 1
done
echo "${got:-no answer}" | grep -E "$answer"
echo "The $1 model answers"
