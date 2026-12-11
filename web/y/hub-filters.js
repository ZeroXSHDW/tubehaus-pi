// Pure helpers for the hub pages: filtering, mapping, shuffling.
// No imports: unit-tested with plain node. "Normed" video = the shape core.normVideo()/core.metaOf() produce.

export const HUB_KEYS = ["us-rap", "ru-rap", "uk-rap", "edm-live"];
export const HUB_MODES = ["now", "evergreen", "live"];

// "live" only makes sense for EDM (live streams/sets); rap hubs: now + evergreen
export function modesFor(key) {
  return key === "edm-live" ? ["live", "now", "evergreen"] : ["now", "evergreen"];
}

// Stored "key:mode" (localStorage yt.hubLast) -> {key, mode} when valid, else null
export function parseHubLast(s) {
  const [k, m] = String(s || "").split(":");
  return HUB_KEYS.includes(k) && modesFor(k).includes(m) ? { key: k, mode: m } : null;
}

// Seed channels per hub (official channels; the server's HUBS "channels" lists
// are the playback source — these mirror them for the on-page channel chips)
export const HUB_SEED = {
  "us-rap": [
    ["UC3lBXcrKFnFAFkfVk5WuKcQ", "Kendrick Lamar"], ["UCfM3zsQsOnfWNUppiycmBuw", "Eminem"],
    ["UCByOQJjav0CUDwxCk-jVNRQ", "Drake"], ["UC3jOd7GUMhpgJRBhiLzuLsg", "Nicki Minaj"],
    ["UCxMAbVFmxKUVGAll0WVGpFw", "Cardi B"], ["UCOjEHmBKwdS7joWpW0VrXkg", "21 Savage"],
    ["UCtxdfwb9wfkoGocVUAJ-Bmg", "Travis Scott"], ["UCSDvKdIQOwTfcyOimSi9oYA", "Future"],
    ["UCnc6db-y3IU7CkT_yeVXdVg", "J. Cole"], ["UClh2dBeELJO4gkNOJDtUehQ", "Tyler, The Creator"],
    ["UCEHJtpRl2XQVoTDJUYs3Vdg", "Jay-Z"], ["UCO9zJy7HWrIS3ojB4Lr7Yqw", "Lil Wayne"],
    ["UCzpl23pGTHVYqvKsgY0A-_w", "Doja Cat"], ["UCKrdjiuS66yXOdEZ_cOD_TA", "Megan Thee Stallion"],
    ["UCVS88tG_NYgxF6Udnx2815Q", "Lil Baby"], ["UC652oRUvX1onwrrZ8ADJRPw", "Playboi Carti"],
    ["UC0BletW9phE4xHFM44q4qKA", "Juice WRLD"],
  ],
  "ru-rap": [
    ["UCWnqnojAgMdN0fQpr_xByJw", "MORGENSHTERN"], ["UC9eEBz6Qv_WP-K2sxxM7unQ", "Элджей"],
    ["UCnoO1SUbt09Gi4wQpvy9jwA", "FEDUK"], ["UCvbhFt0ZDP9GgNC8jcyxrrw", "Скриптонит"],
    ["UC-fncP7VTOqKblny4Ii0BMw", "PHARAOH"], ["UCEw_Y77TyMopGjhELzwedtg", "Miyagi & Andy Panda"],
    ["UCQZ5Ie6dM8Mlz6AT58a1eRQ", "Баста"], ["UCLATJbm5oMITszuZN0_Sp7w", "Oxxxymiron"],
    ["UCvKg8CdRtB5LFDdKEyyEMEQ", "Т-Фест"], ["UCr1OW3Q3zFYlTMZi3SK8ZNA", "Big Baby Tape"],
    ["UCKwL6Bmw_yxGKHJmgknVmGQ", "SALUKI"], ["UCm84uJo5yw8JaY8LuH-saRQ", "MARKUL"],
    ["UCI-GtKv7MZzO9LZ6qzORtqw", "ATL"], ["UCUXqcY7bSoBOm2Ymx3QKpMQ", "INSTASAMKA"],
  ],
  "uk-rap": [
    ["UCJy35s_9L-JOQ3_PxyavMeg", "Stormzy"], ["UCdTt6nTzvK96D6TDCGEBkSg", "Dave"],
    ["UCV_CsAy5CNBX_uwDQ7RMe1Q", "Central Cee"], ["UCcfVrE3mmeQZ_RN3u5cUECA", "Skepta"],
    ["UCJtgC0fp78WbuRqkPPZQGow", "Kano"], ["UC89IYKXyf15qNezA7IuFG1A", "Little Simz"],
    ["UC6rlSDvtzpYWgKrYnpjoH5Q", "Headie One"], ["UCA_T2nhhoUYs7bgELYiCM6w", "Digga D"],
    ["UCi1z2e3LwosX3kvAbWdBB2A", "Aitch"], ["UC0x-4exJmvclu0AsGjxlorQ", "Fredo"],
    ["UCGDawZyaXbMbcr15My67wmw", "Russ Millions"], ["UCvDkzrj8ZPlBqRd6fIxdhTw", "Nines"],
    ["UCSK1XOrBlCh1D8BPpUg-VvQ", "Loyle Carner"], ["UCH7vIVv_zTTSDw23orBmbDw", "Young T & Bugsey"],
  ],
  "edm-live": [
    ["UCPKT_csvP72boVX0XrMtagQ", "Cercle"], ["UCGBpxWJr9FNOcFYA5GkKrMg", "Boiler Room"],
    ["UCr45VhwCBYwMfdN-gz7W_OA", "Insomniac"], ["UCsN8M73DMWa8SPp5o_0IAQQ", "Tomorrowland"],
    ["UCV6qd2kF9ShJj_vaej6AJ9Q", "Awakenings"], ["UCr8oc-LOaApCXWLjL7vdsgw", "UKF Drum & Bass"],
    ["UCbDgBFAketcO26wz-pR6OKA", "Anjunadeep"], ["UCQdCIrTpkhEH5Z8KPsn7NvQ", "Mixmag"],
    ["UCJ6td3C9QlPO9O_J5dF4ZzA", "Monstercat"], ["UCX9fOfRkHANZM8iFWhMSpNg", "UMF TV"],
    ["UCVE-ybBDg3UHSUylEVdPAsw", "Above & Beyond"], ["UCC1qRH2kSGu7AzBwqEPVnjg", "Anjunabeats"],
    ["UCJEKlziKdxoos1qbptjGgLg", "DJ Mag"], ["UCfLFTP1uTuIizynWsZq2nkQ", "UKF Dubstep"],
    ["UC5nc_ZtjKW1htCVZVRxlQAQ", "MrSuicideSheep"], ["UCpDJl2EmP7Oh90Vylx0dZtA", "Spinnin' Records"],
    ["UCGZXYc32ri4D0gSLPf2pZXQ", "Armada Music TV"], ["UCw49uOTAJjGUdoAeUcp7tOg", "Hospital Records"],
    ["UCnOxaDXBiBXg9Nn9hKWu6aw", "Defected Records"], ["UCD7UAd18FFkcJ22wxNNwq7A", "Dirtybird"],
    ["UCEpSQWHN-ZBcT6n4_paHO_A", "Fabric London"], ["UCtUI3CJsQazs3WAaEE3ce9w", "Dekmantel"],
    ["UCXAuu4lli9oBgKZVGapNvBw", "DGTL Festival"], ["UCmqKuYoZCI7D6FQzDv5nKNw", "NTS Radio"],
    ["UCDHvlud7Hf86FxFsogrBcMg", "Resident Advisor"], ["UCDxMwHtvoQ2WzfgbpHdN5dQ", "elrow"],
    ["UC072CZUvhdCg6Dsdvc18NkQ", "Hï Ibiza"], ["UCgE_8JCb1dsweUxuCOW96Pg", "Ushuaïa Ibiza"],
    ["UCtqJjb-miZrlCYrQq4iXfgQ", "DJ ICEKTV"], ["UCalCDSmZAYD73tqVZ4l8yJg", "A State Of Trance"],
    ["UCuCFbUOszL3QkYVUWZzKH8Q", "Tiësto / Musical Freedom"], ["UCYEK6xds6eo-3tr4xRdflmQ", "deadmau5"],
    ["UCpm-eB6U_qtPYYQC7kjlNIA", "CamelPhat"], ["UC6iin46o7SrAsnl9ig__vlw", "RÜFÜS DU SOL"],
    ["UCozj7uHtfr48i6yX6vkJzsA", "This Never Happened / Lane 8"], ["UC7RZ3YtxzlR61_3kfjdolAA", "Creamfields"],
    ["UCrj3oAIA8BijBvjlT93JSIA", "Jamie Jones / Paradise"], ["UCLhuQUWhj-COLxc8gFWQl3A", "ANTS / United Ants"],
    ["UClJz6TjG4c3_XymRzJTm4aQ", "Adam Beyer / Drumcode"], ["UCB-7IEpKGIdXkgGUObE5D5A", "STMPD RCRDS / Martin Garrix label"],
    ["UC8nidfOKkcgpO6tfc9OSdBQ", "OWSLA / Skrillex label"], ["UCOjTxt7xBAjh1NraToYYlog", "Eric Prydz"],
    ["UCH3RGiX9bimOPwQmEgrMAtg", "Afterlife / Tale Of Us"], ["UCywgIB7Wd2woy5se8ReOpmw", "Mad Decent / Diplo label"],
    ["UCrUT57KGEzrCrmLb4PRgluw", "Dim Mak / Steve Aoki label"], ["UCnhHe0_bk_1_0So41vsZvWw", "Revealed Music / Hardwell label"],
    ["UC8y7Xa0E1Lo6PnVsu2KJbOA", "Don Diablo"], ["UC-EVnno6x6-aAG6g1ZVoN3A", "Oliver Heldens"],
    ["UCmKm7HJdOfkWLyml-fzKlVg", "Afrojack"], ["UC5H_KXkPbEsGs0tFt8R35mA", "Martin Garrix"],
    ["UCIjYyZxkFucP_W-tmXg_9Ow", "Calvin Harris"], ["UC5HEq5U--O5nn134mizyCcw", "Swedish House Mafia"],
    ["UCVvv7hEv2StiEdNarVoWelQ", "Excision"], ["UCv0tIDoaBZCTXQvVO4zosng", "ILLENIUM"],
    ["UCnr1-8gbgQ7YFd8twlBDhhg", "FISHER"], ["UCPNokRZ9hacjIQ3IQL6HNUQ", "Zedd"],
    ["UCCrHGOX6Uoj5PndNIoRkoFw", "Carl Cox"], ["UCa4HoeRdmCZ1JYy_jqLxFRw", "Andy C"],
    ["UC1l7wYrva1qCH-wgqcHaaRg", "David Guetta"], ["UCEdvpU2pFRCVqU6yIPyTpMQ", "Marshmello"],
  ],
};

