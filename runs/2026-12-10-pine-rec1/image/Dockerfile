# syntax=docker/dockerfile:1.7
# Mouseion, pine 0.85.0 recording run 1: pine's daemon (`pine start`) as its owner runs it, woken by events from local
# sources (run_scenario.mjs), its model the homeserver's recording proxy.
#   docker build -f image/Dockerfile -t mouseion/pine:0.85.0-rec1 .   (from this run folder; record-pine.sh does it)
# Node 24 (pine 0.85.0 needs >= 24; the static check ran on 24.22.3). The digest is recorded at build time
# (record-pine.sh writes `docker image inspect` to image.txt).
FROM node:24.22.3-bookworm-slim

# pine 0.85.0 (npm @pmndre/pine, tarball sha256 ac7901a0186173dd94fbe38937c54f1aa2aa5bd9e981dfe30e7048d3ddf08431,
# gitHead 5bf50ede = tag v0.85.0) and its 172 dependencies as `npm install --ignore-scripts @pmndre/pine@0.85.0`
# resolved them on 2026-12-09 (pi 1.8.0, openai 7.59.0, undici 8.14.1): `npm ci` installs exactly the lock, integrity
# checked. --ignore-scripts: no install scripts (pine runs without them; the static check did). pi's version is read
# from the file: its package.json isn't in its `exports` (a require of it fails).
WORKDIR /opt/mouseion
COPY image/package.json image/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund \
 && node -e 'const p=require("@pmndre/pine/package.json"); if (p.version !== "0.85.0") process.exit(1); console.log("pine", p.version)' \
 && node -e 'const fs=require("fs"); console.log("pi", JSON.parse(fs.readFileSync("node_modules/@earendil-works/pi-coding-agent/package.json")).version)'

# No bubblewrap (pine's sandbox): agents run without one, in "auto" mode (NOTES.md, "For the user"). No Chromium
# (PINE_SKIP_DOWNLOADS, no MCP servers). The scenario driver, the connection log and the scenarios.
COPY image/run_scenario.mjs image/connects.cjs /opt/mouseion/
COPY scenarios/ /opt/mouseion/scenarios/
RUN mkdir -p /out /work
ENV TZ=UTC NODE_ENV=production
ENTRYPOINT ["node", "/opt/mouseion/run_scenario.mjs"]
