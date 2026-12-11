// Genre hub page: /feed/hubs?key=&mode=  (server contract: GET lib("hub?key=&mode="))
// Shell + skeleton render at once; the list fills in when the server answers.
import { $, esc, icon, lib, api, toast, siteName } from "./util.js";
import { card, norm, navigate, queue, fillProgress, pageCleanup } from "./core.js";
import { playList } from "./music.js";
import { $t } from "./i18n.js";
import { HUB_KEYS, HUB_SEED, modesFor, parseHubLast, dedupeVideos, toQueueMeta, toSong, shuffleCopy } from "./hub-filters.js";

const ICON = { "us-rap": "music", "ru-rap": "music", "uk-rap": "music", "edm-live": "trending" };
const MODE_LABEL = { now: $t("인기 급상승"), evergreen: $t("역대 인기"), live: $t("라이브") };
function hubLabel(k) {
  const l = { "us-rap": $t("미국 랩"), "ru-rap": $t("러시아 랩"), "uk-rap": $t("영국 랩"), "edm-live": $t("EDM 라이브 세트") };
  return l[k] || k;
}
function hubDesc(k) {
  const d = {
    "us-rap": $t("지금 뜨는 미국 랩 뮤직비디오와 역대 인기곡"),
    "ru-rap": $t("지금 뜨는 러시아 랩 클립과 역대 인기곡"),
    "uk-rap": $t("지금 뜨는 영국 랩 뮤직비디오와 역대 인기곡"),
    "edm-live": $t("지금 라이브 중인 세트와 인기 DJ 세트 모음"),
  };
  return d[k] || "";
}
const skelRows = (n) => `<div class="sk row"><i class="skt"></i><div><i class="skl"></i><i class="skl s"></i></div></div>`.repeat(n);

