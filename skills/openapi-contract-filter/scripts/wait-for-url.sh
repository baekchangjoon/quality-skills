#!/usr/bin/env bash
# Waits until a URL answers with HTTP 2xx/3xx, for a server started in the background.
# Usage: bash wait-for-url.sh <url> [timeout-seconds=120]
set -euo pipefail
url="$1"
timeout="${2:-120}"
deadline=$((SECONDS + timeout))
until curl -fsS -o /dev/null --max-time 5 "$url" 2>/dev/null; do
  if [ "$SECONDS" -ge "$deadline" ]; then
    echo "wait-for-url: $url did not answer within ${timeout}s" >&2
    exit 1
  fi
  sleep 2
done
echo "wait-for-url: $url is up"
