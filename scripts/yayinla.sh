#!/bin/bash
# Son veriyi "veri" dalına tek commit olarak yükler (geçmiş birikmez, depo şişmez).
# Site veriyi raw.githubusercontent.com üzerinden bu daldan okur.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
cp "$ROOT/site/data.json" "$TMP/data.json"
[ -f "$ROOT/state/state.json" ] && cp "$ROOT/state/state.json" "$TMP/state.json"
[ -f "$ROOT/state/son_data.json" ] && cp "$ROOT/state/son_data.json" "$TMP/son_data.json"
[ -f "$ROOT/site/bot.json" ] && cp "$ROOT/site/bot.json" "$TMP/bot.json"
[ -f "$ROOT/state/bot.json" ] && cp "$ROOT/state/bot.json" "$TMP/bot_state.json"
cd "$TMP"
git init -q -b veri
git -c user.name="balina-radari" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
  add -A
git -c user.name="balina-radari" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
  commit -q -m "veri $(date -u +%Y-%m-%dT%H:%MZ)"
git push -q -f "https://x-access-token:${GH_TOKEN}@github.com/${REPO}.git" veri
cd / && rm -rf "$TMP"
echo "yayınlandı $(date -u +%H:%M)"
