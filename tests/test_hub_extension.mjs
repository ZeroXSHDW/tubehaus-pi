// node tests/test_hub_extension.mjs
// Static contract test: the kiosk extension, the web client seed data and the
// server's hub definitions must agree, and the two autoplay.js copies must
// stay identical (tubehaus_ext/autoplay.js is the canonical one).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { HUB_KEYS, HUB_SEED } from "../web/y/hub-filters.js";

const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");
const ext = read("../tubehaus_ext/autoplay.js");
const root = read("../autoplay.js");
const server = read("../server/tubehaus_server.py");

// the repo-root copy is a mirror of the canonical extension file
assert.equal(root, ext, "autoplay.js and tubehaus_ext/autoplay.js diverged");

// extension speaks the hub contract
for (const s of ["th_hub_profile", "/api/p/yt/hub", "th_hub_queue", "fetchHubQueue", "fetchChannelQueue", "th-hub-profile", "refreshHubProfile", "pending_channel", "applyPendingChannel", "/settings"]) {
  assert.ok(ext.includes(s), "extension missing " + s);
}
for (const k of HUB_KEYS) assert.ok(ext.includes("'" + k + "'"), "extension missing hub key " + k);
for (const m of ["now", "evergreen", "live"]) assert.ok(ext.includes("'" + m + "'"), "extension missing mode " + m);

// server hub seed channels == client seed chips (same set of channel ids)
const hubsBlock = server.slice(server.indexOf("HUBS = {"), server.indexOf("HUB_RAP_EXCLUDE"));
const serverIds = new Set(hubsBlock.match(/UC[\w-]{22}/g) || []);
const clientIds = new Set(Object.values(HUB_SEED).flat().map(([id]) => id));
assert.deepEqual([...clientIds].sort(), [...serverIds].sort(), "seed channel ids drifted between server and client");

// server snapshot archive present
assert.ok(server.includes("hub-snapshots.json"), "server snapshot file missing");
assert.ok(server.includes("def hub_page"), "server hub_page missing");

console.log("hub extension contract: ok");
