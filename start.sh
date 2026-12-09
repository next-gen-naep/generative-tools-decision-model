#!/usr/bin/env bash
# Start Generative NAEP from a checkout:  ./start.sh  (same as: npm start). Options: ./start.sh --help
# The launcher itself is bin/generative-naep.js, the same one an npm install runs.
cd "$(dirname "$0")"
command -v node >/dev/null 2>&1 || { echo "Node.js 18 or later is needed: https://nodejs.org (macOS: brew install node)"; exit 1; }
exec node bin/generative-naep.js "$@"