export async function hubs(page, m, alive) {
  const qs = new URLSearchParams(location.search);
  let key = qs.get("key") || "";
  let mode = qs.get("mode") || "";
  if (!key && !mode) {   // bare /feed/hubs: restore the last-used hub if there is one
    try {
      const last = parseHubLast(localStorage.getItem("yt.hubLast"));
      if (last) { key = last.key; mode = last.mode; }
    } catch { /* storage unavailable: fall through to defaults */ }
  }
  if (!key) key = "us-rap";
  if (!mode) mode = "now";
  if (!HUB_KEYS.includes(key)) { key = "us-rap"; mode = "now"; }
  if (!modesFor(key).includes(mode)) mode = key === "edm-live" ? "live" : "now";
  if (location.search !== `?key=${key}&mode=${mode}`) {
    navigate(`/feed/hubs?key=${key}&mode=${mode}`, { replace: true });
    return;
  }
  if (!alive()) return;
  try { localStorage.setItem("yt.hubLast", `${key}:${mode}`); } catch { /* storage unavailable */ }
  document.title = `${hubLabel(key)} · ${MODE_LABEL[mode]} - ${siteName()}`;
  let kioskOn = false;
  try { kioskOn = localStorage.getItem("th_hub_profile") === `${key}:${mode}`; } catch { /* storage unavailable */ }

  let items = [], metas = [], songs = [], archived = 0;
  page.innerHTML = `
    <div class="hub-head">
      <h1>${esc($t("장르 허브"))}</h1>
      <p class="hub-desc">${esc(hubDesc(key))}</p>
      <div class="hub-tiles">${HUB_KEYS.map((k) => `<button class="hub-tile ${key === k ? "on" : ""}" data-hub="${esc(k)}" aria-label="${esc(hubLabel(k))}">${icon(ICON[k], "big")}<span>${esc(hubLabel(k))}</span></button>`).join("")}</div>
      <div class="hub-modes">${modesFor(key).map((m2) => `<a href="/feed/hubs?key=${esc(key)}&mode=${esc(m2)}" data-nav class="pill ${m2 === mode ? "on" : ""}">${esc(MODE_LABEL[m2])}</a>`).join("")}</div>
      <p class="hub-archived" id="hub-archived" hidden></p>
      <div class="hub-seeds"><span class="hub-seeds-h">${esc($t("주요 채널"))}</span>${(HUB_SEED[key] || []).map(([id, name]) => `<a class="chip" href="/channel/${esc(id)}" data-nav>${icon("person", "sm")}${esc(name)}</a>`).join("")}</div>
    </div>
    <div class="hub-bar">
      <button class="pill blue" data-playall>${icon("play")}${esc($t("모두 재생"))}</button>
      <button class="pill" data-shuffle>${icon("shuffle")}${esc($t("셔플"))}</button>
      <button class="pill" data-music>${icon("music")}${esc($t("오디오로만 재생"))}</button>
      <button class="pill" data-refresh>${icon("replay")}${esc($t("새로고침"))}</button>
      <button class="pill ghost${kioskOn ? " on" : ""}" data-kiosk aria-pressed="${kioskOn}">${icon("tv")}${esc($t("TV 키오스크에 이 허브 설정"))}</button>
    </div>
    <div class="results" id="hub-results">${skelRows(6)}</div>`;

  const onClick = (e) => {
    const b = e.target.closest("button[data-playall],button[data-shuffle],button[data-music],button[data-refresh],button[data-kiosk],[data-hub]");
    if (!b) return;
    if (b.dataset.hub) {
      const k2 = b.dataset.hub;
      navigate(`/feed/hubs?key=${k2}&mode=${modesFor(k2).includes(mode) ? mode : "now"}`);
      return;
    }
    if (b.dataset.refresh) { load(true); return; }
    if (b.dataset.kiosk) {
      try { localStorage.setItem("th_hub_profile", `${key}:${mode}`); } catch { /* storage unavailable */ }
      api("/api/p/yt/hub/profile", { method: "POST", body: { profile: `${key}:${mode}` }, quiet: true }).catch(() => {});
      document.dispatchEvent(new CustomEvent("th-hub-profile"));   // kiosk extension switches without a reload
      b.classList.add("on"); b.setAttribute("aria-pressed", "true");
      toast($t("TV 키오스크에 이 허브 설정"));
      return;
    }
    if (!items.length) return;
    if (b.dataset.playall) {
      queue.set(metas);
      navigate(`/watch?v=${metas[0].id}&list=QUEUE&index=1`);
    } else if (b.dataset.shuffle) {
      const q = shuffleCopy(metas);
      queue.set(q);
      navigate(`/watch?v=${q[0].id}&list=QUEUE&index=1`);
    } else if (b.dataset.music) {
      playList(songs);
    }
  };
  page.addEventListener("click", onClick);
  pageCleanup.push(() => page.removeEventListener("click", onClick));

  const paintResults = () => {
    const box = $("#hub-results", page);
    if (!box) return;
    metas = items.map(toQueueMeta);
    songs = items.map(toSong);
    box.innerHTML = items.length
      ? items.map((v, i) => `<div class="rank"><b>${i + 1}</b>${card(v, "grid")}</div>`).join("")
      : `<div class="empty">${icon("info")}<p>${esc($t("불러오지 못했어요"))}</p><button class="pill" onclick="location.reload()">${$t("다시 시도")}</button></div>`;
    if (items.length) fillProgress(box);
    const an = $("#hub-archived", page);
    if (an) {
      an.hidden = !(mode === "evergreen" && archived > 0);
      if (!an.hidden) an.textContent = $t("이전에 인기 있던 곡 {0}개가 보관돼 있어요", archived);
    }
  };

  const load = async (fresh) => {
    const box = $("#hub-results", page);
    if (box) box.innerHTML = skelRows(6);
    try {
      const d = await lib(`hub?key=${key}&mode=${mode}${fresh ? "&fresh=1" : ""}`, { ttl: fresh ? 0 : 600000, quiet: true });
      items = dedupeVideos(norm((d && d.items) || []));
      archived = (d && d.archived) || 0;
    } catch { items = []; archived = 0; }
    if (!alive()) return;
    paintResults();
  };
  load(false);
}