// Korean labels, translated by the caller via $t()
export const HUB_LABEL_KO = {
  "us-rap": "미국 랩",
  "ru-rap": "러시아 랩",
  "uk-rap": "영국 랩",
  "edm-live": "EDM 라이브 세트",
};

// keep first occurrence by videoId||id; drop items without an id, and truthy `short`
export function dedupeVideos(items) {
  const out = [];
  const seen = new Set();
  for (const v of items || []) {
    if (!v) continue;
    const id = v.videoId || v.id;
    if (!id || seen.has(id)) continue;
    if (v.short) continue;
    seen.add(id);
    out.push(v);
  }
  return out;
}

// lengthSeconds||len; unknown length (0) passes unless there's a hard cap of 0
// (edm live-set rule is enforced server-side; rap ranges don't filter unknowns)
export function videoLengthOk(v, { min = 0, max = Infinity } = {}) {
  const len = +(v.lengthSeconds ?? v.len ?? 0) || 0;
  if (len === 0) return max > 0;
  return len >= min && len <= max;
}

// normed Invidious item -> queue meta (matches core.metaOf output)
export function toQueueMeta(v) {
  return {
    id: v.id,
    title: v.title || "",
    author: v.author || "",
    authorId: v.authorId || "",
    len: v.len || 0,
    published: v.published || 0,
    views: v.views ?? null,
    live: v.live || undefined,
  };
}

// normed Invidious item -> music slim song
export function toSong(v) {
  return {
    id: v.id,
    title: v.title || "",
    artist: v.author || "",
    artistId: v.authorId || "",
    len: v.len || 0,
  };
}

// Fisher-Yates on a copy; rand injectable (0 <= rand < 1) for tests
export function shuffleCopy(arr, rand = Math.random) {
  const a = arr.slice();
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(rand() * (i + 1));
    const t = a[i];
    a[i] = a[j];
    a[j] = t;
  }
  return a;
}
