// TubeHaus kiosk autoplay content script.
// Canonical copy: this file (tubehaus_ext/autoplay.js) — the installers deploy
// it to ~/tubehaus_ext/. The repo-root autoplay.js and the deployed copy are
// mirrors of this file; edit here, then copy it to both.
// Plays a playlist of YouTube channels, one after another. For each channel it
// walks the channel's full catalogue by view count and plays the most popular
// videos first. It never uses the player's "Next" button and disables the
// player's own autoplay. Playback position and channel index persist across
// reloads via localStorage so the kiosk resumes the sequence after reboot.
// TV remote volume keys (HDMI-CEC) are read from cec_volume.py on :8765 and
// applied to the <video> element and persisted to yt.settings.
(function () {
  'use strict';

  // ============================================================
  // Configuration (can be overridden by preferences.env via yt.settings)
  // ============================================================
  var CHANNEL_IDS = [
    // Most popular EDM live-set channels first — these auto-play before the rest
    'UCEdvpU2pFRCVqU6yIPyTpMQ',   // Marshmello (@marshmello) — EDM festival live sets, 58M subs
    'UCIjYyZxkFucP_W-tmXg_9Ow',   // Calvin Harris (@calvinharris) — EDM/pop festival sets, 19.7M subs
    'UC5H_KXkPbEsGs0tFt8R35mA',   // Martin Garrix (@martingarrix) — mainstage festival live sets, 15M subs
    'UC1l7wYrva1qCH-wgqcHaaRg',   // David Guetta (@davidguetta) — EDM/pop festival sets, 15M+ subs
    'UCPNokRZ9hacjIQ3IQL6HNUQ',   // Zedd (@zedd) — live sets / festival recaps, 6.3M subs
    'UCpDJl2EmP7Oh90Vylx0dZtA',   // Spinnin' Records (@spinninrecords) — dance label, 32M subs
    'UCnr1-8gbgQ7YFd8twlBDhhg',   // FISHER (@fisher) — tech house live sets
    'UCVvv7hEv2StiEdNarVoWelQ',   // Excision (@excisionofficial) — dubstep live sets (Lost Lands)
    'UCv0tIDoaBZCTXQvVO4zosng',   // ILLENIUM (@illenium) — melodic dubstep live sets
    'UC5HEq5U--O5nn134mizyCcw',   // Swedish House Mafia (@swedishhousemafia) — live reunion sets
    'UCYEK6xds6eo-3tr4xRdflmQ',   // deadmau5 — tech-house/EDM
    'UCuCFbUOszL3QkYVUWZzKH8Q',   // Musical Freedom (@tiesto) — Tiësto
    'UCsN8M73DMWa8SPp5o_0IAQQ',   // Tomorrowland (@tomorrowland) — mainstage festival sets
    'UCX9fOfRkHANZM8iFWhMSpNg',   // UMF TV (@umftv) — Ultra Music Festival live sets
    // Remaining popular EDM / club / festival channels
    'UCPKT_csvP72boVX0XrMtagQ',   // Cercle (@cercle) — cinematic EDM live sets
    'UCGBpxWJr9FNOcFYA5GkKrMg',   // Boiler Room (@boilerroom) — club & rave sets
    'UCr45VhwCBYwMfdN-gz7W_OA',   // Insomniac (@insomniac) — EDC festival full sets
    'UCV6qd2kF9ShJj_vaej6AJ9Q',   // Awakenings (@awakeningsevent) — techno festival sets
    'UCr8oc-LOaApCXWLjL7vdsgw',   // UKF Drum & Bass (@ukfdrumandbass) — DnB/bass
    'UCfLFTP1uTuIizynWsZq2nkQ',   // UKF Dubstep (@ukfdubstep) — dubstep
    'UCbDgBFAketcO26wz-pR6OKA',   // Anjunadeep (@anjunadeep) — deep melodic house
    'UCQdCIrTpkhEH5Z8KPsn7NvQ',   // Mixmag (@mixmag) — The Lab live sets
    'UCJ6td3C9QlPO9O_J5dF4ZzA',   // Monstercat (@Monstercat) — label showcase sets
    'UC5nc_ZtjKW1htCVZVRxlQAQ',   // MrSuicideSheep (@MrSuicideSheep) — melodic/chill electronic
    'UCGZXYc32ri4D0gSLPf2pZXQ',   // Armada Music TV (@armadamusictv) — 5.5M subs dance label
    'UCVE-ybBDg3UHSUylEVdPAsw',   // Above & Beyond (@aboveandbeyond) — trance live sets
    'UCC1qRH2kSGu7AzBwqEPVnjg',   // Anjunabeats (@anjunabeats) — trance label sets
    'UCJEKlziKdxoos1qbptjGgLg',   // DJ Mag (@djmag) — HQ DJ sets
    'UCw49uOTAJjGUdoAeUcp7tOg',   // Hospital Records (@hospitalrecords) — DnB label sets
    'UCnOxaDXBiBXg9Nn9hKWu6aw',   // Defected Records (@DefectedMusic) — house
    'UCD7UAd18FFkcJ22wxNNwq7A',   // Dirtybird (@dirtybirdrecords) — house/techno
    'UCEpSQWHN-ZBcT6n4_paHO_A',   // Fabric London (@fabriclondonEC1) — techno club
    'UCtUI3CJsQazs3WAaEE3ce9w',   // Dekmantel (@dkmntl) — techno festival full sets
    'UCXAuu4lli9oBgKZVGapNvBw',   // DGTL Festival (@DGTLfestival) — festival full sets
    'UCmqKuYoZCI7D6FQzDv5nKNw',   // NTS Radio (@NTSLIVEUK) — eclectic electronic radio
    'UCDHvlud7Hf86FxFsogrBcMg',   // Resident Advisor (@ResidentAdvisor) — underground electronic
    'UCDxMwHtvoQ2WzfgbpHdN5dQ',   // elrow (@elrowofficial) — Ibiza party brand
    'UC072CZUvhdCg6Dsdvc18NkQ',   // Hï Ibiza (@hiibizaofficial) — world's #1 club
    'UCgE_8JCb1dsweUxuCOW96Pg',   // Ushuaïa Ibiza (@ushuaiaibiza) — iconic open-air
    'UCtqJjb-miZrlCYrQq4iXfgQ',   // @DJICEKTV (default / private channel)
    'UCalCDSmZAYD73tqVZ4l8yJg',   // A State Of Trance (@asot) — Armin van Buuren trance
    'UCpm-eB6U_qtPYYQC7kjlNIA',   // CamelPhat — melodic techno
    'UC6iin46o7SrAsnl9ig__vlw',   // RÜFÜS DU SOL — live electronic
    'UCozj7uHtfr48i6yX6vkJzsA',   // This Never Happened (@lane8) — deep house
    'UC7RZ3YtxzlR61_3kfjdolAA',   // Creamfields — festival full sets
    'UCrj3oAIA8BijBvjlT93JSIA',   // Jamie Jones / Paradise — house
    'UCLhuQUWhj-COLxc8gFWQl3A',   // ANTS / United Ants — Ibiza tech house
    'UClJz6TjG4c3_XymRzJTm4aQ',   // Adam Beyer / Drumcode — techno
    'UCB-7IEpKGIdXkgGUObE5D5A',   // STMPD RCRDS (@stmpdrcrds) — Martin Garrix label
    'UC8nidfOKkcgpO6tfc9OSdBQ',   // OWSLA (@owsla) — Skrillex label
    'UCOjTxt7xBAjh1NraToYYlog',   // Eric Prydz (@ericprydz) — progressive house / Pryda
    'UCH3RGiX9bimOPwQmEgrMAtg',   // Afterlife (@afterlifeofc) — Tale Of Us label
    'UCywgIB7Wd2woy5se8ReOpmw',   // Mad Decent (@maddecent) — Diplo label
    'UCrUT57KGEzrCrmLb4PRgluw',   // Dim Mak (@dimmak) — Steve Aoki label
    'UCnhHe0_bk_1_0So41vsZvWw',   // Revealed Music (@Revealedrec) — Hardwell label
    'UC8y7Xa0E1Lo6PnVsu2KJbOA',   // Don Diablo (@DonDiablo) — future house
    'UC-EVnno6x6-aAG6g1ZVoN3A',   // Oliver Heldens (@OliverHeldens) — future house
    'UCmKm7HJdOfkWLyml-fzKlVg',   // Afrojack (@Afrojack) — house/big room
    'UCCrHGOX6Uoj5PndNIoRkoFw',   // Carl Cox (@carlcox) — techno live sets
    'UCa4HoeRdmCZ1JYy_jqLxFRw',   // Andy C (@andycofficial) — drum & bass live sets
  ];
  var START_CHANNEL = 0;
  var MAX_AGE = 1 * 60 * 60 * 1000;       // refresh full catalogue every 1 h
  var CHANNEL_ROTATE_VIDEOS = 24;          // auto-switch channel after N videos (larger auto-playlists per popular channel)
  var CHANNEL_ROTATE_MINUTES = 120;          // auto-switch channel after T minutes (popular channels play at least 2 h)
  var HISTORY_SIZE = 50;                   // recent videos to avoid repeating
  var AUTO_STANDBY_MINUTES = 0;            // auto TV standby after N min of no remote activity (0 = disabled)
  var STALL_THRESHOLD_MS = 6000;           // stall before skipping
  var BUFFERING_THRESHOLD_MS = 5000;       // buffering before skipping
  var NUDGE_THRESHOLD_MS = 3000;           // nudge play after stall
  var VIDEO_LOAD_TIMEOUT_MS = 10000;       // reload if no video element found
  var MAX_PREFETCH_LINKS = 5;              // max prefetch links to keep
  var CEC_BRIDGE_URL = 'http://localhost:8765';
  var API_BASE_URL = '/api/v1';

  // Hub profile (optional): the web client sets th_hub_profile="<key>:<mode>"
  // when the user picks "set as kiosk hub". Absent/invalid, or
  // edm-live:now/evergreen, leaves the default EDM channel behaviour below
  // completely unchanged. The hub endpoint is used only for rap keys and
  // edm-live:live. The profile is re-read on every queue fetch and on the
  // 'th-hub-profile' document event the hub page dispatches, so switching
  // hubs from the web UI takes effect on the kiosk without a restart (the
  // video playing now finishes first).
  function readHubProfile() {
    var p = { key: '', mode: '', active: false };
    try {
      var parts = (localStorage.getItem('th_hub_profile') || '').trim().split(':');
      if (parts.length === 2) {
        var k = parts[0].trim(), m = parts[1].trim();
        if (['us-rap', 'ru-rap', 'uk-rap', 'edm-live'].indexOf(k) >= 0 &&
            ['now', 'evergreen', 'live'].indexOf(m) >= 0) {
          p.key = k; p.mode = m;
          p.active = (k !== 'edm-live' || m === 'live');
        }
      }
    } catch (e) { logErr('readHubProfile', e); }
    return p;
  }
  var _hubProfile = readHubProfile();
  var HUB_KEY = _hubProfile.key;
  var HUB_MODE = _hubProfile.mode;
  var HUB_ACTIVE = _hubProfile.active;
  var hubFetchInProgress = false;
  var suppressHubUntil = 0;   // a dashboard channel switch wins over the hub profile for a while
  var lastPendingCheck = 0;

  function refreshHubProfile() {
    if (Date.now() < suppressHubUntil) {
      if (!HUB_ACTIVE) return false;
      HUB_KEY = ''; HUB_MODE = ''; HUB_ACTIVE = false;
      queue = []; qi = -1; idSet = {};
      log('Hub profile suppressed by dashboard channel switch');
      return true;
    }
    var p = readHubProfile();
    if (p.key === HUB_KEY && p.mode === HUB_MODE) return false;
    HUB_KEY = p.key; HUB_MODE = p.mode; HUB_ACTIVE = p.active;
    try {
      localStorage.removeItem('th_hub_queue');
      localStorage.removeItem('th_hub_qi');
      localStorage.removeItem('th_hub_ts');
    } catch (e) {}
    queue = []; qi = -1; idSet = {};   // -1: the next advance lands on the new queue's first video
    log('Hub profile changed to ' + (HUB_KEY ? HUB_KEY + ':' + HUB_MODE : '(default EDM channels)'));
    return true;
  }
  document.addEventListener('th-hub-profile', function () {
    if (refreshHubProfile()) fetchQueue(function () {});
  });

  // The server-side profile (set from the hub page or the Pi dashboard) is
  // the multi-client source of truth; poll it so a switch made elsewhere
  // reaches this kiosk without anyone touching the TV UI.
  function pollHubProfile() {
    if (Date.now() < suppressHubUntil) return;   // don't let a stale server profile undo a channel switch
    fetch('/api/p/yt/hub/profile', { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d) return;
        var prof = (d.profile || '').trim();
        // validate against the same allowlist readHubProfile uses, so a
        // compromised server can't inject an arbitrary hub profile
        var parts = prof.split(':');
        var valid = parts.length === 2 &&
          ['us-rap', 'ru-rap', 'uk-rap', 'edm-live'].indexOf(parts[0].trim()) >= 0 &&
          ['now', 'evergreen', 'live'].indexOf(parts[1].trim()) >= 0;
        if (!valid) return;
        var cur = '';
        try { cur = (localStorage.getItem('th_hub_profile') || '').trim(); } catch (e) {}
        if (prof === cur) return;
        try {
          if (prof) localStorage.setItem('th_hub_profile', prof);
          else localStorage.removeItem('th_hub_profile');
        } catch (e) {}
        if (refreshHubProfile()) fetchQueue(function () {});
      })
      .catch(function () {});
  }

  // Dashboard "play channel" (CEC pending_channel): switch channel now,
  // superseding any hub profile until the user picks a hub again.
  function applyPendingChannel(cid) {
    var idx = CHANNEL_IDS.indexOf(cid);
    if (idx < 0) return;
    channelIdx = idx; qi = 0; videosOnChannel = 0; channelSince = Date.now();
    queue = []; rebuildSet();
    suppressHubUntil = Date.now() + 90000;
    HUB_KEY = ''; HUB_MODE = ''; HUB_ACTIVE = false;
    try {
      localStorage.removeItem('th_hub_profile');
      localStorage.removeItem('th_hub_queue');
      localStorage.removeItem('th_hub_qi');
      localStorage.removeItem('th_hub_ts');
    } catch (e) {}
    save();
    log('Dashboard channel switch -> ' + cid);
    fetch('/api/p/yt/hub/profile', {
      method: 'POST', keepalive: true,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ profile: '' })
    }).catch(function () {});
    fetchQueue(function () { if (queue.length) goIndex(0); });
  }

  function checkPendingChannel() {
    if (Date.now() - lastPendingCheck < 10000) return;
    lastPendingCheck = Date.now();
    fetch(CEC_BRIDGE_URL + '/settings', { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (s) {
        var pc = s && s.pending_channel;
        if (!pc) return;
        // Consume it either way so a stale value can't fight channel rotation later.
        fetch(CEC_BRIDGE_URL + '/settings', {
          method: 'POST', keepalive: true,
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ pending_channel: '' })
        }).catch(function () {});
        if (pc === channelId()) return;
        if (CHANNEL_IDS.indexOf(pc) >= 0) applyPendingChannel(pc);
        else log('Ignoring unknown pending_channel: ' + pc);
      })
      .catch(function () {});
  }

  // ============================================================
  // State
  // ============================================================
  var queue = [];           // current channel's queue [{id, views}] sorted by views desc
  var qi = 0;               // current index into current channel's queue
  var idSet = {};           // membership test: only this channel's ids
  var channelIdx = START_CHANNEL;
  var videosOnChannel = 0;  // videos played on current channel this rotation
  var channelSince = Date.now();
  var lastEnded = false;
  var lastAdvance = 0;
  var lastSkip = 0;
  var lastTime = -1;
  var lastProgress = Date.now();
  var lastVidId = null;
  var watchNoVideoSince = 0;
  var stallNudged = false;
  var kioskVol = 0.8;
  var kioskMute = false;
  var history = [];         // recently played video ids
  var nowPlaying = null;    // {id, title, channel, startedAt}
  var lastRemoteActivity = Date.now();
  var prefetchedIds = [];   // track prefetch links for cleanup
  var fetchInProgress = false;
  var checkInterval = null;
  var volumePollInterval = null;
  var cecSyncInterval = null;
  var nowPlayingSyncInterval = null;
  var hubProfilePollInterval = null;
  var reloadTimer = null;

  // ============================================================
  // Helpers
  // ============================================================
  function log() {
    var args = Array.prototype.slice.call(arguments);
    args.unshift('[TubeHaus-Autoplay]');
    console.log.apply(console, args);
  }
  function logErr(op, e) {
    console.error('[TubeHaus-Autoplay] ' + op + ' error:', e);
  }

  function channelId() { return CHANNEL_IDS[channelIdx] || CHANNEL_IDS[0]; }
  function channelPath() { return '/channel/' + channelId(); }
  function apiUrl() { return API_BASE_URL + '/channels/' + channelId(); }

  function qKey() { return 'th_queue:' + channelId(); }
  function qiKey() { return 'th_qi:' + channelId(); }
  function qtsKey() { return 'th_queue_ts:' + channelId(); }
  function qchKey() { return 'th_queue_ch:' + channelId(); }
  function cidxKey() { return 'th_channel_idx'; }
  function histKey() { return 'th_history:' + channelId(); }

  function curVideoId() {
    try {
      var v = new URLSearchParams(location.search).get('v');
      if (v) return v;
    } catch (e) {}
    var el = document.querySelector('video');
    if (el) {
      var src = el.currentSrc || el.src || '';
      var m = src.match(/\/vi\/([^\/]+)\//) || src.match(/[?&]v=([^&]+)/);
      if (m) return m[1];
    }
    // Also check ytInitialData
    try {
      if (window.ytInitialData && window.ytInitialData.videoDetails && window.ytInitialData.videoDetails.videoId) {
        return window.ytInitialData.videoDetails.videoId;
      }
    } catch (e) {}
    return null;
  }

  function findVideo() {
    return document.querySelector('video') ||
      document.querySelector('#movie_player video') ||
      document.querySelector('.html5-video-player video');
  }

  function isWatchPage() { return location.pathname.indexOf('/watch') === 0; }

  // Hub queue persistence: dedicated keys mirroring the channel pattern, so
  // hub playback/resume never thrashes the per-channel th_queue:* state.
  function saveHub() {
    try {
      localStorage.setItem('th_hub_queue', JSON.stringify(queue));
      localStorage.setItem('th_hub_qi', String(qi));
      localStorage.setItem('th_hub_ts', String(Date.now()));
    } catch (e) {
      log('Save hub failed:', e);
    }
  }

  function loadHubStored() {
    try {
      var ts = parseInt(localStorage.getItem('th_hub_ts') || '0', 10);
      var q = JSON.parse(localStorage.getItem('th_hub_queue') || '[]');
      var i = parseInt(localStorage.getItem('th_hub_qi') || '0', 10);
      if (q && q.length && isFinite(i)) {
        queue = q; qi = ((i % q.length) + q.length) % q.length;
        rebuildSet();
        return Date.now() - ts < MAX_AGE;
      }
    } catch (e) {
      log('Load hub stored failed:', e);
    }
    return false;
  }

  function save() {
    if (HUB_ACTIVE) { saveHub(); return; }
    try {
      localStorage.setItem(qKey(), JSON.stringify(queue));
      localStorage.setItem(qiKey(), String(qi));
      localStorage.setItem(qtsKey(), String(Date.now()));
      localStorage.setItem(qchKey(), channelId());
      localStorage.setItem(cidxKey(), String(channelIdx));
      localStorage.setItem(histKey(), JSON.stringify(history));
      localStorage.setItem('th_voc', String(videosOnChannel));
      localStorage.setItem('th_cs', String(channelSince));
      localStorage.setItem('th_lra', String(lastRemoteActivity));
    } catch (e) {
      log('Save failed:', e);
    }
  }

  function loadStored() {
    if (HUB_ACTIVE) return loadHubStored();
    try {
      var ch = localStorage.getItem(qchKey());
      if (ch && ch !== channelId()) return false;
      var ts = parseInt(localStorage.getItem(qtsKey()) || '0', 10);
      var q = JSON.parse(localStorage.getItem(qKey()) || '[]');
      var i = parseInt(localStorage.getItem(qiKey()) || '0', 10);
      var ci = parseInt(localStorage.getItem(cidxKey()) || String(START_CHANNEL), 10);
      if (ci >= 0 && ci < CHANNEL_IDS.length) channelIdx = ci;
      videosOnChannel = parseInt(localStorage.getItem('th_voc') || '0', 10) || 0;
      channelSince = parseInt(localStorage.getItem('th_cs') || String(Date.now()), 10) || Date.now();
      history = JSON.parse(localStorage.getItem(histKey()) || '[]');
      if (!Array.isArray(history)) history = [];
      lastRemoteActivity = parseInt(localStorage.getItem('th_lra') || String(Date.now()), 10) || Date.now();
      if (q && q.length && isFinite(i)) {
        queue = q; qi = ((i % q.length) + q.length) % q.length;
        rebuildSet();
        return Date.now() - ts < MAX_AGE;
      }
    } catch (e) {
      log('Load stored failed:', e);
    }
    return false;
  }

  function rebuildSet() {
    idSet = {};
    for (var i = 0; i < queue.length; i++) idSet[queue[i].id] = true;
  }

  function addHistory(id) {
    if (!id) return;
    history = history.filter(function (x) { return x !== id; });
    history.unshift(id);
    if (history.length > HISTORY_SIZE) history = history.slice(0, HISTORY_SIZE);
    save();
  }

  function inHistory(id) { return history.indexOf(id) >= 0; }

  function advanceChannel() {
    channelIdx = (channelIdx + 1) % CHANNEL_IDS.length;
    qi = 0;
    videosOnChannel = 0;
    channelSince = Date.now();
    save();
  }

  function shouldRotateChannel() {
    if (HUB_ACTIVE) return false;
    if (CHANNEL_ROTATE_VIDEOS > 0 && videosOnChannel >= CHANNEL_ROTATE_VIDEOS) return true;
    if (CHANNEL_ROTATE_MINUTES > 0 && Date.now() - channelSince > CHANNEL_ROTATE_MINUTES * 60000) return true;
    return false;
  }

  // ============================================================
  // Queue fetching with better error handling
  // ============================================================
  function fetchHubQueue(cb) {
    if (hubFetchInProgress) {
      if (cb) setTimeout(function () { fetchHubQueue(cb); }, 3000);
      return;
    }
    hubFetchInProgress = true;
    var hubRetryCount = 0;
    var hubMaxRetries = 3;
    var hubBaseDelay = 1000;
    var hubMaxDelay = 15000;

    function hubBackoffMs(attempt) {
      var jitter = Math.floor(Math.random() * 500);
      return Math.min(hubBaseDelay * Math.pow(2, attempt - 1) + jitter, hubMaxDelay);
    }

    function hubDone() { hubFetchInProgress = false; hubRetryCount = 0; }
    function hubFallback(err) {
      hubDone();
      if (queue.length) {
        log('Hub queue unavailable, keeping current queue:', err);
        cb && cb();
        return;
      }
      log('Hub queue unavailable, falling back to channel walk:', err);
      fetchChannelQueue(cb);
    }
    function attemptHub() {
      fetch('/api/p/yt/hub?key=' + encodeURIComponent(HUB_KEY) + '&mode=' + encodeURIComponent(HUB_MODE), { cache: 'no-cache' })
        .then(function (r) {
          if (!r.ok) {
            if (r.status >= 500 && hubRetryCount < hubMaxRetries) {
              hubRetryCount++;
              var delay = hubBackoffMs(hubRetryCount);
              log('Hub HTTP ' + r.status + ', retrying in ' + delay + 'ms (attempt ' + hubRetryCount + '/' + hubMaxRetries + ')');
              setTimeout(attemptHub, delay);
              return;
            }
            throw new Error('HTTP ' + r.status);
          }
          return r.json();
        })
        .then(function (d) {
          var items = (d && d.items) || [];
          var mapped = [];
          for (var i = 0; i < items.length; i++) {
            var it = items[i];
            if (it && it.videoId) mapped.push({ id: it.videoId, views: parseInt(it.viewCount, 10) || 0 });
          }
          if (!mapped.length) { hubFallback(new Error('empty hub queue')); return; }
          queue = mapped; // server order (already ranked); do not re-sort
          if (qi >= queue.length) qi = 0;
          rebuildSet();
          save();
          hubDone();
          log('Hub queue loaded: ' + queue.length + ' videos for ' + HUB_KEY + ':' + HUB_MODE);
          cb && cb();
        })
        .catch(function (err) {
          if (hubRetryCount < hubMaxRetries) {
            hubRetryCount++;
            var delay = hubBackoffMs(hubRetryCount);
            log('Hub fetch error, retrying in ' + delay + 'ms (attempt ' + hubRetryCount + '/' + hubMaxRetries + '):', err);
            setTimeout(attemptHub, delay);
            return;
          }
          hubFallback(err);
        });
    }
    attemptHub();
  }

  function fetchQueue(cb) {
    if (fetchInProgress || hubFetchInProgress) {
      // a fetch is already in progress; skip this request to avoid duplicate queue loads
      cb && cb();
      return;
    }
    refreshHubProfile();   // pick up hub switches made in the web UI since the last fetch
    if (HUB_ACTIVE) { fetchHubQueue(cb); return; }
    fetchChannelQueue(cb);
  }

  function fetchChannelQueue(cb) {
    if (fetchInProgress) return;
    fetchInProgress = true;

    function views(v) { try { return parseInt(v.viewCount || 0, 10) || 0; } catch (e) { return 0; } }
    var all = [], pages = 0, MAX_PAGES = 60;
    var retryCount = 0;
    var maxRetries = 5;
    var baseDelay = 1000;
    var maxDelay = 30000;

    function backoffMs(attempt) {
      var jitter = Math.floor(Math.random() * 500);
      return Math.min(baseDelay * Math.pow(2, attempt - 1) + jitter, maxDelay);
    }

    function page(url, attempt) {
      if (attempt > maxRetries) {
        log('Fetch page exhausted retries for ' + url);
        finish();
        return;
      }
      fetch(url, { cache: 'no-cache' })
        .then(function (r) {
          if (r.status === 429 || r.status >= 500) {
            retryCount++;
            var delay = backoffMs(retryCount);
            log('HTTP ' + r.status + ', retrying in ' + delay + 'ms (attempt ' + retryCount + '/' + maxRetries + ')');
            setTimeout(function () { page(url, retryCount); }, delay);
            return;
          }
          if (!r.ok) throw new Error('HTTP ' + r.status);
          return r.json();
        })
        .then(function (d) {
          if (!d) return;
          var vids = (d && (d.videos || d.latestVideos)) || [];
          vids = vids.filter(function (v) { return v && v.videoId; });
          all = all.concat(vids);
          pages++;
          var cont = d && d.continuation;
          retryCount = 0;
          if (cont && pages < MAX_PAGES) {
            setTimeout(function () { page(apiUrl() + '/videos?continuation=' + encodeURIComponent(cont)); }, 400);
          } else {
            finish();
          }
        })
        .catch(function (err) {
          retryCount++;
          if (retryCount > maxRetries) {
            log('Fetch page exhausted retries:', err);
            finish();
            return;
          }
          var delay = backoffMs(retryCount);
          log('Fetch page error, retrying in ' + delay + 'ms (attempt ' + retryCount + '/' + maxRetries + '):', err);
          setTimeout(function () { page(url, retryCount); }, delay);
        });
    }

    function finish() {
      fetchInProgress = false;
      retryCount = 0;
      all = all.filter(function (v) { return v && v.videoId; });
      var live = [], notLive = [];
      for (var i = 0; i < all.length; i++) {
        var v = all[i];
        if (v.liveNow) live.push(v);
        else notLive.push(v);
      }
      live.sort(function (a, b) { return views(b) - views(a); });
      notLive.sort(function (a, b) { return views(b) - views(a); });
      var ordered = live.concat(notLive);
      if (ordered.length) {
        queue = ordered.map(function (v) { return { id: v.videoId, views: views(v), live: !!v.liveNow }; });
        if (qi >= queue.length) qi = 0;
        rebuildSet();
        save();
        var nLive = live.length;
        log('Queue loaded: ' + queue.length + ' videos for channel ' + channelId() + ' (' + nLive + ' live)');
      } else {
        log('No videos found for channel ' + channelId());
      }
      cb && cb();
    }

    page(apiUrl() + '/videos');
  }

  // ============================================================
  // Navigation
  // ============================================================
  function nav(href) {
    location.replace(href);
  }

  function goIndex(i) {
    if (!queue.length) return;
    if (HUB_ACTIVE && i >= queue.length) {
      // Hub queue exhausted: refetch and start the fresh queue at the top.
      fetchQueue(function () { if (queue.length) goIndex(0); });
      return;
    }
    qi = ((i % queue.length) + queue.length) % queue.length;
    save();
    prefetchNext();
    switchInputToPi();
    nav('/watch?v=' + queue[qi].id);
  }

  function switchInputToPi() {
    try {
      fetch(CEC_BRIDGE_URL + '/input/switch', { method: 'POST', cache: 'no-store' }).catch(function (e) { logErr('switchInputToPi', e); });
    } catch (e) { logErr('switchInputToPi', e); }
  }

  function goNextChannel() {
    if (HUB_ACTIVE) { goIndex(qi + 1); return; }
    advanceChannel();
    if (!queue.length) {
      if (loadStored()) { check(); return; }
      fetchQueue(function () { setTimeout(check, 5000); });
      return;
    }
    goIndex(0);
  }

  // ============================================================
  // Prefetch with cleanup
  // ============================================================
  function prefetchNext() {
    try {
      var MAX_PREFETCH_AHEAD = 2;   // pre-warm the next 2 videos for smoother transitions
      var prefetched = 0;
      for (var step = 1; step <= MAX_PREFETCH_AHEAD; step++) {
        var ni = (qi + step) % queue.length;
        var nid = queue[ni] && queue[ni].id;
        if (!nid || prefetchedIds.indexOf(nid) >= 0) continue;
        
        // Cleanup old prefetch links
        while (prefetchedIds.length >= MAX_PREFETCH_LINKS) {
          var oldId = prefetchedIds.shift();
          var oldLink = document.querySelector('link[rel="prefetch"][href*="' + oldId + '"]');
          if (oldLink && oldLink.parentNode) oldLink.parentNode.removeChild(oldLink);
        }
        
        prefetchedIds.push(nid);
        var l = document.createElement('link');
        l.rel = 'prefetch';
        l.href = '/watch?v=' + nid;
        l.as = 'document';
        (document.head || document.documentElement).appendChild(l);
        prefetched++;
      }
    } catch (e) {
      log('Prefetch error:', e);
    }
  }

  // ============================================================
  // Audio enforcement
  // ============================================================
  function enforceAudio(v) {
    if (!v) return;
    if (v.muted !== kioskMute) v.muted = kioskMute;
    if (Math.abs(v.volume - kioskVol) > 0.01) v.volume = kioskVol;
  }

  // ============================================================
  // OSD
  // ============================================================
  var osdEl = null, osdTimer = null;
  function showOSD(text, sub) {
    try {
      if (!osdEl || !osdEl.isConnected) {
        osdEl = document.createElement('div');
        osdEl.id = 'th-osd';
        osdEl.style.cssText = 'position:fixed;top:24px;left:50%;transform:translateX(-50%);' +
          'z-index:2147483647;background:rgba(0,0,0,.78);color:#fff;padding:12px 20px;border-radius:10px;' +
          'font:600 18px system-ui,sans-serif;display:flex;flex-direction:column;align-items:center;' +
          'pointer-events:none;opacity:0;transition:opacity .2s';
        (document.body || document.documentElement).appendChild(osdEl);
      }
      var pct = kioskMute ? 0 : Math.round(kioskVol * 100);
      var label = kioskMute ? 'Muted' : 'Volume ' + pct + '%';
      osdEl.innerHTML = '<div style="font-weight:700">' + esc(text) + '</div>' +
        (sub ? '<div style="font-size:14px;opacity:.85;margin-top:4px">' + esc(sub) + '</div>' : '') +
        '<div style="margin-top:8px;display:inline-block;width:140px;height:8px;background:#555;border-radius:4px;overflow:hidden">' +
        '<span style="display:block;height:100%;width:' + pct + '%;background:#fff"></span></div>';
      osdEl.style.opacity = '1';
      clearTimeout(osdTimer);
      osdTimer = setTimeout(function () { if (osdEl) osdEl.style.opacity = '0'; }, 1800);
    } catch (e) {}
  }
  function esc(s) { return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }

  // ============================================================
  // Now playing
  // ============================================================
  function updateNowPlaying(id, title, channel) {
    nowPlaying = { id: id, title: title || '', channel: channel || channelId(), startedAt: Date.now() };
  }

  function getNowPlaying() {
    if (!nowPlaying) return null;
    var v = findVideo();
    var cur = v ? (v.currentTime || 0) : 0;
    var dur = v ? (v.duration || 0) : 0;
    var rs = v ? (v.readyState || 0) : 0;
    return {
      id: nowPlaying.id,
      title: nowPlaying.title,
      channel: nowPlaying.channel,
      hub: HUB_KEY ? HUB_KEY + ':' + HUB_MODE : '',
      startedAt: nowPlaying.startedAt,
      currentTime: cur,
      duration: dur,
      paused: v ? v.paused : true,
      muted: kioskMute,
      volume: Math.round(kioskVol * 100),
      readyState: rs
    };
  }

  // ============================================================
  // Remote activity & standby
  // ============================================================
  function noteRemoteActivity() {
    lastRemoteActivity = Date.now();
    save();
  }

  function checkAutoStandby() {
    if (AUTO_STANDBY_MINUTES <= 0) return;
    var idle = Date.now() - lastRemoteActivity;
    if (idle >= AUTO_STANDBY_MINUTES * 60000) {
      try {
        fetch(CEC_BRIDGE_URL + '/power/off', { method: 'POST', cache: 'no-store' }).catch(function (e) { logErr('checkAutoStandby fetch', e); });
      } catch (e) { logErr('checkAutoStandby', e); }
    }
  }

  // ============================================================
  // CEC bridge polling
  // ============================================================
  var cecFailureCount = 0;
  var cecCircuitOpen = false;
  var cecCircuitUntil = 0;
  var cecLastGoodVol = null;
  var cecLastGoodMute = null;
  var cecMaxFailures = 5;
  var cecBaseBackoff = 3000;
  var cecMaxBackoff = 60000;

  function pollVolume() {
    checkPendingChannel();
    if (cecCircuitOpen && Date.now() < cecCircuitUntil) return;
    if (cecCircuitOpen && Date.now() >= cecCircuitUntil) {
      cecCircuitOpen = false;
      cecFailureCount = 0;
      log('CEC circuit half-open, retrying volume poll');
    }
    try {
      fetch(CEC_BRIDGE_URL + '/volume', { cache: 'no-store' })
        .then(function (r) { return r.json(); })
        .then(function (d) {
          cecFailureCount = 0;
          cecCircuitOpen = false;
          cecLastGoodVol = (typeof d.vol === 'number') ? Math.max(0, Math.min(1, d.vol / 100)) : kioskVol;
          cecLastGoodMute = !!d.mute;
          var nv = cecLastGoodVol;
          var nm = cecLastGoodMute;
          if (nv !== kioskVol || nm !== kioskMute) {
            kioskVol = nv;
            kioskMute = nm;
            showOSD(kioskMute ? 'Muted' : 'Volume', Math.round(kioskVol * 100) + '%');
            syncVolumeToSettings(nv, nm);
          }
          var ac = d.action;
          if (ac) {
            noteRemoteActivity();
            if (ac === "next") { advance(); }
            else if (ac === "prev") { goIndex(qi - 1); }
            else if (ac === "play_pause") { togglePlayPause(); }
            else if (ac === "up") { dispatchKey("ArrowUp"); }
            else if (ac === "down") { dispatchKey("ArrowDown"); }
            else if (ac === "left") { dispatchKey("ArrowLeft"); }
            else if (ac === "right") { dispatchKey("ArrowRight"); }
            else if (ac === "select") { dispatchKey("Enter"); }
            else if (ac === "back") { dispatchKey("Escape"); }
            else if (ac === "home") { nav("/"); }
            else if (ac === "info") { showOSD("Info", ""); }
          }
          checkAutoStandby();
        })
        .catch(function (err) {
          cecFailureCount++;
          log('Poll volume error (' + cecFailureCount + ' consecutive):', err);
          if (cecFailureCount >= cecMaxFailures) {
            cecCircuitOpen = true;
            var delay = Math.min(cecBaseBackoff * Math.pow(2, cecFailureCount - cecMaxFailures), cecMaxBackoff);
            cecCircuitUntil = Date.now() + delay;
            log('CEC circuit open, pausing volume poll for ' + delay + 'ms');
          }
        });
    } catch (e) {
      cecFailureCount++;
      log('Poll volume exception (' + cecFailureCount + ' consecutive):', e);
      if (cecFailureCount >= cecMaxFailures) {
        cecCircuitOpen = true;
        var delay = Math.min(cecBaseBackoff * Math.pow(2, cecFailureCount - cecMaxFailures), cecMaxBackoff);
        cecCircuitUntil = Date.now() + delay;
        log('CEC circuit open, pausing volume poll for ' + delay + 'ms');
      }
    }
  }

  function dispatchKey(key) {
    try {
      var ev = new KeyboardEvent("keydown", { key: key, code: key, bubbles: true, cancelable: true, view: window });
      document.dispatchEvent(ev);
      var ev2 = new KeyboardEvent("keyup", { key: key, code: key, bubbles: true, cancelable: true, view: window });
      document.dispatchEvent(ev2);
    } catch (e) { logErr('dispatchKey', e); }
  }

  function syncVolumeToSettings(vol, muted) {
    try {
      var s = JSON.parse(localStorage.getItem('yt.settings') || '{}');
      s.volume = vol;
      s.muted = muted;
      localStorage.setItem('yt.settings', JSON.stringify(s));
    } catch (e) { logErr('syncVolumeToSettings', e); }
  }

  function syncVolumeToCEC() {
    try {
      var s = JSON.parse(localStorage.getItem('yt.settings') || '{}');
      var nv = typeof s.volume === 'number' ? Math.max(0, Math.min(1, s.volume)) : kioskVol;
      var nm = !!s.muted;
      if (Math.abs(nv - kioskVol) > 0.02 || nm !== kioskMute) {
        fetch(CEC_BRIDGE_URL + '/volume/set', {
          method: 'POST', cache: 'no-store',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ vol: Math.round(nv * 100), mute: nm })
        }).catch(function (e) { logErr('syncVolumeToCEC fetch', e); });
      }
    } catch (e) { logErr('syncVolumeToCEC', e); }
  }

  function syncNowPlayingToCEC() {
    try {
      var np = getNowPlaying();
      if (np) {
        fetch(CEC_BRIDGE_URL + '/now-playing', {
          method: 'POST', cache: 'no-store',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(np)
        }).catch(function (e) { logErr('syncNowPlayingToCEC fetch', e); });
      }
    } catch (e) { logErr('syncNowPlayingToCEC', e); }
  }

  // ============================================================
  // Player settings
  // ============================================================
  function applySettings() {
    try {
      var s = JSON.parse(localStorage.getItem('yt.settings') || '{}');
      s.autoplay = false;
      s.autoplayNext = false;
      s.calm = true;
      s.miniplayer = false;
      s.quality = '720';
      s.buffer = 45;
      s.dearrow = false;
      s.heatmap = false;
      s.smart = false;
      s.sponsor = true;
      s.sponsorCats = ['sponsor', 'outro', 'music_offtopic'];
      s.ambient = true;
      s.mediaSession = true;
      s.theme = 'dark';
      s.nativeIphone = false;
      s.dataSaver = false;
      localStorage.setItem('yt.settings', JSON.stringify(s));
    } catch (e) { logErr('resetDefaults', e); }
  }

  function injectFullscreenStyle() {
    if (document.getElementById('th-fs-style')) return;
    var st = document.createElement('style');
    st.id = 'th-fs-style';
    st.textContent =
      '.ytp{position:fixed!important;inset:0!important;width:100vw!important;height:100vh!important;' +
      'z-index:2147483647!important;background:#000!important;margin:0!important;padding:0!important}' +
      '.ytp video{width:100%!important;height:100%!important;object-fit:contain!important}' +
      '.ytp-top,.ytp-end{display:none!important}' +
      'html,body{background:#000!important;overflow:hidden!important}';
    (document.head || document.documentElement).appendChild(st);
  }

  function setQuality() {
    try {
      var p = document.querySelector('#movie_player') || document.querySelector('.html5-video-player');
      if (p && p.setPlaybackQualityRange) p.setPlaybackQualityRange('medium', 'hd720');
      if (p && p.setPlaybackQuality) p.setPlaybackQuality('hd720');
    } catch (e) {}
  }

  // ============================================================
  // Playback control
  // ============================================================
  function advance() {
    var now = Date.now();
    if (now - lastAdvance < 4000) return;
    lastAdvance = now;
    goIndex(qi + 1);
  }

  function skipNext() {
    var now = Date.now();
    if (now - lastSkip < 2500) return;
    lastSkip = now;
    goIndex(qi + 1);
  }

  function togglePlayPause() {
    var v = findVideo();
    if (!v) return;
    if (v.paused) {
      var p = v.play();
      if (p && p.catch) p.catch(function (e) { logErr('video play', e); });
    } else {
      v.pause();
    }
    showOSD(v.paused ? 'Paused' : 'Playing', '');
  }

  function playVideo() {
    var v = findVideo();
    if (!v) return;
    if (v.paused || v.ended) {
      var p = v.play();
      if (p && p.catch) p.catch(function (e) { logErr('video play', e); });
    }
  }

  // ============================================================
  // Main check loop
  // ============================================================
  function check() {
    injectFullscreenStyle();
    if (!queue.length) {
      if (loadStored()) { check(); return; }
      fetchQueue(function () { setTimeout(check, 5000); });
      return;
    }

    var id = curVideoId();

    if (isWatchPage()) {
      if (id && !idSet[id]) { goIndex(qi); return; }

      if (id !== lastVidId) {
        lastVidId = id;
        lastTime = -1;
        lastProgress = Date.now();
        watchNoVideoSince = 0;
        lastEnded = false;
        stallNudged = false;
        videosOnChannel++;
        channelSince = channelSince || Date.now();
        addHistory(id);
        var titleEl = document.querySelector('h1 yt-formatted-string, h1');
        var title = titleEl ? titleEl.textContent || '' : '';
        updateNowPlaying(id, title, channelId());
        showOSD('Now playing', title || id);
        syncNowPlayingToCEC();
        if (shouldRotateChannel()) { goNextChannel(); return; }
        playVideo();
      }

      var v = findVideo();
      if (!v) {
        if (!watchNoVideoSince) watchNoVideoSince = Date.now();
        if (Date.now() - watchNoVideoSince > VIDEO_LOAD_TIMEOUT_MS) { location.reload(); return; }
        setTimeout(check, 1500); return;
      }
      watchNoVideoSince = 0;

      var errEl = document.querySelector('.ytp-err.show');
      if (v.error || errEl) { skipNext(); return; }

      enforceAudio(v);

      // Rotate channels even during a long live stream (time-based rotation)
      if (shouldRotateChannel()) { goNextChannel(); return; }

      if (v.ended) {
        if (!lastEnded) { lastEnded = true; goNextChannel(); }
        return;
      }
      lastEnded = false;

      if (v.paused) {
        if (v.currentTime > 0 || curVideoId()) {
          var p = v.play();
          if (p && p.catch) p.catch(function () {});
        }
        return;
      }

      prefetchNext();
      if (v.currentTime !== lastTime) {
        lastTime = v.currentTime;
        lastProgress = Date.now();
        stallNudged = false;
      } else {
        var stalled = Date.now() - lastProgress;
        var buffering = v.readyState < 3;
        if (buffering) {
          if (stalled > BUFFERING_THRESHOLD_MS) skipNext();
        } else if (stalled > NUDGE_THRESHOLD_MS && !stallNudged) {
          stallNudged = true;
          lastProgress = Date.now();
          var np = v.play();
          if (np && np.catch) np.catch(function () {});
        } else if (stalled > STALL_THRESHOLD_MS) {
          skipNext();
        }
      }
      return;
    }

    qi = 0;
    save();
    goIndex(0);
  }

  // ============================================================
  // Keyboard shortcuts
  // ============================================================
  function handleKey(e) {
    var k = e.key;
    if (/^[1-9]$/.test(k) && !e.ctrlKey && !e.altKey && !e.metaKey) {
      var idx = +k - 1;
      if (idx >= 0 && idx < CHANNEL_IDS.length && idx !== channelIdx) {
        e.preventDefault();
        noteRemoteActivity();
        channelIdx = idx;
        qi = 0;
        videosOnChannel = 0;
        channelSince = Date.now();
        save();
        if (!queue.length) { fetchQueue(function () { setTimeout(check, 5000); }); return; }
        goIndex(0);
        return;
      }
    }
    if (k === '0' && !e.ctrlKey && !e.altKey && !e.metaKey) {
      e.preventDefault();
      noteRemoteActivity();
      advanceChannel();
      if (!queue.length) { fetchQueue(function () { setTimeout(check, 5000); }); return; }
      goIndex(0);
      return;
    }
    if (k === '?' || k === 'h' || k === 'H') {
      e.preventDefault();
      noteRemoteActivity();
      showHelp();
      return;
    }
  }

  function showHelp() {
    var helpEl = document.getElementById('th-help');
    if (helpEl) {
      helpEl.style.opacity = helpEl.style.opacity === '1' ? '0' : '1';
      return;
    }
    try {
      helpEl = document.createElement('div');
      helpEl.id = 'th-help';
      helpEl.style.cssText = 'position:fixed;top:0;left:0;width:100vw;height:100vh;' +
        'z-index:2147483647;background:rgba(0,0,0,0.85);color:#fff;' +
        'font:14px system-ui,sans-serif;display:flex;flex-direction:column;align-items:center;' +
        'justify-content:center;padding:30px;pointer-events:auto;opacity:1;transition:opacity .2s';
      helpEl.innerHTML =
        '<div style="background:rgba(255,255,255,0.08);backdrop-filter:blur(12px);' +
        'border:1px solid rgba(255,255,255,0.14);border-radius:16px;padding:30px;max-width:560px">' +
        '<h2 style="margin-bottom:16px;font-size:1.4rem">TV Remote Shortcuts</h2>' +
        '<table style="width:100%;border-collapse:collapse">' +
        '<tr><td style="padding:6px 0;color:#94a3b8">1-9</td><td style="padding:6px 0;text-align:right">Jump to channel</td></tr>' +
        '<tr><td style="padding:6px 0;color:#94a3b8">0</td><td style="padding:6px 0;text-align:right">Next channel</td></tr>' +
        '<tr><td style="padding:6px 0;color:#94a3b8">Vol+/Vol-</td><td style="padding:6px 0;text-align:right">Volume up/down</td></tr>' +
        '<tr><td style="padding:6px 0;color:#94a3b8">Mute</td><td style="padding:6px 0;text-align:right">Toggle mute</td></tr>' +
        '<tr><td style="padding:6px 0;color:#94a3b8">Next/Prev Track</td><td style="padding:6px 0;text-align:right">Skip video</td></tr>' +
        '<tr><td style="padding:6px 0;color:#94a3b8">Play/Pause</td><td style="padding:6px 0;text-align:right">Pause video</td></tr>' +
        '<tr><td style="padding:6px 0;color:#94a3b8">▲/▼/◀/▶/✓</td><td style="padding:6px 0;text-align:right">Navigate TubeHaus UI</td></tr>' +
        '<tr><td style="padding:6px 0;color:#94a3b8">Back</td><td style="padding:6px 0;text-align:right">Go home</td></tr>' +
        '<tr><td style="padding:6px 0;color:#94a3b8">? or h</td><td style="padding:6px 0;text-align:right">Toggle this help</td></tr>' +
        '</table>' +
        '<p style="margin-top:18px;font-size:12px;color:#64748b">Press ? again to close</p>' +
        '</div>';
      (document.body || document.documentElement).appendChild(helpEl);
      setTimeout(function () {
        if (helpEl) helpEl.style.opacity = '0';
        setTimeout(function () {
          if (helpEl && helpEl.parentNode) helpEl.parentNode.removeChild(helpEl);
        }, 300);
      }, 6000);
    } catch (e) {}
  }

  // ============================================================
  // Initialization
  // ============================================================
  function init() {
    log('Initializing TubeHaus Autoplay v2');
    applySettings();
    injectFullscreenStyle();
    
    // Load config from yt.settings if available
    try {
      var s = JSON.parse(localStorage.getItem('yt.settings') || '{}');
      if (s.kioskVol !== undefined) kioskVol = s.kioskVol;
      if (s.kioskMute !== undefined) kioskMute = s.kioskMute;
    } catch (e) {}

    loadStored();
    
    // Initial check
    setTimeout(check, 1500);
    
    // Periodic checks
    checkInterval = setInterval(check, 1500);
    volumePollInterval = setInterval(pollVolume, 3000);
    cecSyncInterval = setInterval(syncVolumeToCEC, 5000);
    nowPlayingSyncInterval = setInterval(syncNowPlayingToCEC, 5000);
    hubProfilePollInterval = setInterval(pollHubProfile, 30000);
    setTimeout(pollHubProfile, 5000);   // and once shortly after boot
    
    addEventListener('keydown', handleKey);
    
    // Background queue refresh
    function backgroundFetch() {
      if (!queue.length) fetchQueue();
      setInterval(function () { fetchQueue(); }, MAX_AGE);
    }
    if (window.requestIdleCallback) requestIdleCallback(backgroundFetch, { timeout: 3000 });
    else setTimeout(backgroundFetch, 3000);

    addEventListener('load', function () { setTimeout(check, 1000); });

    // Auto-reload after 1 hour to prevent memory leaks
    reloadTimer = setTimeout(function () { location.reload(); }, 60 * 60 * 1000);
    
    log('Autoplay initialized');
  }

  // Cleanup on unload
  window.addEventListener('beforeunload', function() {
    if (checkInterval) clearInterval(checkInterval);
    if (volumePollInterval) clearInterval(volumePollInterval);
    if (cecSyncInterval) clearInterval(cecSyncInterval);
    if (nowPlayingSyncInterval) clearInterval(nowPlayingSyncInterval);
    if (hubProfilePollInterval) clearInterval(hubProfilePollInterval);
    if (reloadTimer) clearTimeout(reloadTimer);
  });

  // Start
  init();
})();