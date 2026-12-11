// node tests/test_autoplay.mjs
// Static contract test: autoplay.js rotation settings, channel ordering, and
// the root/canonical copy parity.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { read } from "node:fs/promises";

const readSync = (p) => readFileSync(new URL(p, import.meta.url), "utf8");

const root = readSync("../autoplay.js");
const ext = readSync("../tubehaus_ext/autoplay.js");

// root and canonical copy must be identical
assert.equal(root, ext, "autoplay.js and tubehaus_ext/autoplay.js diverged");

// rotation settings for larger popular-channel playlists
assert.ok(/var CHANNEL_ROTATE_VIDEOS = 24;/.test(root), "CHANNEL_ROTATE_VIDEOS should be 24");
assert.ok(/var CHANNEL_ROTATE_MINUTES = 120;/.test(root), "CHANNEL_ROTATE_MINUTES should be 120");

// channel ids: extract the CHANNEL_IDS array contents
const m = root.match(/var CHANNEL_IDS = \[([\s\S]*?)\];/);
assert.ok(m, "CHANNEL_IDS array not found in autoplay.js");
const ids = (m[1].match(/'UC[\w-]{22}'/g) || []).map((s) => s.slice(1, -1));
assert.equal(ids.length, 60, "expected 60 autoplay channels, got " + ids.length);
assert.ok(new Set(ids).size === ids.length, "duplicate channel ids in autoplay.js");

// most popular live-set channels first
const first10 = ids.slice(0, 10);
assert.equal(first10[0], "UCEdvpU2pFRCVqU6yIPyTpMQ", "Marshmello should be first (58M subs)");
assert.equal(first10[1], "UCIjYyZxkFucP_W-tmXg_9Ow", "Calvin Harris should be second (19.7M subs)");
assert.equal(first10[2], "UC5H_KXkPbEsGs0tFt8R35mA", "Martin Garrix should be third (15M subs)");
assert.equal(first10[3], "UC1l7wYrva1qCH-wgqcHaaRg", "David Guetta should be fourth");
assert.equal(first10[4], "UCPNokRZ9hacjIQ3IQL6HNUQ", "Zedd should be fifth");
assert.equal(first10[5], "UCpDJl2EmP7Oh90Vylx0dZtA", "Spinnin' Records should be sixth");
assert.equal(first10[6], "UCnr1-8gbgQ7YFd8twlBDhhg", "FISHER should be seventh");
assert.equal(first10[7], "UC5HEq5U--O5nn134mizyCcw", "Swedish House Mafia should be eighth");
assert.equal(first10[8], "UCYEK6xds6eo-3tr4xRdflmQ", "deadmau5 should be ninth");
assert.equal(first10[9], "UCuCFbUOszL3QkYVUWZzKH8Q", "Tiësto should be tenth");

// channel rotation: videos + minutes both enforced
assert.ok(root.includes("videosOnChannel >= CHANNEL_ROTATE_VIDEOS"), "missing video-count rotation check");
assert.ok(root.includes("CHANNEL_ROTATE_MINUTES * 60000"), "missing time-based rotation check");

// prefetch ahead increased for smoother transitions
assert.ok(root.includes("MAX_PREFETCH_AHEAD"), "missing prefetch-ahead constant");
assert.ok(root.includes("MAX_PREFETCH_AHEAD = 2"), "prefetch-ahead should be 2");

// error logging helper present (no silent swallowing)
assert.ok(root.includes("function logErr"), "missing logErr error logging helper");
assert.ok(root.includes("logErr("), "logErr helper not used");

// exponential backoff for channel queue fetch
assert.ok(root.includes("var maxRetries = 5"), "channel queue maxRetries should be 5");
assert.ok(root.includes("function backoffMs"), "missing backoffMs function");
assert.ok(root.includes("baseDelay * Math.pow(2"), "missing exponential backoff formula");
assert.ok(root.includes("Math.random()"), "missing jitter in backoff");

// hub queue retry logic
assert.ok(root.includes("var hubMaxRetries = 3"), "hub queue maxRetries should be 3");
assert.ok(root.includes("function hubBackoffMs"), "missing hubBackoffMs function");

// CEC circuit breaker for pollVolume
assert.ok(root.includes("var cecMaxFailures = 5"), "CEC maxFailures should be 5");
assert.ok(root.includes("var cecCircuitOpen"), "missing CEC circuit breaker state");
assert.ok(root.includes("var cecFailureCount"), "missing CEC failure counter");
assert.ok(root.includes("var cecLastGoodVol"), "missing CEC last good volume cache");
assert.ok(root.includes("cecCircuitUntil"), "missing CEC circuit reopen time");

// hub profile server response validated against allowlist (no MITM injection)
assert.ok(root.includes("['us-rap', 'ru-rap', 'uk-rap', 'edm-live']"), "missing hub key allowlist validation");
assert.ok(root.includes("['now', 'evergreen', 'live']"), "missing hub mode allowlist validation");

// fetch queue mutex (skip if fetch already in progress)
assert.ok(root.includes("fetchInProgress || hubFetchInProgress"), "missing fetch mutex check");

// cec_volume.py defaults match autoplay.js settings (checked separately via py test)

console.log("autoplay rotation: ok");
