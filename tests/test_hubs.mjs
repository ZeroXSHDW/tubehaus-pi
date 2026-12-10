// node tests/test_hubs.mjs
import assert from "node:assert/strict";
import { HUB_KEYS, HUB_LABEL_KO, HUB_SEED, modesFor, parseHubLast, dedupeVideos, videoLengthOk, toQueueMeta, toSong, shuffleCopy } from "../web/y/hub-filters.js";

assert.deepEqual(HUB_KEYS, ["us-rap", "ru-rap", "uk-rap", "edm-live"]);
assert.equal(Object.keys(HUB_LABEL_KO).length, 4);

// modesFor: "live" (streams) only for EDM
assert.deepEqual(modesFor("edm-live"), ["live", "now", "evergreen"]);
assert.deepEqual(modesFor("us-rap"), ["now", "evergreen"]);
assert.deepEqual(modesFor("ru-rap"), ["now", "evergreen"]);
assert.deepEqual(modesFor("uk-rap"), ["now", "evergreen"]);

// parseHubLast: stored "key:mode" only when both halves are valid for that hub
assert.deepEqual(parseHubLast("ru-rap:evergreen"), { key: "ru-rap", mode: "evergreen" });
assert.deepEqual(parseHubLast("edm-live:live"), { key: "edm-live", mode: "live" });
assert.equal(parseHubLast("us-rap:live"), null);
assert.equal(parseHubLast("nope:now"), null);
assert.equal(parseHubLast("us-rap"), null);
assert.equal(parseHubLast(""), null);
assert.equal(parseHubLast(null), null);

// HUB_SEED: every hub has well-formed, unique channel ids + names
for (const k of HUB_KEYS) {
  const seeds = HUB_SEED[k];
  assert.ok(seeds.length >= 8, k + " seeds");
  const ids = new Set();
  for (const [id, name] of seeds) {
    assert.match(id, /^UC[\w-]{22}$/, k + " " + id);
    assert.ok(name && name.length > 0, k + " name");
    assert.ok(!ids.has(id), k + " dup " + id);
    ids.add(id);
  }
}

// dedupe: by videoId||id, keep first, drop no-id, drop truthy short
const items = [
  { videoId: "a", title: "A" },
  { id: "b", title: "B" },
  { videoId: "a", title: "A again" },
  { title: "no id" },
  { videoId: "c", short: true, title: "short" },
  { videoId: "d", title: "D" },
];
const out = dedupeVideos(items);
assert.deepEqual(out.map((v) => v.videoId || v.id), ["a", "b", "d"]);
assert.equal(out.length, 3);

// videoLengthOk bounds
assert.equal(videoLengthOk({ lengthSeconds: 120 }, { min: 60, max: 300 }), true);
assert.equal(videoLengthOk({ lengthSeconds: 30 }, { min: 60, max: 300 }), false);
assert.equal(videoLengthOk({ lengthSeconds: 300 }, { min: 60, max: 300 }), true);
assert.equal(videoLengthOk({ lengthSeconds: 301 }, { min: 60, max: 300 }), false);
assert.equal(videoLengthOk({ len: 100 }, { min: 50, max: 200 }), true);
assert.equal(videoLengthOk({}, { min: 0, max: 300 }), true);   // unknown length passes when max > 0
assert.equal(videoLengthOk({}, { min: 0, max: 0 }), false);    // hard cap of 0 rejects unknown

// toQueueMeta / toSong mapping (normed video shape)
const v = { id: "v1", title: "T", author: "Ar", authorId: "ch1", len: 245, published: 1000, views: 1234, live: true };
assert.deepEqual(toQueueMeta(v), { id: "v1", title: "T", author: "Ar", authorId: "ch1", len: 245, published: 1000, views: 1234, live: true });
assert.deepEqual(toSong(v), { id: "v1", title: "T", artist: "Ar", artistId: "ch1", len: 245 });

// shuffleCopy: same elements, input unmutated, seeded rand deterministic
const arr = [1, 2, 3, 4, 5, 6, 7, 8];
const before = arr.slice();
const s = shuffleCopy(arr, () => 0);
assert.deepEqual(s.slice().sort((x, y) => x - y), arr);
assert.deepEqual(arr, before);   // input not mutated
const r = () => 0.5;
assert.deepEqual(shuffleCopy([10, 20, 30], r), shuffleCopy([10, 20, 30], r));
assert.notDeepEqual(shuffleCopy([1, 2, 3, 4, 5, 6], r), [1, 2, 3, 4, 5, 6]);

console.log("hubs filters: ok");
