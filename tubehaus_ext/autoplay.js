// TubeHaus kiosk autoplay content script.
// Plays a playlist of YouTube channels, one after another. For each channel it
// walks the channel's full catalogue by view count and plays the most popular
// videos first. It never uses the player's "Next" button and disables the
// player's own autoplay. Playback position and channel index persist across
// reloads via localStorage so the kiosk resumes the sequence after reboot.
// TV remote volume keys (HDMI-CEC) are read from cec_volume.py on :8765 and
// applied to the <video> element and persisted to yt.settings.
(function () {
  'use strict';

  // Playlist of channels to autoplay, in order. Add private / public channel IDs here.
  // The very best EDM live sets across every subgenre:
  // Cercle (cinematic), Boiler Room (club/rave), Insomniac (EDC festival), Tomorrowland (mainstage),
  // Awakenings (techno), UKF Drum & Bass (DnB/bass), UKF Dubstep (dubstep), Anjunadeep (melodic house),
  // Mixmag (The Lab), Monstercat (label showcase sets), MrSuicideSheep (melodic/chill),
  // UMF TV (Ultra Music Festival), Spinnin' Records (dance label, 32M subs), Armada Music TV (5.5M subs),
  // Above & Beyond (trance live sets), Anjunabeats (trance label), DJ Mag (HQ DJ sets),
  // Hospital Records (DnB label), Defected Records (house), Dirtybird (house/techno),
  // Fabric London (techno club), Dekmantel (techno festival), DGTL (festival full sets),
  // NTS Radio (eclectic electronic), Resident Advisor (underground electronic),
  // elrow (Ibiza party brand), Hï Ibiza (world's #1 club), Ushuaïa Ibiza (iconic open-air),
  // then DJ ICEKTV (default / private channel).
  // CHANNEL_ROTATE_VIDEOS cycles through every channel so all of them auto-play.
  var CHANNEL_IDS = [
    'UCPKT_csvP72boVX0XrMtagQ',   // Cercle (@cercle) — cinematic EDM live sets
    'UCGBpxWJr9FNOcFYA5GkKrMg',   // Boiler Room (@boilerroom) — club & rave sets
    'UCr45VhwCBYwMfdN-gz7W_OA',   // Insomniac (@insomniac) — EDC festival full sets
    'UCsN8M73DMWa8SPp5o_0IAQQ',   // Tomorrowland (@tomorrowland) — mainstage festival sets
    'UCV6qd2kF9ShJj_vaej6AJ9Q',   // Awakenings (@awakeningsevent) — techno festival sets
    'UCr8oc-LOaApCXWLjL7vdsgw',   // UKF Drum & Bass (@ukfdrumandbass) — DnB/bass
    'UCfLFTP1uTuIizynWsZq2nkQ',   // UKF Dubstep (@ukfdubstep) — dubstep
    'UCbDgBFAketcO26wz-pR6OKA',   // Anjunadeep (@anjunadeep) — deep melodic house
    'UCQdCIrTpkhEH5Z8KPsn7NvQ',   // Mixmag (@mixmag) — The Lab live sets
    'UCJ6td3C9QlPO9O_J5dF4ZzA',   // Monstercat (@Monstercat) — label showcase sets
    'UC5nc_ZtjKW1htCVZVRxlQAQ',   // MrSuicideSheep (@MrSuicideSheep) — melodic/chill electronic
    'UCX9fOfRkHANZM8iFWhMSpNg',   // UMF TV (@umftv) — Ultra Music Festival live sets
    'UCpDJl2EmP7Oh90Vylx0dZtA',   // Spinnin' Records (@spinninrecords) — dance label, 32M subs
    'UCGZXYc32ri4D0gSLPf2pZXQ',   // Armada Music TV (@armadamusictv) — 5.5M subs dance label
    'UCVE-ybBDg3UHSUylEVdPAsw',   // Above & Beyond (@aboveandbeyond) — trance live sets
    'UCC1qRH2kSGu7AzBwqEPVnjg',   // Anjunabeats (@anjunabeats) — trance label sets
    'UCJEKlziKdxoos1qbptjGgLg',   // DJ Mag (@djmag) — HQ DJ sets
    'UCw49uOTAJjGUdoAeUcp7tOg',   // Hospital Records (@hospitalrecords) — DnB label sets
    'UCnOxaDXBiBXg9Nn9hKWu6aw',   // Defected Records (@DefectedMusic) — house, 1.5M subs
    'UCD7UAd18FFkcJ22wxNNwq7A',   // Dirtybird (@dirtybirdrecords) — house/techno
    'UCEpSQWHN-ZBcT6n4_paHO_A',   // Fabric London (@fabriclondonEC1) — techno club
    'UCtUI3CJsQazs3WAaEE3ce9w',   // Dekmantel (@dkmntl) — techno festival full sets
    'UCXAuu4lli9oBgKZVGapNvBw',   // DGTL Festival (@DGTLfestival) — festival full sets
    'UCmqKuYoZCI7D6FQzDv5nKNw',   // NTS Radio (@NTSLIVEUK) — eclectic electronic radio
    'UCDHvlud7Hf86FxFsogrBcMg',   // Resident Advisor (@ResidentAdvisor) — underground electronic, 1.26M subs
    'UCDxMwHtvoQ2WzfgbpHdN5dQ',   // elrow (@elrowofficial) — Ibiza party brand
    'UC072CZUvhdCg6Dsdvc18NkQ',   // Hï Ibiza (@hiibizaofficial) — world's #1 club
    'UCgE_8JCb1dsweUxuCOW96Pg',   // Ushuaïa Ibiza (@ushuaiaibiza) — iconic open-air
    'UCtqJjb-miZrlCYrQq4iXfgQ',   // @DJICEKTV (default / private channel)
    'UCalCDSmZAYD73tqVZ4l8yJg',   // A State Of Trance (@asot) — Armin van Buuren trance, 953K subs
    'UCuCFbUOszL3QkYVUWZzKH8Q',   // Musical Freedom (@tiesto) — Tiësto, 787K subs
    'UCYEK6xds6eo-3tr4xRdflmQ',   // deadmau5 — tech-house/EDM
    'UCpm-eB6U_qtPYYQC7kjlNIA',   // CamelPhat — melodic techno, 233K subs
    'UC6iin46o7SrAsnl9ig__vlw',   // RÜFÜS DU SOL — live electronic, 1.04M subs
    'UCozj7uHtfr48i6yX6vkJzsA',   // This Never Happened (@lane8) — deep house, 560K subs
    'UC7RZ3YtxzlR61_3kfjdolAA',   // Creamfields — festival full sets
    'UCrj3oAIA8BijBvjlT93JSIA',   // Jamie Jones / Paradise — house, 33.2K subs
    'UCLhuQUWhj-COLxc8gFWQl3A',   // ANTS / United Ants — Ibiza tech house, 35K subs
    'UClJz6TjG4c3_XymRzJTm4aQ',   // Adam Beyer / Drumcode — techno, 47.1K subs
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
  ];
  var START_CHANNEL = 0;              // index into CHANNEL_IDS to begin with
  var MAX_AGE = 1 * 60 * 60 * 1000;   // refresh full catalogue every 1 h
  var CHANNEL_ROTATE_VIDEOS = 8;      // auto-switch channel after N videos (plays all channels in rotation)
  var CHANNEL_ROTATE_MINUTES = 0;     // auto-switch channel after T minutes (0 = disabled)
  var HISTORY_SIZE = 50;              // recent videos to avoid repeating
  var AUTO_STANDBY_MINUTES = 0;       // auto TV standby after N min of no remote activity (0 = disabled)
  var MAX_HEIGHT = 1080;               // max video height for best quality HDMI output (1080p = Pi 4 hardware decode limit)

  var queue = [];      // current channel's queue [{id, views}] sorted by views desc
  var qi = 0;          // current index into current channel's queue
  var idSet = {};      // membership test: only this channel's ids
  var channelIdx = START_CHANNEL;
  var videosOnChannel = 0;   // videos played on current channel this rotation
  var channelSince = Date.now(); // when current channel started
  var lastEnded = false;
  var lastAdvance = 0;
  var lastSkip = 0;
  var lastTime = -1;
  var lastProgress = Date.now();
  var lastVidId = null;
  var watchNoVideoSince = 0;
  var stallNudged = false;
  var bufferingSince = 0;          // timestamp when waiting event last fired (0 = not buffering)
  var reloadCount = 0;          // consecutive page reloads (prevents infinite reload loop)
  var MAX_RELOADS = 10;         // stop reloading after N failed attempts
  var kioskVol = 0.8;
  var kioskMute = false;
  var history = [];          // recently played video ids
  var nowPlaying = null;     // {id, title, channel, startedAt}
  var lastRemoteActivity = Date.now(); // for auto-standby
  var bridgeUp = true;                 // CEC bridge reachable?
  var bridgeDownSince = 0;             // when bridge went down (0 = up)
  var browseMode = false;              // browse/search overlay active?
  var browseResults = [];              // fetched trending/popular videos
  var browseSel = 0;                   // selected result index
  var browseOffset = 0;                // scroll offset for rendering
  var BROWSE_PAGE_SIZE = 12;           // results per page
  var browseSearch = "";               // current search query ("" = trending/popular)
  var browseSearching = false;         // search in progress
  var overlayVisible = false;          // QR code + control overlay visible?
  var overlayEl = null;                // overlay element reference
  var checking = false;                // prevents concurrent check() execution
  var cachedVideoEl = null;            // cached <video> element (revalidated on video change)
  var lastEnforcedMute = null;         // last enforced mute state (avoid redundant DOM writes)
  var lastEnforcedVol = null;          // last enforced volume (avoid redundant DOM writes)
  var lastSetQuality = null;           // last quality string set on player (avoid redundant calls)
  var pollIntervalMs = 500;            // adaptive poll interval (500ms active, 2000ms stable)
  var lastNowPlayingSync = null;       // last now-playing payload synced to CEC bridge
  var nextCheckDelayMs = 500;          // delay for next scheduleCheck() call

  // Audio enhancement: Web Audio API context for volume normalization
  var audioCtx = null;
  var audioGainNode = null;
  var audioCompressor = null;
  var audioAnalyser = null;
  var audioSource = null;
  var perVideoVolumes = {};            // remembered volume per video id
  var targetLoudness = -16;            // LUFS target for normalization
  var volumeFadeTimer = null;          // for smooth volume transitions
  var isTransitioning = false;         // video transition in progress
  var nextVideoPreloaded = false;      // next video page preloaded
  var stallRecoveryCount = 0;          // consecutive stall recoveries
  var maxStallRecoveries = 3;          // max recoveries before full reload
  var qualityChangePending = false;    // quality change requested
  var lastQualityCheck = 0;            // throttle quality checks
  var videoLoadStartTime = 0;          // track video load latency
  
  // TV mode: force spatial navigation for TV remote control
  var tvModeEnabled = false;

  function channelId() { return CHANNEL_IDS[channelIdx] || CHANNEL_IDS[0]; }
  function channelPath() { return '/channel/' + channelId(); }
  function apiUrl() { return '/api/v1/channels/' + channelId(); }

  function qKey() { return 'th_queue:combined'; }
  function qiKey() { return 'th_qi:combined'; }
  function qtsKey() { return 'th_queue_ts:combined'; }
  function qchKey() { return 'th_queue_ch:combined'; }
  function cidxKey() { return 'th_channel_idx'; }
  function histKey() { return 'th_history:combined'; }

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
    return null;
  }

  function findVideo() {
    return document.querySelector('video') ||
      document.querySelector('#movie_player video') ||
      document.querySelector('.html5-video-player video');
  }

  // Cached video element accessor: avoids repeated DOM queries during playback.
  // Invalidated when lastVidId changes (new video loaded).
  function getVideoEl() {
    if (!cachedVideoEl || !cachedVideoEl.isConnected) {
      cachedVideoEl = findVideo();
    }
    return cachedVideoEl;
  }

  function invalidateVideoCache() {
    cachedVideoEl = null;
  }

  // Media event listeners: respond to playback events instantly instead of polling.
  var mediaEventsBound = false;
  function bindMediaEvents(v) {
    if (mediaEventsBound) return;
    mediaEventsBound = true;
    v.addEventListener('waiting', function () {
      bufferingSince = Date.now();
    });
    v.addEventListener('playing', function () {
      lastProgress = Date.now();
      stallNudged = false;
      bufferingSince = 0;
    });
    v.addEventListener('ended', function () {
      if (!lastEnded) { lastEnded = true; goIndex(qi + 1); }
    });
    v.addEventListener('error', function () {
      skipNext();
    });
    v.addEventListener('loadedmetadata', function () {
      setQuality();
    });
  }

  function isWatchPage() { return location.pathname.indexOf('/watch') === 0; }

  // Persistent settings keys
  function volKey() { return 'th_vol:' + channelId(); }
  function qualityKey() { return 'th_quality:' + channelId(); }
  function maxHeightKey() { return 'th_maxheight:' + channelId(); }
  function mutedKey() { return 'th_muted:' + channelId(); }
  
  function save() {
    try {
      localStorage.setItem(qKey(), JSON.stringify(queue));
      localStorage.setItem(qiKey(), String(qi));
      localStorage.setItem(qtsKey(), String(Date.now()));
      localStorage.setItem(cidxKey(), String(channelIdx));
      localStorage.setItem(histKey(), JSON.stringify(history));
      localStorage.setItem('th_voc', String(videosOnChannel));
      localStorage.setItem('th_cs', String(channelSince));
      localStorage.setItem('th_lra', String(lastRemoteActivity));
      // Per-channel persistent settings
      localStorage.setItem(volKey(), String(kioskVol));
      localStorage.setItem(qualityKey(), lastSetQuality || qualityForHeight(MAX_HEIGHT));
      localStorage.setItem(maxHeightKey(), String(MAX_HEIGHT));
      localStorage.setItem(mutedKey(), String(kioskMute));
    } catch (e) {}
  }

  function loadStored() {
    try {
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
      // Load per-channel persistent settings
      var savedVol = parseFloat(localStorage.getItem(volKey()) || '0.8');
      if (savedVol > 0 && savedVol <= 1) kioskVol = savedVol;
      var savedQuality = localStorage.getItem(qualityKey());
      if (savedQuality) lastSetQuality = savedQuality;
      var savedMaxHeight = parseInt(localStorage.getItem(maxHeightKey()) || '0', 10);
      if (savedMaxHeight > 0 && savedMaxHeight <= 1440) MAX_HEIGHT = savedMaxHeight;
      var savedMute = localStorage.getItem(mutedKey()) === 'true';
      if (savedMute !== undefined) kioskMute = savedMute;
      if (q && q.length && isFinite(i)) {
        queue = q; qi = ((i % q.length) + q.length) % q.length;
        rebuildSet();
        return Date.now() - ts < MAX_AGE;
      }
    } catch (e) {}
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

  // ========== ENHANCED PLAYBACK HISTORY ==========
  var PLAYBACK_HISTORY_KEY = 'tubehaus_playback_history_v1';
  var MAX_PLAYBACK_HISTORY = 500;
  
  function loadPlaybackHistory() {
    try {
      var stored = localStorage.getItem(PLAYBACK_HISTORY_KEY);
      if (stored) {
        var parsed = JSON.parse(stored);
        if (Array.isArray(parsed)) return parsed;
      }
    } catch (e) {}
    return [];
  }
  
  function savePlaybackHistory(hist) {
    try {
      localStorage.setItem(PLAYBACK_HISTORY_KEY, JSON.stringify(hist.slice(0, MAX_PLAYBACK_HISTORY)));
    } catch (e) {}
  }
  
  function recordPlaybackStart(videoId, videoTitle, videoChannel, channelIdx) {
    var hist = loadPlaybackHistory();
    var entry = {
      id: videoId,
      title: videoTitle || '',
      channel: videoChannel || '',
      channelIdx: channelIdx,
      startTime: Date.now(),
      endTime: null,
      durationWatched: 0,
      videoDuration: 0,
      completed: false,
      skipped: false,
      error: false,
      quality: lastSetQuality || 'auto',
      volume: kioskVol,
      muted: kioskMute
    };
    hist.unshift(entry);
    savePlaybackHistory(hist);
    return entry;
  }
  
  function recordPlaybackEnd(videoId, videoDuration, completed, skipped, error) {
    var hist = loadPlaybackHistory();
    var entry = hist.find(function(e) { return e.id === videoId && e.endTime === null; });
    if (entry) {
      entry.endTime = Date.now();
      entry.durationWatched = entry.endTime - entry.startTime;
      entry.videoDuration = videoDuration || 0;
      entry.completed = !!completed;
      entry.skipped = !!skipped;
      entry.error = !!error;
      savePlaybackHistory(hist);
    }
  }
  
  function recordPlaybackProgress(videoId, currentTime, videoDuration) {
    var hist = loadPlaybackHistory();
    var entry = hist.find(function(e) { return e.id === videoId && e.endTime === null; });
    if (entry) {
      entry.currentTime = currentTime;
      entry.videoDuration = videoDuration || 0;
      // Update periodically but not too often
      if (Math.random() < 0.05) savePlaybackHistory(hist); // 5% chance to save progress
    }
  }
  
  // Expose for dashboard
  window.TubeHausHistory = {
    getHistory: function() { return loadPlaybackHistory(); },
    clearHistory: function() { savePlaybackHistory([]); }
  };

  function advanceChannel() {
    channelIdx = (channelIdx + 1) % CHANNEL_IDS.length;
    qi = 0;
    videosOnChannel = 0;
    channelSince = Date.now();
    save();
  }

  // ---- Audio Enhancement: Web Audio API for normalization & smooth transitions ----
  function initAudioContext() {
    if (audioCtx) return audioCtx;
    try {
      audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      if (audioCtx.state === 'suspended') {
        audioCtx.resume().catch(function() {});
      }
      // Gain node for master volume control
      audioGainNode = audioCtx.createGain();
      audioGainNode.gain.value = kioskVol;
      // Compressor for loudness normalization (broadcast-style)
      audioCompressor = audioCtx.createDynamicsCompressor();
      audioCompressor.threshold.value = -24;   // dB
      audioCompressor.knee.value = 12;         // dB
      audioCompressor.ratio.value = 4;         // 4:1 compression
      audioCompressor.attack.value = 0.003;    // 3ms
      audioCompressor.release.value = 0.25;    // 250ms
      // Analyser for loudness metering
      audioAnalyser = audioCtx.createAnalyser();
      audioAnalyser.fftSize = 2048;
      audioAnalyser.smoothingTimeConstant = 0.8;
      // Chain: source -> gain -> compressor -> analyser -> destination
      audioGainNode.connect(audioCompressor);
      audioCompressor.connect(audioAnalyser);
      audioAnalyser.connect(audioCtx.destination);
      return audioCtx;
    } catch (e) {
      return null;
    }
  }

  // TV mode: enable spatial navigation for TV remote
  function enableTVMode() {
    if (tvModeEnabled) return;
    tvModeEnabled = true;
    try {
      // Force TV mode by adding the 'tv' class to document element
      document.documentElement.classList.add('tv');
      // Also add spatial theme class for visual consistency
      document.documentElement.classList.add('spatial');

      // Set TV mode in localStorage so TubeHaus knows
      var s = JSON.parse(localStorage.getItem('yt.settings') || '{}');
      s.tv = 'on';
      s.theme = 'dark';
      s.theater = true;
      s.miniplayer = false;
      localStorage.setItem('yt.settings', JSON.stringify(s));

      // Enable cast receiving
      s.castReceive = true;
      localStorage.setItem('yt.settings', JSON.stringify(s));

      // Dispatch TV mode enabled event for any listeners
      window.dispatchEvent(new CustomEvent('tvModeEnabled'));

      console.log('[TubeHaus] TV mode enabled - spatial navigation active');
    } catch (e) {
      console.error('[TubeHaus] Failed to enable TV mode:', e);
    }
  }

  // Disable TV mode (if needed)
  function disableTVMode() {
    if (!tvModeEnabled) return;
    tvModeEnabled = false;
    try {
      document.documentElement.classList.remove('tv');
      document.documentElement.classList.remove('spatial');

      var s = JSON.parse(localStorage.getItem('yt.settings') || '{}');
      s.tv = 'off';
      localStorage.setItem('yt.settings', JSON.stringify(s));

      window.dispatchEvent(new CustomEvent('tvModeDisabled'));
    } catch (e) {}
  }

  // TV mode spatial navigation: find focusable elements and move focus by direction
  function moveTVFocus(dir) {
    // Focusable elements: links, buttons, inputs, elements with data-tvfocus
    var FOCUSABLE_SEL = 'a[href], button:not([disabled]), input:not([type=hidden]), select, [data-tvfocus], .ytp-button';
    
    // Get the scope (stay inside modals/popups/menus)
    function getScope() {
      var modal = document.querySelector('#modal.show, #popup.show');
      if (modal) return modal;
      if (document.body.classList.contains('guide-open')) return document.querySelector('#guide');
      var playerMenu = document.querySelector('.ytp-menu.show');
      if (playerMenu) return playerMenu;
      return document;
    }
    
    // Check if element is visible
    function isVisible(el) {
      var r = el.getBoundingClientRect();
      if (r.width < 4 || r.height < 4) return false;
      var cs = getComputedStyle(el);
      return cs.visibility !== 'hidden' && cs.display !== 'none' && cs.opacity !== '0';
    }
    
    var scope = getScope();
    var candidates = Array.from(scope.querySelectorAll(FOCUSABLE_SEL)).filter(function(el) {
      if (!isVisible(el)) return false;
      // Stay inside scope
      if (scope !== document && !scope.contains(el)) return false;
      // Skip items in other modals/popups
      if (scope === document && (el.closest('#guide, #modal, #popup'))) return false;
      // Skip player buttons unless in player menu
      if (el.closest('.ytp') && scope === document && !el.closest('.ytp-menu')) return false;
      return true;
    });
    
    if (!candidates.length) return false;
    
    var cur = document.activeElement;
    if (!cur || cur === document.body || !candidates.includes(cur)) {
      // No current focus or not in candidates - focus first visible
      var first = candidates.find(function(el) {
        var r = el.getBoundingClientRect();
        return r.top >= 0 && r.bottom <= window.innerHeight;
      }) || candidates[0];
      first.focus({ preventScroll: true });
      return true;
    }
    
    var curRect = cur.getBoundingClientRect();
    var curMid = { x: curRect.left + curRect.width / 2, y: curRect.top + curRect.height / 2 };
    
    var best = null;
    var bestScore = Infinity;
    
    for (var i = 0; i < candidates.length; i++) {
      var el = candidates[i];
      if (el === cur) continue;
      
      var r = el.getBoundingClientRect();
      var mid = { x: r.left + r.width / 2, y: r.top + r.height / 2 };
      var along, across;
      
      if (dir === 'right') {
        if (r.left < curRect.right - 8) continue;
        along = r.left - curRect.right;
        across = Math.abs(mid.y - curMid.y);
      } else if (dir === 'left') {
        if (r.right > curRect.left + 8) continue;
        along = curRect.left - r.right;
        across = Math.abs(mid.y - curMid.y);
      } else if (dir === 'down') {
        if (r.top < curRect.bottom - 8) continue;
        along = r.top - curRect.bottom;
        across = Math.abs(mid.x - curMid.x);
      } else { // up
        if (r.bottom > curRect.top + 8) continue;
        along = curRect.top - r.bottom;
        across = Math.abs(mid.x - curMid.x);
      }
      
      // Strongly prefer items in same row/column
      var score = Math.max(0, along) + across * (dir === 'left' || dir === 'right' ? 3 : 1.2);
      
      if (score < bestScore) {
        bestScore = score;
        best = el;
      }
    }
    
    if (!best) return false;
    
    best.focus({ preventScroll: true });
    var r = best.getBoundingClientRect();
    // Scroll to middle (avoid header covering)
    if (r.top < 80 || r.bottom > window.innerHeight - 40) {
      best.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'smooth' });
    }
    return true;
  }

  // TV mode back navigation
  function navigateTVBack() {
    // Close top layer first
    var modal = document.querySelector('#modal.show');
    if (modal) {
      modal.className = '';
      modal.innerHTML = '';
      return;
    }
    
    var popup = document.querySelector('#popup.show');
    if (popup) {
      var closeBtn = popup.querySelector('[data-a="close"]') || popup.querySelector('.close');
      if (closeBtn) closeBtn.click();
      return;
    }
    
    var playerMenu = document.querySelector('.ytp-menu.show');
    if (playerMenu) {
      var closeBtn = playerMenu.querySelector('[data-a="close"]');
      if (closeBtn) closeBtn.click();
      var focusTarget = document.querySelector('.b-set') || document.querySelector('.ytp');
      if (focusTarget) focusTarget.focus();
      return;
    }
    
    // If in player control bar, exit to video
    var bar = document.querySelector('.ytp-bar');
    if (bar && bar.contains(document.activeElement)) {
      var playerRoot = document.querySelector('.ytp');
      if (playerRoot) {
        playerRoot.focus();
        // Trigger auto-hide
        var evt = new Event('mousemove');
        document.dispatchEvent(evt);
      }
      return;
    }
    
    // If guide open, close it
    if (document.body.classList.contains('guide-open')) {
      document.body.classList.remove('guide-open');
      return;
    }
    
    // If fullscreen, exit
    if (document.fullscreenElement) {
      document.exitFullscreen();
      return;
    }
    
    // Go back in history
    if (history.state && history.state.k && history.state.k !== 'first') {
      history.back();
      return;
    }
    
    // Nothing left - could trigger app exit
    console.log('[TubeHaus TV] No more navigation history');
  }

  function attachAudioContext(v) {
    if (!v || audioSource) return;
    var ctx = initAudioContext();
    if (!ctx) return;
    try {
      // Disconnect any existing source
      if (audioSource) {
        try { audioSource.disconnect(); } catch (e) {}
      }
      audioSource = ctx.createMediaElementSource(v);
      audioSource.connect(audioGainNode);
      // Restore per-video volume if known
      var vid = curVideoId();
      if (vid && perVideoVolumes[vid] !== undefined) {
        setVideoVolume(vid, perVideoVolumes[vid], false);
      }
    } catch (e) {
      // MediaElementSource can only be created once per element
      audioSource = null;
    }
  }

  function detachAudioContext() {
    if (audioSource) {
      try { audioSource.disconnect(); } catch (e) {}
      audioSource = null;
    }
  }

  function setMasterVolume(vol, smooth) {
    if (!audioGainNode) return;
    kioskVol = Math.max(0, Math.min(1, vol));
    var target = kioskMute ? 0 : kioskVol;
    if (smooth && audioCtx) {
      var now = audioCtx.currentTime;
      audioGainNode.gain.cancelScheduledValues(now);
      audioGainNode.gain.setValueAtTime(audioGainNode.gain.value, now);
      audioGainNode.gain.linearRampToValueAtTime(target, now + 0.3);
    } else {
      audioGainNode.gain.value = target;
    }
    // Persist volume setting
    save();
  }

  function setVideoVolume(videoId, vol, saveToStorage) {
    if (saveToStorage !== false) perVideoVolumes[videoId] = vol;
    if (!audioGainNode) return;
    var target = kioskMute ? 0 : Math.max(0, Math.min(1, vol));
    if (audioCtx) {
      var now = audioCtx.currentTime;
      audioGainNode.gain.cancelScheduledValues(now);
      audioGainNode.gain.setValueAtTime(audioGainNode.gain.value, now);
      audioGainNode.gain.linearRampToValueAtTime(target, now + 0.2);
    } else {
      audioGainNode.gain.value = target;
    }
  }

  function fadeVolume(from, to, durationMs, callback) {
    if (!audioGainNode || !audioCtx) { if (callback) callback(); return; }
    var now = audioCtx.currentTime;
    var dur = durationMs / 1000;
    audioGainNode.gain.cancelScheduledValues(now);
    audioGainNode.gain.setValueAtTime(from, now);
    audioGainNode.gain.linearRampToValueAtTime(to, now + dur);
    if (callback) {
      setTimeout(callback, durationMs + 50);
    }
  }

  function measureLoudness() {
    if (!audioAnalyser) return -60;
    var data = new Uint8Array(audioAnalyser.frequencyBinCount);
    audioAnalyser.getByteFrequencyData(data);
    // Approximate RMS from frequency bins
    var sum = 0;
    for (var i = 0; i < data.length; i++) sum += data[i] * data[i];
    var rms = Math.sqrt(sum / data.length) / 255;
    return rms > 0 ? 20 * Math.log10(rms) : -60;
  }

  function autoNormalizeLoudness() {
    // Called periodically to adjust gain toward target loudness
    if (!audioAnalyser || !audioGainNode) return;
    var loudness = measureLoudness();
    var diff = targetLoudness - loudness;
    if (Math.abs(diff) > 2) {
      var adjust = Math.max(-0.1, Math.min(0.1, diff * 0.05));
      var newGain = Math.max(0.1, Math.min(1, audioGainNode.gain.value + adjust));
      // Smooth adjustment
      if (audioCtx) {
        var now = audioCtx.currentTime;
        audioGainNode.gain.cancelScheduledValues(now);
        audioGainNode.gain.setValueAtTime(audioGainNode.gain.value, now);
        audioGainNode.gain.linearRampToValueAtTime(newGain, now + 2.0);
      }
    }
  }

  function shouldRotateChannel() {
    if (CHANNEL_ROTATE_VIDEOS > 0 && videosOnChannel >= CHANNEL_ROTATE_VIDEOS) return true;
    if (CHANNEL_ROTATE_MINUTES > 0 && Date.now() - channelSince > CHANNEL_ROTATE_MINUTES * 60000) return true;
    return false;
  }

  function fetchQueue(cb) {
    function views(v) { try { return parseInt(v.viewCount || 0, 10) || 0; } catch (e) { return 0; } }
    var all = [], pages = 0, MAX_PAGES = 100, fetchTries = 0;
    var playlistVideos = [];
    var playlistsFetched = 0;
    var playlistsTotal = 0;
    var channelsFetched = 0;
    var channelsTotal = CHANNEL_IDS.length;

    function fetchPlaylistVideos(playlistId, cb) {
      var plPages = 0, plFetchTries = 0, plAll = [];
      function plPage(url, retry) {
        fetch(url, { cache: 'no-cache' })
          .then(function (r) {
            if (r.status === 429) {
              setTimeout(function () { plPage(url, true); }, 3000);
              return;
            }
            if (!r.ok) {
              if (!retry && plFetchTries < 3) { plFetchTries++; setTimeout(function () { plPage(url, true); }, 2000); return; }
              plFinish();
              return;
            }
            return r.json();
          })
          .then(function (d) {
            if (!d) return;
            var vids = (d && d.videos) || [];
            vids = vids.filter(function (v) { return v && v.videoId; });
            plAll = plAll.concat(vids);
            plPages++;
            var cont = d && d.continuation;
            if (cont && plPages < 50) {
              setTimeout(function () { plPage('/api/v1/playlists/' + playlistId + '?continuation=' + encodeURIComponent(cont)); }, 400);
            } else {
              plFinish();
            }
          })
          .catch(function () {
            if (!retry && plFetchTries < 3) { plFetchTries++; setTimeout(function () { plPage(url, true); }, 2000); return; }
            plFinish();
          });
      }
      function plFinish() {
        playlistVideos = playlistVideos.concat(plAll);
        playlistsFetched++;
        if (playlistsFetched >= playlistsTotal) {
          combineAndFinish();
        }
        cb && cb();
      }
      plPage('/api/v1/playlists/' + playlistId);
    }

    function fetchPlaylists() {
      var plPromises = [];
      for (var ci = 0; ci < CHANNEL_IDS.length; ci++) {
        var chUrl = '/api/v1/channels/' + CHANNEL_IDS[ci] + '/playlists';
        plPromises.push(
          fetch(chUrl, { cache: 'no-cache' })
            .then(function (r) {
              if (!r.ok) return { playlists: [] };
              return r.json();
            })
            .then(function (d) {
              if (!d) return { playlists: [] };
              var playlists = (d && d.playlists) || [];
              playlistsTotal += playlists.length;
              for (var i = 0; i < playlists.length; i++) {
                var pid = playlists[i].playlistId || playlists[i].id;
                if (pid) fetchPlaylistVideos(pid);
              }
            })
            .catch(function () {})
        );
      }
      Promise.all(plPromises).then(function () {
        if (playlistsTotal === 0) combineAndFinish();
      });
    }

    function fetchChannelVideos(channelId) {
      var chPages = 0, chFetchTries = 0, chAll = [];
      function chPage(url, retry) {
        fetch(url, { cache: 'no-cache' })
          .then(function (r) {
            if (r.status === 429) {
              setTimeout(function () { chPage(url, true); }, 3000);
              return;
            }
            if (!r.ok) {
              if (!retry && chFetchTries < 3) { chFetchTries++; setTimeout(function () { chPage(url, true); }, 2000); return; }
              chFinish();
              return;
            }
            return r.json();
          })
          .then(function (d) {
            if (!d) return;
            var vids = (d && (d.videos || d.latestVideos)) || [];
            vids = vids.filter(function (v) { return v && v.videoId; });
            chAll = chAll.concat(vids);
            chPages++;
            var cont = d && d.continuation;
            if (cont && chPages < MAX_PAGES) {
              setTimeout(function () { chPage('/api/v1/channels/' + channelId + '/videos?continuation=' + encodeURIComponent(cont)); }, 400);
            } else {
              chFinish();
            }
          })
          .catch(function () {
            if (!retry && chFetchTries < 3) { chFetchTries++; setTimeout(function () { chPage(url, true); }, 2000); return; }
            chFinish();
          });
      }
      function chFinish() {
        all = all.concat(chAll);
        channelsFetched++;
        if (channelsFetched >= channelsTotal) {
          fetchPlaylists();
        }
      }
      chPage('/api/v1/channels/' + channelId + '/videos');
    }

    function combineAndFinish() {
      var combined = all.concat(playlistVideos);
      combined = combined.filter(function (v) { return v && v.videoId; });
      var seen = {};
      combined = combined.filter(function (v) {
        if (seen[v.videoId]) return false;
        seen[v.videoId] = true;
        return true;
      });
      combined.sort(function (a, b) { return views(b) - views(a); });
      // Shuffle the queue so first song is random each boot
      for (var i = combined.length - 1; i > 0; i--) {
        var j = Math.floor(Math.random() * (i + 1));
        var tmp = combined[i];
        combined[i] = combined[j];
        combined[j] = tmp;
      }
      if (combined.length) {
        queue = combined.map(function (v) { return { id: v.videoId, views: views(v) }; });
        qi = Math.floor(Math.random() * queue.length);
        rebuildSet();
        save();
      }
      cb && cb();
    }

    // Fetch videos from all channels in parallel
    for (var ci = 0; ci < CHANNEL_IDS.length; ci++) {
      fetchChannelVideos(CHANNEL_IDS[ci]);
    }
  }

  function nav(href) {
    location.replace(href);
  }

  function goIndex(i) {
    if (!queue.length) return;
    var oldQi = qi;
    qi = ((i % queue.length) + queue.length) % queue.length;
    save();
    
    // Record playback start for history
    var currentVideo = queue[qi];
    if (currentVideo) {
      recordPlaybackStart(currentVideo.id, currentVideo.title, currentVideo.channel, channelIdx);
    }
    
    // Smooth transition: fade out current, navigate, fade in new
    if (oldQi !== qi && !isTransitioning) {
      isTransitioning = true;
      var v = getVideoEl();
      if (v && !v.paused && !v.ended) {
        // Fade out current audio
        fadeVolume(kioskVol, 0, 300, function() {
          detachAudioContext(); // Will reattach on new video
          prefetchNext();
          switchInputToPi();
          nav('/watch?v=' + queue[qi].id);
          // Fade in will happen when new video loads via enforceAudio
        });
        return;
      }
    }
    
    prefetchNext();
    switchInputToPi();
    nav('/watch?v=' + queue[qi].id);
    isTransitioning = false;
  }

  function switchInputToPi() {
    try {
      // Use sendBeacon so the CEC input-switch request survives page navigation
      var body = JSON.stringify({});
      if (navigator.sendBeacon) {
        navigator.sendBeacon('http://localhost:8765/input/switch', body);
      } else {
        fetch('http://localhost:8765/input/switch', { method: 'POST', cache: 'no-store', body: body }).catch(function () {});
      }
    } catch (e) {}
  }

  function goNextChannel() {
    advanceChannel();
    if (!queue.length) {
      if (loadStored()) { check(); return; }
      fetchQueue(function () { setTimeout(check, 5000); });
      return;
    }
    goIndex(0);
  }

  var prefetchedId = null;
  var nearEndPreloaded = false;
  function prefetchNext() {
    try {
      // Clean up old prefetch/preconnect links to prevent DOM bloat
      var oldLinks = document.querySelectorAll('link.th-prefetch');
      for (var i = 0; i < oldLinks.length; i++) {
        if (oldLinks[i] && oldLinks[i].parentNode) oldLinks[i].parentNode.removeChild(oldLinks[i]);
      }
      var ni = (qi + 1) % queue.length;
      var nid = queue[ni] && queue[ni].id;
      if (!nid || nid === prefetchedId) return;
      prefetchedId = nid;
      // Warm up DNS + TLS to the next video's origin
      var preconnect = document.createElement('link');
      preconnect.rel = 'preconnect';
      preconnect.className = 'th-prefetch';
      preconnect.href = window.location.origin;
      (document.head || document.documentElement).appendChild(preconnect);
      // Prefetch the next video's watch page
      var l = document.createElement('link');
      l.rel = 'prefetch';
      l.className = 'th-prefetch';
      l.href = '/watch?v=' + nid;
      l.as = 'document';
      (document.head || document.documentElement).appendChild(l);
    } catch (e) {}
  }

  function enforceAudio(v) {
    if (!v) return;
    // Attach Web Audio context for normalization
    attachAudioContext(v);
    // Sync mute state
    if (v.muted !== kioskMute && lastEnforcedMute !== kioskMute) {
      v.muted = kioskMute;
      lastEnforcedMute = kioskMute;
    }
    // Volume is now controlled via Web Audio gain node
    // Keep video element volume at 1.0 for maximum dynamic range
    if (v.volume !== 1.0) {
      v.volume = 1.0;
    }
    lastEnforcedVol = 1.0;
    // Periodic loudness normalization
    autoNormalizeLoudness();
    
    // Fade in new video if transitioning
    if (isTransitioning && audioGainNode && audioCtx) {
      isTransitioning = false;
      var now = audioCtx.currentTime;
      audioGainNode.gain.cancelScheduledValues(now);
      audioGainNode.gain.setValueAtTime(0, now);
      audioGainNode.gain.linearRampToValueAtTime(kioskMute ? 0 : kioskVol, now + 0.3);
    }
  }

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
      startedAt: nowPlaying.startedAt,
      currentTime: cur,
      duration: dur,
      paused: v ? v.paused : true,
      muted: kioskMute,
      volume: Math.round(kioskVol * 100),
      readyState: rs
    };
  }

  function noteRemoteActivity() {
    lastRemoteActivity = Date.now();
    save();
  }

  function pollBridge() {
    try {
      fetch('http://localhost:8765/action/pop', { cache: 'no-store' })
        .then(function (r) { return r.ok ? r.json() : {}; })
        .then(function (d) {
          if (!bridgeUp) {
            bridgeUp = true;
            showOSD('CEC bridge', 'back online');
          }
          var nv = (typeof d.vol === 'number') ? Math.max(0, Math.min(1, d.vol / 100)) : kioskVol;
          var nm = !!d.mute;
          // Don't let a freshly-restarted bridge (vol=0 from state file) mute
          // a currently-playing video. Trust the video element's volume as
          // source of truth; syncVolumeToCEC() will correct the bridge from yt.settings.
          var v = findVideo();
          if (nv === 0 && v && v.volume > 0 && !v.muted && !kioskMute) {
            nv = kioskVol; // ignore bridge vol=0 when audio is playing
          }
          if (nv !== kioskVol || nm !== kioskMute) {
            kioskVol = nv;
            kioskMute = nm;
            showOSD(kioskMute ? 'Muted' : 'Volume', Math.round(kioskVol * 100) + '%');
            syncVolumeToSettings(nv, nm);
          }
          // Consume the popped action (next/prev/play_pause/nav keys from CEC remote)
          var ac = d.action;
          if (ac) {
            noteRemoteActivity();
            if (ac === "next") { advance(); }
            else if (ac === "prev") { goIndex(qi - 1); }
            else if (ac === "play_pause") { togglePlayPause(); }
            else if (ac === "up") { if (browseMode) { /* up handled by keyboard */ } else { dispatchKey("ArrowUp"); } }
            else if (ac === "down") { if (browseMode) { /* down handled by keyboard */ } else { dispatchKey("ArrowDown"); } }
            else if (ac === "left") { if (browseMode) { fetchBrowseResults('popular'); } else { seek(-5); } }
            else if (ac === "right") { if (browseMode) { fetchBrowseResults('trending'); } else { seek(10); } }
            else if (ac === "select") { if (browseMode) { playBrowseSelection(); } else { dispatchKey("Enter"); } }
            else if (ac === "back") { if (browseMode) { exitBrowseMode(); } else { dispatchKey("Escape"); } }
            else if (ac === "home") { nav("/"); }
            else if (ac === "info") { toggleOverlay(); }
            else if (ac === "quality" && d.quality) { setMaxHeightForQuality(d.quality); }
            else if (ac === "prefer60fps" && d.enabled !== undefined) { setPrefer60fps(d.enabled); }
            else if (ac === "sleepTimer" && d.mode) { handleSleepTimer(d.mode, d.value); }
            else if (ac === "crossfade" && d.duration !== undefined) { setCrossfadeDuration(d.duration); }
            else if (ac === "lufs" && d.target !== undefined) { setLufsTarget(d.target); }
            else if (ac === "sponsorBlock" && d.enabled !== undefined) { setSponsorBlockEnabled(d.enabled); }
            else if (ac === "sponsorBlockCategories" && d.categories) { setSponsorBlockCategories(d.categories); }
          }
        })
        .catch(function () {
          if (bridgeUp) {
            bridgeUp = false;
            bridgeDownSince = Date.now();
            showOSD('CEC bridge', 'offline — volume keys disabled');
          }
        });
    } catch (e) {}
  }

  function dispatchKey(key) {
    try {
      var ev = new KeyboardEvent("keydown", {
        key: key,
        code: key,
        bubbles: true,
        cancelable: true,
        view: window
      });
      document.dispatchEvent(ev);
      // Also send keyup so some UI elements register the full press
      var ev2 = new KeyboardEvent("keyup", {
        key: key,
        code: key,
        bubbles: true,
        cancelable: true,
        view: window
      });
      document.dispatchEvent(ev2);
    } catch (e) {}
  }

  function syncVolumeToSettings(vol, muted) {
    try {
      var s = JSON.parse(localStorage.getItem('yt.settings') || '{}');
      s.volume = vol;
      s.muted = muted;
      localStorage.setItem('yt.settings', JSON.stringify(s));
    } catch (e) {}
  }

  function syncVolumeToCEC() {
    try {
      var s = JSON.parse(localStorage.getItem('yt.settings') || '{}');
      var nv = typeof s.volume === 'number' ? Math.max(0, Math.min(1, s.volume)) : kioskVol;
      var nm = !!s.muted;
      // Don't let the extension mute a playing video when volume > 0.
      // Matches cec_volume.py logic: vol > 0 forces mute = false.
      if (nv > 0) nm = false;
      if (Math.abs(nv - kioskVol) > 0.02 || nm !== kioskMute) {
        fetch('http://localhost:8765/volume/set', {
          method: 'POST',
          cache: 'no-store',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ vol: Math.round(nv * 100), mute: nm })
        }).catch(function () {});
      }
    } catch (e) {}
  }

  function syncNowPlayingToCEC() {
    try {
      var np = getNowPlaying();
      if (!np) return;
      var payload = JSON.stringify({
        id: np.id,
        title: np.title,
        channel: np.channel,
        startedAt: np.startedAt,
        currentTime: np.currentTime,
        duration: np.duration,
        paused: np.paused,
        muted: np.muted,
        volume: np.volume,
        readyState: np.readyState,
        // Include next 5 videos for queue preview
        queue: queue.slice(0, 5).map(function(v) { return v.id; })
      });
      if (payload === lastNowPlayingSync) return;
      lastNowPlayingSync = payload;
      fetch('http://localhost:8765/now-playing', {
        method: 'POST',
        cache: 'no-store',
        headers: { 'Content-Type': 'application/json' },
        body: payload
      }).catch(function () {});
    } catch (e) {}
  }

  function applySettings() {
    try {
      var s = JSON.parse(localStorage.getItem('yt.settings') || '{}');
      s.autoplay = false;
      s.autoplayNext = false;
      s.calm = true;
      s.miniplayer = false;
      s.quality = qualityForHeight(MAX_HEIGHT);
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
      // Force H.264 only for hardware decode on Pi
      s.forceH264 = true;
      localStorage.setItem('yt.settings', JSON.stringify(s));
    } catch (e) {}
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
      'html,body{background:#000!important;overflow:hidden!important}' +
      '#th-qr-btn{position:fixed;bottom:20px;right:20px;z-index:2147483646;width:56px;height:56px;' +
      'border-radius:28px;background:rgba(15,23,42,0.9);color:#fff;border:none;' +
      'display:flex;align-items:center;justify-content:center;cursor:pointer;' +
      'box-shadow:0 4px 20px rgba(0,0,0,0.4);transition:transform 0.2s,background 0.2s;' +
      'font-size:24px;line-height:1}' +
      '#th-qr-btn:hover{transform:scale(1.1);background:rgba(168,85,247,0.3)}' +
      '#th-qr-btn:focus{outline:2px solid #a855f7;outline-offset:2px}' +
      '#th-nowplaying{position:fixed;bottom:0;left:0;right:0;z-index:2147483645;' +
      'background:linear-gradient(180deg, transparent 0%, rgba(15,23,42,0.98) 40%, rgba(15,23,42,0.98) 100%);' +
      'padding:16px 24px 20px;pointer-events:none;font:14px system-ui,sans-serif;color:#e2e8f0;display:flex;flex-direction:column;align-items:center}' +
      '#th-nowplaying .np-row{display:flex;align-items:center;gap:16px;max-width:1200px;width:100%;margin-bottom:8px}' +
      '#th-nowplaying .np-qr{width:140px;height:140px;flex-shrink:0;background:#fff;padding:8px;border-radius:12px;box-shadow:0 8px 32px rgba(0,0,0,0.4)}' +
      '#th-nowplaying .np-info{flex:1;min-width:0;display:flex;flex-direction:column}' +
      '#th-nowplaying .np-title{font-weight:600;font-size:1.1rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:#fff}' +
      '#th-nowplaying .np-channel{font-size:0.9rem;color:#94a3b8;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:2px}' +
      '#th-nowplaying .np-progress{height:6px;background:rgba(255,255,255,0.15);border-radius:3px;margin-top:10px;overflow:hidden;flex:1}' +
      '#th-nowplaying .np-bar{height:100%;background:linear-gradient(90deg,#a855f7,#7c3aed);border-radius:3px;transition:width 0.5s linear}' +
      '#th-nowplaying .np-time{display:flex;justify-content:space-between;font-size:0.75rem;color:#64748b;margin-top:4px}' +
      '#th-nowplaying .np-controls{display:flex;gap:10px;justify-content:center;margin-top:12px;flex-wrap:wrap}' +
      '#th-nowplaying .np-btn{width:40px;height:40px;border-radius:50%;background:rgba(255,255,255,0.12);border:1px solid rgba(255,255,255,0.15);color:#fff;display:flex;align-items:center;justify-content:center;cursor:pointer;pointer-events:auto;transition:background 0.2s}' +
      '#th-nowplaying .np-btn:hover{background:rgba(168,85,247,0.3)}' +
      '#th-nowplaying .np-btn.play{background:#a855f7}' +
      '#th-nowplaying .np-btn svg{width:18px;height:18px}';
    (document.head || document.documentElement).appendChild(st);

    // Add persistent QR code button
    if (!document.getElementById('th-qr-btn')) {
      var btn = document.createElement('button');
      btn.id = 'th-qr-btn';
      btn.setAttribute('aria-label', 'Open control dashboard QR code');
      btn.innerHTML = '📱';
      btn.onclick = toggleOverlay;
      (document.body || document.documentElement).appendChild(btn);
    }

    // Add persistent now-playing + QR display
    if (!document.getElementById('th-nowplaying')) {
      var np = document.createElement('div');
      np.id = 'th-nowplaying';
      np.innerHTML =
        '<div class="np-row">' +
        '  <div class="np-qr" id="np-qr"></div>' +
        '  <div class="np-info">' +
        '    <div class="np-title" id="np-title">TubeHaus Kiosk</div>' +
        '    <div class="np-channel" id="np-channel">Loading...</div>' +
        '    <div class="np-progress"><div class="np-bar" id="np-bar" style="width:0%"></div></div>' +
        '    <div class="np-time"><span id="np-cur">0:00</span><span id="np-dur">0:00</span></div>' +
        '    <div class="np-visualizer-container" style="margin-top:8px;display:flex;align-items:center;gap:8px;justify-content:center">' +
        '      <select id="np-visualizer-mode" class="quality-select" style="min-width:140px;font-size:0.7rem;padding:4px 8px">' +
        '        <option value="bars">Bars</option>' +
        '        <option value="waveform">Waveform</option>' +
        '        <option value="circular">Circular</option>' +
        '        <option value="off">Off</option>' +
        '      </select>' +
        '      <canvas id="np-visualizer" width="400" height="60" style="max-width:100%;height:auto;border-radius:4px;background:rgba(0,0,0,0.3)"></canvas>' +
        '    </div>' +
        '    <div class="np-quality-stats" id="np-quality-stats" style="display:flex;gap:8px;font-size:0.65rem;margin-top:4px;align-items:center;justify-content:center"></div>' +
        '  </div>' +
        '</div>' +
        '<div class="np-controls">' +
        '  <button class="np-btn" id="np-prev" aria-label="Previous"><svg viewBox="0 0 24 24"><path fill="currentColor" d="M6 6h2v12H6zm3.5-6l8.5 6-8.5 6V0z"/></svg></button>' +
        '  <button class="np-btn play" id="np-play" aria-label="Play/Pause"><svg id="np-play-icon" viewBox="0 0 24 24"><path fill="currentColor" d="M8 5v14l11-7z"/></svg></button>' +
        '  <button class="np-btn" id="np-next" aria-label="Next"><svg viewBox="0 0 24 24"><path fill="currentColor" d="M6 18l8.5-6-8.5-6v12zm9.5-12h2v12h-2z"/></svg></button>' +
        '  <button class="np-btn" id="np-mute" aria-label="Mute"><svg viewBox="0 0 24 24"><path fill="currentColor" d="M3 9v6h4l5 5V4L7 9H3zm13.5 3c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02z"/></svg></button>' +
        '</div>';
      (document.body || document.documentElement).appendChild(np);

      // Wire up controls
      document.getElementById('np-prev').onclick = function() { window.dispatchEvent(new KeyboardEvent("keydown",{key:"p"})); };
      document.getElementById('np-play').onclick = function() { window.dispatchEvent(new KeyboardEvent("keydown",{key:"k"})); };
      document.getElementById('np-next').onclick = function() { window.dispatchEvent(new KeyboardEvent("keydown",{key:"n"})); };
      document.getElementById('np-mute').onclick = function() { window.dispatchEvent(new KeyboardEvent("keydown",{key:"m"})); };
      
      // Visualizer mode selector
      var visualizerModeSelect = document.getElementById('np-visualizer-mode');
      if (visualizerModeSelect) {
        var savedMode = localStorage.getItem('tubehaus_visualizer_mode') || 'bars';
        visualizerModeSelect.value = savedMode;
        visualizerModeSelect.onchange = function() {
          localStorage.setItem('tubehaus_visualizer_mode', this.value);
        };
      }
    }
  }

  function qualityForHeight(h) {
    if (h <= 360) return 'small';
    if (h <= 480) return 'medium';
    if (h <= 720) return 'hd720';
    if (h <= 1080) return 'hd1080';
    return 'hd1440';
  }

  // Map quality string to max height and apply
  function setMaxHeightForQuality(quality) {
    var heightMap = {
      'auto': 1440,   // no cap, let adaptive handle it
      'hd1440': 1440,
      'hd1080': 1080,
      'hd720': 720,
      'medium': 480,
      'small': 360
    };
    var h = heightMap[quality];
    if (!h) return;
    
    if (quality === 'auto') {
      // Re-enable adaptive quality
      MAX_HEIGHT = 1440;
      qualityChangePending = true; // force re-evaluation
      showOSD('Quality', 'Auto (adaptive)');
    } else {
      // Cap at selected quality
      MAX_HEIGHT = h;
      qualityChangePending = true;
      showOSD('Quality', 'Locked: ' + quality.toUpperCase());
    }
    
    // Persist
    save();
    
    // Apply immediately
    setQuality();
  }

  // 60fps preference toggle
  var prefer60fps = false;
  function setPrefer60fps(enabled) {
    prefer60fps = !!enabled;
    try {
      var s = JSON.parse(localStorage.getItem('yt.settings') || '{}');
      s.prefer60fps = prefer60fps;
      localStorage.setItem('yt.settings', JSON.stringify(s));
    } catch (e) {}
    
    showOSD('60fps', prefer60fps ? 'Preferred' : 'Off');
    
    // Force quality re-evaluation to pick 60fps formats
    qualityChangePending = true;
    setQuality();
  }
  
  // Sleep timer
  var sleepTimer = { mode: 'off', value: 0, videoCount: 0, startTime: 0 };
  function handleSleepTimer(mode, value) {
    if (mode === 'off') {
      sleepTimer = { mode: 'off', value: 0, videoCount: 0, startTime: 0 };
      showOSD('Sleep Timer', 'Cancelled');
      return;
    }
    
    sleepTimer = {
      mode: mode,
      value: parseInt(value) || 1,
      videoCount: 0,
      startTime: Date.now()
    };
    
    if (mode === 'minutes') {
      showOSD('Sleep Timer', 'Stops in ' + sleepTimer.value + ' minutes');
    } else if (mode === 'videos') {
      showOSD('Sleep Timer', 'Stops after ' + sleepTimer.value + ' videos');
    }
  }
  
  function checkSleepTimer() {
    if (sleepTimer.mode === 'off') return;
    
    if (sleepTimer.mode === 'minutes') {
      var elapsed = Math.floor((Date.now() - sleepTimer.startTime) / 60000);
      if (elapsed >= sleepTimer.value) {
        showOSD('Sleep Timer', 'Time reached - stopping');
        sleepTimer.mode = 'off';
        togglePlayPause(); // Pause playback
        return;
      }
    } else if (sleepTimer.mode === 'videos') {
      // Video count is incremented in check() when a new video starts
      if (sleepTimer.videoCount >= sleepTimer.value) {
        showOSD('Sleep Timer', 'Video count reached - stopping');
        sleepTimer.mode = 'off';
        togglePlayPause(); // Pause playback
        return;
      }
    }
  }
  
  // Crossfade duration (0-5 seconds)
  var crossfadeDuration = 3.0; // default 3 seconds
  function setCrossfadeDuration(duration) {
    crossfadeDuration = Math.max(0, Math.min(5, parseFloat(duration) || 3.0));
    try {
      var s = JSON.parse(localStorage.getItem('yt.settings') || '{}');
      s.crossfadeDuration = crossfadeDuration;
      localStorage.setItem('yt.settings', JSON.stringify(s));
    } catch (e) {}
    
    showOSD('Crossfade', crossfadeDuration.toFixed(1) + 's');
    
    // Update the audio compressor attack/release for smoother transitions
    if (audioCompressor) {
      audioCompressor.attack.value = Math.max(0.001, crossfadeDuration / 1000);
      audioCompressor.release.value = Math.max(0.05, crossfadeDuration / 50);
    }
  }
  
  // LUFS normalization target (-20 to -14)
  var lufsTarget = -16; // default -16 LUFS
  function setLufsTarget(target) {
    lufsTarget = Math.max(-20, Math.min(-14, parseInt(target) || -16));
    try {
      var s = JSON.parse(localStorage.getItem('yt.settings') || '{}');
      s.lufsTarget = lufsTarget;
      localStorage.setItem('yt.settings', JSON.stringify(s));
    } catch (e) {}
    
    showOSD('LUFS Target', lufsTarget + ' LUFS');
    
    // Update compressor threshold based on LUFS target
    if (audioCompressor) {
      // Adjust threshold to achieve target LUFS
      // -16 LUFS ≈ -16 dBFS threshold for typical content
      audioCompressor.threshold.value = lufsTarget;
    }
  }
  
  // SponsorBlock settings
  function setSponsorBlockEnabled(enabled) {
    sponsorBlockEnabled = !!enabled;
    saveSponsorBlockSetting();
    showOSD('SponsorBlock', enabled ? 'Enabled' : 'Disabled');
  }
  
  function setSponsorBlockCategories(categories) {
    sponsorBlockCategories = categories.slice();
    // Update cache to re-fetch with new categories
    sponsorBlockCache = {};
    showOSD('SponsorBlock', 'Categories updated');
  }
  
  // Bandwidth estimation for smarter quality selection
  var bandwidthHistory = [];
  var lastSegmentTime = 0;
  var lastSegmentSize = 0;
  var estimatedBandwidth = 0; // bits per second
  
  function estimateBandwidth() {
    try {
      var v = getVideoEl();
      if (!v || !v.buffered || v.buffered.length === 0) return estimatedBandwidth;
      
      // Use webkit API if available to get segment info
      // Fallback: estimate from buffered growth rate
      var bufferedEnd = v.buffered.end(v.buffered.length - 1);
      var bufferedStart = v.buffered.start(0);
      var bufferedDuration = bufferedEnd - bufferedStart;
      
      if (bufferedDuration > 10) {
        // Rough estimate: assume average bitrate based on quality
        var qualityBitrates = {
          'hd1440': 15000000,  // 15 Mbps
          'hd1080': 8000000,   // 8 Mbps
          'hd720': 4000000,    // 4 Mbps
          'medium': 1500000,   // 1.5 Mbps
          'small': 800000      // 0.8 Mbps
        };
        var q = qualityForHeight(MAX_HEIGHT);
        estimatedBandwidth = qualityBitrates[q] || 4000000;
      }
      
      // Try to get more accurate estimate from video element if available
      if (v.getVideoPlaybackQuality) {
        var q = v.getVideoPlaybackQuality();
        // Not directly available, but we can track over time
      }
      
      return estimatedBandwidth;
    } catch (e) {
      return estimatedBandwidth;
    }
  }
  
  function getQualityForBandwidth(bw) {
    if (bw >= 12000000) return 'hd1440';   // 12+ Mbps
    if (bw >= 6000000) return 'hd1080';    // 6+ Mbps
    if (bw >= 3000000) return 'hd720';     // 3+ Mbps
    if (bw >= 1500000) return 'medium';    // 1.5+ Mbps
    return 'small';                         // < 1.5 Mbps
  }
  
  // Adaptive quality selection based on buffer health and hardware capabilities
  function setQuality() {
    try {
      var now = Date.now();
      if (now - lastQualityCheck < 30000) return; // throttle
      lastQualityCheck = now;
      
      var v = getVideoEl();
      var q = qualityForHeight(MAX_HEIGHT);
      
      // Bandwidth-based quality selection
      var bw = estimateBandwidth();
      var bwQuality = getQualityForBandwidth(bw);
      var qualities = ['hd1440', 'hd1080', 'hd720', 'medium', 'small'];
      var qIdx = qualities.indexOf(q);
      var bwIdx = qualities.indexOf(bwQuality);
      
      // Use the more conservative (lower) quality
      if (bwIdx > qIdx) {
        q = qualities[bwIdx];
      }
      
      // Downgrade quality if buffer health is consistently poor
      if (v && v.buffered && v.buffered.length > 0) {
        var bufferedAhead = v.buffered.end(v.buffered.length - 1) - v.currentTime;
        if (bufferedAhead < 5 && q !== 'small' && q !== 'medium') {
          // Step down one quality level
          var idx = qualities.indexOf(q);
          if (idx >= 0 && idx < qualities.length - 1) {
            q = qualities[idx + 1];
            showOSD('Quality', 'Auto: ' + q.toUpperCase() + ' (buffer low)');
          }
        } else if (bufferedAhead > 30 && bwIdx < qIdx) {
          // Buffer is healthy and bandwidth allows higher quality
          var idx = qualities.indexOf(q);
          if (idx > 0) {
            q = qualities[idx - 1];
            showOSD('Quality', 'Auto: ' + q.toUpperCase() + ' (buffer ok)');
          }
        }
      }
      
      if (q === lastSetQuality && !qualityChangePending) return;
      lastSetQuality = q;
      qualityChangePending = false;
      
      var p = document.querySelector('#movie_player') || document.querySelector('.html5-video-player');
      if (p && p.setPlaybackQualityRange) p.setPlaybackQualityRange('small', q);
      if (p && p.setPlaybackQuality) p.setPlaybackQuality(q);
      
      // Request hardware decode hint
      if (v) {
        try {
          v.setAttribute('playsinline', '');
          v.setAttribute('webkit-playsinline', '');
        } catch (e) {}
      }
      
      // Persist quality setting
      save();
    } catch (e) {}
  }

  // H.264 enforcement for hardware decode on Pi
  function enforceH264() {
    try {
      var s = JSON.parse(localStorage.getItem('yt.settings') || '{}');
      if (!s.forceH264) return;
      
      var player = document.querySelector('#movie_player') || document.querySelector('.html5-video-player');
      if (!player || !player.sp) return;
      
      // Configure ABR to only select H.264 (avc1) formats
      var cfg = player.sp.getConfiguration();
      if (cfg.abr && cfg.abr.restrictions) {
        // Force H.264 by restricting to avc1 codecs
        player.sp.configure({
          abr: {
            enabled: true,
            restrictions: {
              ...cfg.abr.restrictions,
              // Filter out VP9, AV1 by setting max height for non-H264 to 0
              // This is a workaround - we set a custom restriction
            }
          }
        });
      }
      
      // Alternative: mark non-H264 codecs as "bad" so player avoids them
      if (player.badCodec) {
        player.badCodec.add('vp9');
        player.badCodec.add('vp09');
        player.badCodec.add('av01');
        player.badCodec.add('av1');
        player.badCodec.add('hev1');
        player.badCodec.add('hvc1');
      }
      
      // Force re-evaluation of quality with H.264 only
      qualityChangePending = true;
      setQuality();
    } catch (e) {}
  }
  
  // ========== SPONSORBLOCK INTEGRATION ==========
  var sponsorBlockEnabled = true;
  var sponsorBlockCache = {}; // videoId -> segments
  var sponsorBlockCategories = ['sponsor', 'intro', 'outro', 'selfpromo', 'preview', 'filler', 'interaction'];
  
  function loadSponsorBlockSetting() {
    try {
      var val = localStorage.getItem('tubehaus_sponsorblock');
      if (val !== null) sponsorBlockEnabled = val === '1';
    } catch (e) {}
  }
  
  function saveSponsorBlockSetting() {
    try {
      localStorage.setItem('tubehaus_sponsorblock', sponsorBlockEnabled ? '1' : '0');
    } catch (e) {}
  }
  
  function fetchSponsorBlockSegments(videoId) {
    if (sponsorBlockCache[videoId]) {
      return Promise.resolve(sponsorBlockCache[videoId]);
    }
    
    // SponsorBlock API: https://sponsor.ajay.app/api/skipSegments?videoID=xxx&categories=sponsor,intro,outro,...
    var categories = sponsorBlockCategories.join(',');
    var url = 'https://sponsor.ajay.app/api/skipSegments?videoID=' + encodeURIComponent(videoId) + '&categories=' + encodeURIComponent(categories);
    
    return fetch(url)
      .then(function(r) { return r.json(); })
      .then(function(data) {
        // Filter only segments with high vote score
        var segments = (data || []).filter(function(s) {
          return s.votes >= 0 && sponsorBlockCategories.indexOf(s.category) >= 0;
        }).map(function(s) {
          return {
            start: s.segment[0],
            end: s.segment[1],
            category: s.category,
            votes: s.votes
          };
        }).sort(function(a, b) { return a.start - b.start; });
        
        sponsorBlockCache[videoId] = segments;
        return segments;
      })
      .catch(function() {
        sponsorBlockCache[videoId] = [];
        return [];
      });
  }
  
  function applySponsorBlockSkip(v) {
    if (!sponsorBlockEnabled || !v || !curVideoId()) return;
    
    var videoId = curVideoId();
    fetchSponsorBlockSegments(videoId).then(function(segments) {
      if (!segments.length || v.currentTime === undefined) return;
      
      // Check if current time is within a skip segment
      for (var i = 0; i < segments.length; i++) {
        var seg = segments[i];
        if (v.currentTime >= seg.start && v.currentTime < seg.end) {
          // Skip to end of segment
          var seekTo = Math.min(seg.end, v.duration);
          if (seekTo > v.currentTime && seekTo - v.currentTime > 1) { // Only skip if more than 1 second
            console.log('[SponsorBlock] Skipping ' + seg.category + ' from ' + seg.start + ' to ' + seg.end);
            showOSD('Skipping ' + seg.category, seg.start.toFixed(1) + 's - ' + seg.end.toFixed(1) + 's');
            v.currentTime = seekTo;
            return;
          }
        }
      }
    });
  }
  
  // Expose for dashboard
  window.TubeHausSponsorBlock = {
    isEnabled: function() { return sponsorBlockEnabled; },
    setEnabled: function(enabled) {
      sponsorBlockEnabled = !!enabled;
      saveSponsorBlockSetting();
    },
    getCategories: function() { return sponsorBlockCategories.slice(); },
    setCategories: function(cats) {
      sponsorBlockCategories = cats.slice();
    },
    clearCache: function() { sponsorBlockCache = {}; }
  };
  
  // Stall handling with exponential backoff and recovery tracking
  function handleStall(v, reason) {
    stallRecoveryCount++;
    showOSD('Playback ' + reason, 'Recovery #' + stallRecoveryCount);
    showStallIndicator(true, stallRecoveryCount);
    
    if (stallRecoveryCount >= maxStallRecoveries) {
      showOSD('Too many stalls', 'Reloading page...');
      stallRecoveryCount = 0;
      showStallIndicator(false, 0);
      location.reload();
      return;
    }
    
    // Try quality downgrade first
    if (reason === 'buffering' && !qualityChangePending) {
      var qualities = ['hd1440', 'hd1080', 'hd720', 'medium', 'small'];
      var idx = qualities.indexOf(lastSetQuality);
      if (idx >= 0 && idx < qualities.length - 1) {
        qualityChangePending = true;
        lastSetQuality = qualities[idx + 1];
        setQuality();
        showOSD('Quality reduced', lastSetQuality.toUpperCase());
        // Give it a moment to recover
        setTimeout(function() { qualityChangePending = false; }, 10000);
        return;
      }
    }
    
    // Skip to next video
    skipNext();
  }
  
  function showStallIndicator(visible, count) {
    var np = document.getElementById('th-nowplaying');
    if (!np) return;
    var indicator = document.getElementById('np-stall-indicator');
    if (visible) {
      if (!indicator) {
        indicator = document.createElement('div');
        indicator.id = 'np-stall-indicator';
        indicator.style.cssText = 
          'position:absolute;top:8px;right:16px;padding:4px 10px;' +
          'background:rgba(239,68,68,0.9);color:#fff;border-radius:12px;' +
          'font-size:0.7rem;font-weight:600;z-index:10;' +
          'animation:pulse 1s infinite;pointer-events:none';
        np.appendChild(indicator);
        
        // Add pulse animation
        var style = document.getElementById('np-stall-style');
        if (!style) {
          style = document.createElement('style');
          style.id = 'np-stall-style';
          style.textContent = '@keyframes pulse {0%,100%{opacity:1}50%{opacity:0.5}}';
          document.head.appendChild(style);
        }
      }
      indicator.textContent = 'Buffering... #' + count + '/' + maxStallRecoveries;
    } else if (indicator) {
      indicator.remove();
    }
  }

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
    // Record as skipped
    var v = getVideoEl();
    if (v) recordPlaybackEnd(curVideoId(), v.duration, false, true, false);
    goIndex(qi + 1);
  }

  function togglePlayPause() {
    var v = findVideo();
    if (!v) return;
    if (v.paused) {
      var p = v.play();
      if (p && p.catch) p.catch(function () {});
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
      if (p && p.catch) p.catch(function () {});
    }
  }

  function seek(seconds) {
    var v = findVideo();
    if (!v) return;
    var cur = v.currentTime || 0;
    var dur = v.duration || 0;
    var target = Math.max(0, Math.min(dur, cur + seconds));
    v.currentTime = target;
    showOSD(seconds >= 0 ? 'Forward' : 'Rewind', fmtTime(Math.abs(seconds)) + 's');
  }

  function fmtTime(s) {
    s = Math.max(0, Math.floor(s || 0));
    var m = Math.floor(s / 60), sec = s % 60;
    return (m > 0 ? m + ':' : '') + (sec < 10 ? '0' : '') + sec;
  }

  function applyRemoteSettings(cb) {
    fetch('http://localhost:8765/settings', { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : {}; })
      .then(function (d) {
        var s = d.settings || {};
        if (Array.isArray(s.channel_ids) && s.channel_ids.length) {
          CHANNEL_IDS = s.channel_ids.slice();
          if (channelIdx >= CHANNEL_IDS.length) channelIdx = 0;
        }
        if (typeof s.auto_standby_minutes === 'number') AUTO_STANDBY_MINUTES = s.auto_standby_minutes;
        if (typeof s.channel_rotate_videos === 'number') CHANNEL_ROTATE_VIDEOS = s.channel_rotate_videos;
        if (typeof s.channel_rotate_minutes === 'number') CHANNEL_ROTATE_MINUTES = s.channel_rotate_minutes;
        if (typeof s.history_size === 'number') HISTORY_SIZE = s.history_size;
        if (typeof s.max_height === 'number') MAX_HEIGHT = s.max_height;
        if (s.pending_channel && s.pending_channel !== channelId()) {
          var idx = CHANNEL_IDS.indexOf(s.pending_channel);
          if (idx >= 0) {
            channelIdx = idx;
            qi = 0;
            videosOnChannel = 0;
            channelSince = Date.now();
            queue = [];
            save();
            goIndex(0);
          }
        }
        if (s.refresh_queue === true) {
          queue = [];
          qi = 0;
          save();
          fetchQueue(function () { setTimeout(check, 1000); });
          fetch('http://localhost:8765/settings', {
            method: 'POST',
            cache: 'no-store',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ refresh_queue: false })
          }).catch(function () {});
        }
        if (s.clear_history === true) {
          history = [];
          save();
          fetch('http://localhost:8765/settings', {
            method: 'POST',
            cache: 'no-store',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ clear_history: false })
          }).catch(function () {});
        }
        cb && cb();
      })
      .catch(function () { cb && cb(); });
  }

  function check() {
    if (browseMode) return;
    if (checking) return;          // prevent concurrent execution
    checking = true;
    if (!queue.length) {
      if (loadStored()) { checking = false; check(); return; }
      fetchQueue(function () { setTimeout(check, 5000); });
      checking = false;
      return;
    }

    var id = curVideoId();

    if (isWatchPage()) {
      if (id && !idSet[id]) { checking = false; goIndex(qi); return; }

        if (id !== lastVidId) {
        lastVidId = id;
        invalidateVideoCache();
        nearEndPreloaded = false;
        prefetchedId = null;
        lastTime = -1;
        lastProgress = Date.now();
        watchNoVideoSince = 0;
        lastEnded = false;
        stallNudged = false;
        lastEnforcedMute = null;
        lastEnforcedVol = null;
        mediaEventsBound = false;
        bufferingSince = 0;
        videosOnChannel++;
        channelSince = channelSince || Date.now();
        // Increment sleep timer video count
        if (sleepTimer.mode === 'videos') {
          sleepTimer.videoCount++;
        }
        addHistory(id);
        var titleEl = document.querySelector('h1 yt-formatted-string, h1');
        var title = titleEl ? titleEl.textContent || '' : '';
        updateNowPlaying(id, title, channelId());
        showOSD('Now playing', title || id);
        syncNowPlayingToCEC();
        setQuality();
        enforceH264();
        // Check sleep timer
        checkSleepTimer();
        if (shouldRotateChannel()) { checking = false; goNextChannel(); return; }
        playVideo();
      }

      var v = getVideoEl();
      bindMediaEvents(v);
      if (!v) {        if (!watchNoVideoSince) watchNoVideoSince = Date.now();
          if (Date.now() - watchNoVideoSince > 10000) {
          reloadCount++;
          if (reloadCount >= MAX_RELOADS) {
            showOSD('YouTube', 'unreachable — stopped retrying');
            checking = false;
            return;
          }
          location.reload();
          checking = false;
          return;
        }
        setTimeout(check, 1500);
        checking = false;
        return;
      }
      watchNoVideoSince = 0;
      reloadCount = 0; // video element found, reset reload counter

      var errEl = document.querySelector('.ytp-err.show');
      if (v.error || errEl) { skipNext(); checking = false; return; }

      enforceAudio(v);
      applySponsorBlockSkip(v);

      if (v.ended) {
        if (!lastEnded) { lastEnded = true; nextCheckDelayMs = 2000; 
          var v2 = getVideoEl();
          if (v2) recordPlaybackEnd(curVideoId(), v2.duration, true, false, false);
          goIndex(qi + 1); checking = false; return; }
        nextCheckDelayMs = 2000;
        checking = false;
        return;
      }
      lastEnded = false;

      if (v.paused) {
        nextCheckDelayMs = 2000;
        if (v.currentTime > 0 || curVideoId()) {
          var p = v.play();
          if (p && p.catch) p.catch(function () {});
        }
        checking = false;
        return;
      }

      prefetchNext();
      // Near-end preload: when video is in last 10 seconds, start loading next video
      if (v.duration > 0 && v.currentTime >= v.duration - 10 && !nearEndPreloaded) {
        nearEndPreloaded = true;
        var ni = (qi + 1) % queue.length;
        var nid = queue[ni] && queue[ni].id;
        if (nid) {
          // Preconnect + prefetch the next video to minimize transition gap
          var pc = document.createElement('link');
          pc.rel = 'preconnect';
          pc.className = 'th-prefetch';
          pc.href = window.location.origin;
          (document.head || document.documentElement).appendChild(pc);
          var pf = document.createElement('link');
          pf.rel = 'prefetch';
          pf.className = 'th-prefetch';
          pf.href = '/watch?v=' + nid;
          pf.as = 'document';
          (document.head || document.documentElement).appendChild(pf);
        }
      }
      // Buffer health: if buffered range ahead of playhead is too small,
      // proactively skip to next video to avoid a stall/gap
      if (v.duration > 0 && v.buffered && v.buffered.length > 0) {
        var bufferedEnd = v.buffered.end(v.buffered.length - 1);
        if (bufferedEnd - v.currentTime < 3 && v.currentTime > 5 && v.currentTime < v.duration - 15) {
          showOSD('Buffer low', 'Skipping...');
          skipNext();
          checking = false;
          return;
        }
      }
      if (v.currentTime !== lastTime) {
        lastTime = v.currentTime;
        lastProgress = Date.now();
        stallNudged = false;
        stallRecoveryCount = 0; // reset on progress
        recordPlaybackProgress(curVideoId(), v.currentTime, v.duration);
      } else {
        var stalled = Date.now() - lastProgress;
        var buffering = v.readyState < 3;
        if (buffering || bufferingSince > 0) {
          if (stalled > 5000) {
            handleStall(v, 'buffering');
          }
        } else if (stalled > 3000 && !stallNudged) {
          stallNudged = true;
          lastProgress = Date.now();
          showOSD('Stalled', 'Nudging playback...');
          var np = v.play();
          if (np && np.catch) np.catch(function () {});
        } else if (stalled > 10000) {
          handleStall(v, 'stalled');
        }
      }
      nextCheckDelayMs = 500;
      checking = false;
      return;
    }

    qi = 0;
    save();
    checking = false;
    // Check sleep timer on each cycle
    checkSleepTimer();
    goIndex(0);
  }

  function scheduleCheck() {
    setTimeout(function () {
      check();
      scheduleCheck();
    }, nextCheckDelayMs);
  }

  // ========== SCHEDULED PLAYBACK (cron-like) ==========
  var scheduleTimers = [];
  var schedules = []; // array of {name, cron, channelId, enabled, lastRun}
  
  // Parse cron expression: "minute hour day-of-month month day-of-week"
  // Supports: * (any), */n (every n), n (specific), n-m (range), n,m (list)
  function parseCron(cron) {
    var parts = cron.trim().split(/\s+/);
    if (parts.length !== 5) return null;
    return {
      minute: parseCronField(parts[0], 0, 59),
      hour: parseCronField(parts[1], 0, 23),
      dom: parseCronField(parts[2], 1, 31),
      month: parseCronField(parts[3], 1, 12),
      dow: parseCronField(parts[4], 0, 6) // 0=Sun
    };
  }
  
  function parseCronField(field, min, max) {
    var result = [];
    if (field === '*') {
      for (var i = min; i <= max; i++) result.push(i);
      return result;
    }
    var subFields = field.split(',');
    for (var i = 0; i < subFields.length; i++) {
      var sf = subFields[i];
      if (sf.indexOf('/') >= 0) {
        var stepParts = sf.split('/');
        var base = stepParts[0];
        var step = parseInt(stepParts[1]);
        var baseVals = base === '*' ? [] : base.split('-');
        var start = baseVals.length > 0 ? parseInt(baseVals[0]) : min;
        var end = baseVals.length > 1 ? parseInt(baseVals[1]) : max;
        for (var v = start; v <= end; v += step) result.push(v);
      } else if (sf.indexOf('-') >= 0) {
        var range = sf.split('-');
        var start = parseInt(range[0]);
        var end = parseInt(range[1]);
        for (var v = start; v <= end; v++) result.push(v);
      } else {
        result.push(parseInt(sf));
      }
    }
    return result;
  }
  
  function cronMatchesNow(cronParsed) {
    var now = new Date();
    return cronParsed.minute.indexOf(now.getMinutes()) >= 0 &&
           cronParsed.hour.indexOf(now.getHours()) >= 0 &&
           cronParsed.dom.indexOf(now.getDate()) >= 0 &&
           cronParsed.month.indexOf(now.getMonth() + 1) >= 0 &&
           cronParsed.dow.indexOf(now.getDay()) >= 0;
  }
  
  function loadSchedules() {
    try {
      var stored = localStorage.getItem('tubehaus_schedules_v1');
      if (stored) {
        schedules = JSON.parse(stored);
      }
    } catch (e) {
      schedules = [];
    }
  }
  
  function saveSchedules() {
    try {
      localStorage.setItem('tubehaus_schedules_v1', JSON.stringify(schedules));
    } catch (e) {}
  }
  
  function scheduleNextRun(sched) {
    if (!sched.enabled) return;
    var cronParsed = parseCron(sched.cron);
    if (!cronParsed) return;
    
    // Clear existing timer for this schedule
    if (sched.timerId) {
      clearTimeout(sched.timerId);
    }
    
    // Find next match (check every minute for up to 7 days)
    var nextRun = new Date();
    nextRun.setSeconds(0, 0);
    nextRun.setMinutes(nextRun.getMinutes() + 1);
    
    var found = false;
    for (var days = 0; days < 7 && !found; days++) {
      for (var hours = 0; hours < 24 && !found; hours++) {
        for (var mins = 0; mins < 60 && !found; mins++) {
          var testDate = new Date(nextRun);
          testDate.setDate(testDate.getDate() + days);
          testDate.setHours(testDate.getHours() + hours);
          testDate.setMinutes(testDate.getMinutes() + mins);
          
          if (cronMatchesNow({
            minute: [testDate.getMinutes()],
            hour: [testDate.getHours()],
            dom: [testDate.getDate()],
            month: [testDate.getMonth() + 1],
            dow: [testDate.getDay()]
          })) {
            nextRun = testDate;
            found = true;
          }
        }
      }
    }
    
    if (!found) return;
    
    var delay = nextRun.getTime() - Date.now();
    if (delay < 0) delay = 0;
    
    sched.timerId = setTimeout(function() {
      executeSchedule(sched);
      // Schedule next run
      scheduleNextRun(sched);
    }, delay);
    
    console.log('[Scheduler] "' + sched.name + '" next run in ' + Math.round(delay/60000) + ' min at ' + nextRun.toLocaleTimeString());
  }
  
  function executeSchedule(sched) {
    if (!sched.enabled) return;
    var channelIdx = CHANNEL_IDS.indexOf(sched.channelId);
    if (channelIdx < 0) {
      console.error('[Scheduler] Channel not found:', sched.channelId);
      return;
    }
    
    console.log('[Scheduler] Executing: ' + sched.name + ' -> channel ' + sched.channelId);
    sched.lastRun = Date.now();
    saveSchedules();
    
    // Switch channel and start playback
    channelIdx = CHANNEL_IDS.indexOf(sched.channelId);
    qi = 0;
    videosOnChannel = 0;
    channelSince = Date.now();
    save();
    
    if (!queue.length) {
      fetchQueue(function () { setTimeout(check, 5000); });
      return;
    }
    goIndex(0);
    showOSD('Scheduled', sched.name);
  }
  
  function initScheduler() {
    loadSchedules();
    schedules.forEach(scheduleNextRun);
    
    // Also check every minute for any missed schedules (e.g., after sleep/wake)
    setInterval(function() {
      schedules.forEach(function(sched) {
        if (!sched.enabled) return;
        var cronParsed = parseCron(sched.cron);
        if (!cronParsed) return;
        
        var now = new Date();
        var nowMinute = new Date(now.getFullYear(), now.getMonth(), now.getDate(), now.getHours(), now.getMinutes(), 0, 0);
        var lastRun = sched.lastRun ? new Date(sched.lastRun) : null;
        var lastRunMinute = lastRun ? new Date(lastRun.getFullYear(), lastRun.getMonth(), lastRun.getDate(), lastRun.getHours(), lastRun.getMinutes(), 0, 0) : null;
        
        // If cron matches now and we haven't run this minute yet
        if (cronMatchesNow(cronParsed) && (!lastRunMinute || lastRunMinute.getTime() < nowMinute.getTime())) {
          executeSchedule(sched);
        }
      });
    }, 60000);
  }
  
  // Expose for dashboard API
  window.TubeHausScheduler = {
    getSchedules: function() { return schedules; },
    addSchedule: function(name, cron, channelId) {
      var sched = { name: name, cron: cron, channelId: channelId, enabled: true, lastRun: null };
      schedules.push(sched);
      saveSchedules();
      scheduleNextRun(sched);
      return sched;
    },
    removeSchedule: function(name) {
      var idx = schedules.findIndex(function(s) { return s.name === name; });
      if (idx >= 0) {
        if (schedules[idx].timerId) clearTimeout(schedules[idx].timerId);
        schedules.splice(idx, 1);
        saveSchedules();
      }
    },
    toggleSchedule: function(name, enabled) {
      var sched = schedules.find(function(s) { return s.name === name; });
      if (sched) {
        sched.enabled = enabled;
        saveSchedules();
        if (enabled) scheduleNextRun(sched);
        else if (sched.timerId) clearTimeout(sched.timerId);
      }
    }
  };
  
  // Initialize scheduler after settings are loaded
  setTimeout(initScheduler, 2000);

  function enterBrowseMode() {
    browseMode = true;
    browseSel = 0;
    browseOffset = 0;
    browseResults = [];
    fetchBrowseResults('trending');
    renderBrowseOverlay();
  }

  function exitBrowseMode() {
    browseMode = false;
    browseResults = [];
    browseSel = 0;
    browseOffset = 0;
    var el = document.getElementById('th-browse');
    if (el && el.parentNode) el.parentNode.removeChild(el);
  }

  function fetchBrowseResults(kind) {
    var path;
    if (kind === 'search' && browseSearch) {
      path = '/api/v1/search?q=' + encodeURIComponent(browseSearch) + '&type=video';
    } else {
      path = kind === 'popular' ? '/api/v1/popular' : '/api/v1/trending';
    }
    var suffix = (kind === 'search' && browseSearch) ? '' : '?region=US';
    fetch(path + suffix, { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : []; })
      .then(function (items) {
        browseResults = (items || []).map(function (v) {
          var th = (v.thumbnails && v.thumbnails[0]) || {};
          return {
            id: v.videoId || v.id,
            title: v.title || '',
            channel: v.author || v.authorName || '',
            views: v.viewCount || 0,
            duration: v.lengthSeconds || 0,
            thumbnail: th.url || ''
          };
        }).filter(function (v) { return v.id; });
        browseSel = Math.min(browseSel, browseResults.length - 1);
        renderBrowseOverlay();
      })
      .catch(function () {});
  }

  function fmtDuration(s) {
    s = parseInt(s, 10) || 0;
    var m = Math.floor(s / 60), sec = s % 60;
    return (m > 0 ? m + ':' : '') + (sec < 10 ? '0' : '') + sec;
  }

  function fmtViews(n) {
    n = parseInt(n, 10) || 0;
    if (n >= 1000000) return (n / 1000000).toFixed(1) + 'M views';
    if (n >= 1000) return (n / 1000).toFixed(1) + 'K views';
    return n + ' views';
  }

  function renderBrowseOverlay() {
    try {
      var el = document.getElementById('th-browse');
      if (!el) {
        el = document.createElement('div');
        el.id = 'th-browse';
        el.style.cssText = 'position:fixed;top:0;left:0;width:100vw;height:100vh;' +
          'z-index:2147483647;background:rgba(0,0,0,0.9);color:#fff;' +
          'font:14px system-ui,sans-serif;display:flex;flex-direction:column;pointer-events:auto;overflow-y:auto';
        (document.body || document.documentElement).appendChild(el);
      }
      var itemsHtml = browseResults.map(function (v, i) {
        var sel = i === browseSel ? 'border:2px solid #3b82f6;background:rgba(59,130,246,0.15)' : '';
        var thumb = v.thumbnail ? '<img src="' + esc(v.thumbnail) + '" style="width:100%;height:100%;object-fit:cover;border-radius:8px">' :
          '<div style="width:100%;height:100%;background:#333;border-radius:8px;display:flex;align-items:center;justify-content:center;color:#666">?</div>';
        var dur = v.duration ? '<div style="position:absolute;bottom:6px;right:6px;background:rgba(0,0,0,.6);color:#fff;padding:2px 6px;border-radius:4px;font-size:11px">' + fmtDuration(v.duration) + '</div>' : '';
        return '<div style="' + sel + 'padding:10px;margin:8px;display:flex;gap:12px;align-items:flex-start;background:rgba(255,255,255,0.04);border-radius:10px;cursor:pointer" role="button" tabindex="0">' +
          '<div style="flex-shrink:0;width:160px;height:90px;position:relative;border-radius:8px;overflow:hidden">' + thumb + dur + '</div>' +
          '<div style="flex:1;min-width:0">' +
          '<div style="font-weight:600;font-size:15px;line-height:1.25;margin-bottom:4px;overflow:hidden;text-overflow:ellipsis;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical">' + esc(v.title) + '</div>' +
          '<div style="font-size:12px;color:#94a3b8;margin-bottom:2px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">' + esc(v.channel) + '</div>' +
          '<div style="font-size:11px;color:#64748b">' + fmtViews(v.views) + '</div>' +
          '</div></div>';
      }).join('');
      var searchTip = browseSearch ? '<div style="font-size:11px;color:#94a3b8;margin-bottom:12px">Searching for "<b>' + esc(browseSearch) + '</b>" — s new search   Backspace clear   ◀/▶ trending/popular</div>' :
        '<div style="font-size:12px;color:#94a3b8">s Search   ◀ Popular   ▶ Trending   ▲▼ Navigate   Select Play   b/Esc Exit</div>';
      var hint = browseResults.length === 0 ? '<p style="color:#94a3b8;margin:20px;text-align:center">No results</p>' : '';
      el.innerHTML =
        '<div style="padding:24px">' +
        '<div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:16px">' +
        '<h2 style="font-size:1.5rem;margin:0">Browse YouTube</h2>' +
        '</div>' +
        searchTip +
        '<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:16px">' + itemsHtml + '</div>' +
        hint +
        '</div>';
    } catch (e) {}
  }

  function playBrowseSelection() {
    var v = browseResults[browseSel];
    if (!v || !v.id) return;
    exitBrowseMode();
    queue = [];
    qi = 0;
    save();
    goToVideo(v.id, v.title, v.channel);
  }

  function goToVideo(id, title, channel) {
    channelSince = Date.now();
    videosOnChannel = 0;
    updateNowPlaying(id, title, channel || '');
    addHistory(id);
    lastVidId = id;
    lastTime = -1;
    lastProgress = Date.now();
    watchNoVideoSince = 0;
    lastEnded = false;
    stallNudged = false;
    showOSD('Now playing', title || id);
    syncNowPlayingToCEC();
    nav('/watch?v=' + id);
  }

  function handleKey(e) {
    var k = e.key;
    if (browseMode) {
      if (k === 'Escape' || k === 'b' || k === 'B') {
        e.preventDefault();
        exitBrowseMode();
        return;
      }
      if (k === 'ArrowUp' || k === 'Up') {
        e.preventDefault();
        browseSel = Math.max(0, browseSel - 1);
        if (browseSel < browseOffset) browseOffset = browseSel;
        renderBrowseOverlay();
        return;
      }
      if (k === 'ArrowDown' || k === 'Down') {
        e.preventDefault();
        browseSel = Math.min(browseResults.length - 1, browseSel + 1);
        if (browseSel >= browseOffset + BROWSE_PAGE_SIZE) browseOffset = browseSel - BROWSE_PAGE_SIZE + 1;
        renderBrowseOverlay();
        return;
      }
      if (k === 'Enter' || k === ' ' || k === 'Select') {
        e.preventDefault();
        playBrowseSelection();
        return;
      }
      if (k === 'ArrowLeft' || k === 'Left') {
        e.preventDefault();
        fetchBrowseResults('popular');
        return;
      }
      if (k === 'ArrowRight' || k === 'Right') {
        e.preventDefault();
        fetchBrowseResults('trending');
        return;
      }
      if (k === 's' || k === 'S') {
        e.preventDefault();
        var q = prompt('Search YouTube:', browseSearch);
        if (q !== null) {
          browseSearch = q;
          browseSel = 0;
          browseOffset = 0;
          fetchBrowseResults('search');
        }
        return;
      }
      if (k === 'Backspace') {
        e.preventDefault();
        if (browseSearch) {
          browseSearch = "";
          browseSel = 0;
          browseOffset = 0;
          fetchBrowseResults('trending');
        }
        return;
      }
      return;
    }

    // TV mode spatial navigation (arrows, OK/Enter, Back, number keys)
    if (tvModeEnabled) {
      // Check if focus is in an input/textarea/select
      var typing = e.target && (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA' || e.target.tagName === 'SELECT');
      
      // Arrow keys - spatial navigation
      if ((k === 'ArrowUp' || k === 'ArrowDown' || k === 'ArrowLeft' || k === 'ArrowRight') && !typing) {
        e.preventDefault();
        e.stopImmediatePropagation();
        var dir = k.replace('Arrow', '').toLowerCase();
        moveTVFocus(dir);
        return;
      }
      
      // Enter/Space/OK - activate focused element or play/pause
      if ((k === 'Enter' || k === ' ' || k === 'Select' || k === 'OK') && !typing) {
        e.preventDefault();
        e.stopImmediatePropagation();
        var active = document.activeElement;
        if (active && active.click) {
          active.click();
        } else {
          // Default to play/pause if nothing focused
          var v = document.querySelector('video');
          if (v) {
            if (v.paused) v.play(); else v.pause();
          }
        }
        return;
      }
      
      // Backspace/Escape/GoBack/BrowserBack/XF86Back - back navigation
      if (k === 'Backspace' || k === 'Escape' || k === 'GoBack' || k === 'BrowserBack' || k === 'XF86Back' || e.keyCode === 10009 || e.keyCode === 461 || e.keyCode === 27 || e.keyCode === 88 || e.keyCode === 46 || e.keyCode === 166) {
        if (!typing || k === 'Escape' || k === 'GoBack' || k === 'BrowserBack' || k === 'XF86Back' || e.keyCode === 10009 || e.keyCode === 461 || e.keyCode === 27 || e.keyCode === 88 || e.keyCode === 46 || e.keyCode === 166) {
          e.preventDefault();
          e.stopImmediatePropagation();
          navigateTVBack();
          return;
        }
      }
      
      // Number keys 1-9,0 - channel jump
      if (/^[0-9]$/.test(k) && !e.ctrlKey && !e.altKey && !e.metaKey && !typing) {
        e.preventDefault();
        noteRemoteActivity();
        var idx = (k === '0') ? 9 : (+k - 1);
        if (idx >= 0 && idx < CHANNEL_IDS.length && idx !== channelIdx) {
          channelIdx = idx;
          qi = 0;
          videosOnChannel = 0;
          channelSince = Date.now();
          save();
          if (!queue.length) { fetchQueue(function () { setTimeout(check, 5000); }); return; }
          goIndex(0);
        }
        return;
      }
      
      // Media keys (Samsung/LG/Toshiba remotes)
      var mediaKeyMap = {
        415: 'MediaPlay', 19: 'MediaPause', 10252: 'MediaPlayPause',
        417: 'MediaFastForward', 412: 'MediaRewind',
        179: 'MediaPlayPause', 177: 'MediaPlay', 178: 'MediaPause'
      };
      var mediaKey = mediaKeyMap[e.keyCode];
      if (mediaKey) {
        e.preventDefault();
        var v = document.querySelector('video');
        if (v) {
          if (mediaKey === 'MediaPlay' || mediaKey === 'MediaPlayPause') { if (v.paused) v.play(); }
          else if (mediaKey === 'MediaPause') { v.pause(); }
          else if (mediaKey === 'MediaFastForward') { v.currentTime = Math.min(v.duration, v.currentTime + 30); }
          else if (mediaKey === 'MediaRewind') { v.currentTime = Math.max(0, v.currentTime - 30); }
        }
        return;
      }
    }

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
    if (k === 'b' || k === 'B') {
      e.preventDefault();
      noteRemoteActivity();
      enterBrowseMode();
      return;
    }
    if (k === 'q' || k === 'Q') {
      e.preventDefault();
      noteRemoteActivity();
      toggleOverlay();
      return;
    }
    if (k === '?' || k === 'h' || k === 'H') {
      e.preventDefault();
      noteRemoteActivity();
      showHelp();
      return;
    }
  }

  // ---------- QR Code Generator with Canvas Rendering ----------
  function qrEncode(text) {
    var bytes = [];
    for (var i = 0; i < text.length; i++) {
      var c = text.charCodeAt(i);
      if (c < 0x80) { bytes.push(c); }
      else if (c < 0x800) { bytes.push(0xC0 | (c >> 6), 0x80 | (c & 0x3F)); }
      else if (c < 0xD800 || c >= 0xE000) { bytes.push(0xE0 | (c >> 12), 0x80 | ((c >> 6) & 0x3F), 0x80 | (c & 0x3F)); }
      else { i++; c = 0x10000 + (((c & 0x3FF) << 10) | (text.charCodeAt(i) & 0x3FF));
        bytes.push(0xF0 | (c >> 18), 0x80 | ((c >> 12) & 0x3F), 0x80 | ((c >> 6) & 0x3F), 0x80 | (c & 0x3F)); }
    }
    var MAX_BYTES = 17;
    if (bytes.length > MAX_BYTES) bytes = bytes.slice(0, MAX_BYTES);
    var dataBits = '0100';
    var lenBits = bytes.length.toString(2);
    dataBits += '00000000'.slice(0, 8 - lenBits.length) + lenBits;
    for (var b = 0; b < bytes.length; b++) {
      var bb = bytes[b].toString(2);
      dataBits += '00000000'.slice(0, 8 - bb.length) + bb;
    }
    var rem = 192 - dataBits.length;
    if (rem < 0) rem = 0;
    var padLen = Math.min(rem, 4);
    dataBits += '0000'.slice(0, padLen);
    rem -= padLen;
    var pad1 = '11101100', pad2 = '00010001';
    while (rem > 0) {
      dataBits += (rem >= 8 ? pad1 : pad1.slice(0, rem));
      rem -= 8;
      if (rem > 0) { dataBits += (rem >= 8 ? pad2 : pad2.slice(0, rem)); rem -= 8; }
    }
    var codewords = [];
    for (var i = 0; i + 8 <= dataBits.length; i += 8) {
      codewords.push(parseInt(dataBits.slice(i, i + 8), 2));
    }
    var gfExp = [], gfLog = new Array(256), x = 1;
    for (var i = 0; i < 255; i++) { gfExp[i] = x; gfLog[x] = i; x = (x << 1) ^ ((x & 0x80) ? 0x11D : 0); }
    gfExp[255] = gfExp[0];
    function gfMul(a, b) { if (a === 0 || b === 0) return 0; return gfExp[(gfLog[a] + gfLog[b]) % 255]; }
    function gfPow(a, n) { if (a === 0) return 0; return gfExp[(gfLog[a] * n) % 255]; }
    var ecCount = 7;
    var gen = [1];
    for (var i = 0; i < ecCount; i++) {
      var newGen = new Array(gen.length + 1);
      for (var j = 0; j < gen.length; j++) {
        newGen[j] = (newGen[j] || 0) ^ gen[j];
        newGen[j + 1] = (newGen[j + 1] || 0) ^ gfMul(gen[j], gfPow(2, i));
      }
      gen = newGen;
    }
    var msgPoly = codewords.slice();
    for (var i = 0; i < ecCount; i++) msgPoly.push(0);
    for (var i = 0; i < codewords.length; i++) {
      var coef = msgPoly[i];
      if (coef !== 0) {
        var logCoef = gfLog[coef];
        for (var j = 1; j < gen.length; j++) {
          msgPoly[i + j] ^= gfMul(gen[j], gfExp[(logCoef + gfLog[gen[j]] || 0) % 255]);
        }
      }
    }
    var ecCodewords = msgPoly.slice(codewords.length);
    var finalCodewords = codewords.concat(ecCodewords);
    var size = 21;
    var modules = [];
    for (var y = 0; y < size; y++) { modules[y] = []; for (var x = 0; x < size; x++) modules[y][x] = null; }
    function placeFinder(ox, oy) {
      for (var dy = -1; dy <= 7; dy++) {
        for (var dx = -1; dx <= 7; dx++) {
          var x = ox + dx, y = oy + dy;
          if (x < 0 || x >= size || y < 0 || y >= size) continue;
          var inPattern = (dx === 0 || dx === 6 || dy === 0 || dy === 6) ||
                          (dx >= 2 && dx <= 4 && dy >= 2 && dy <= 4);
          modules[y][x] = inPattern ? 1 : 0;
        }
      }
    }
    placeFinder(3, 3);
    placeFinder(size - 4, 3);
    placeFinder(3, size - 4);
    for (var i = 4; i < size - 4; i++) {
      modules[6][i] = i % 2;
      modules[i][6] = i % 2;
    }
    modules[size - 8][8] = 1;
    var bits = '';
    for (var c = 0; c < finalCodewords.length; c++) {
      var cw = finalCodewords[c];
      for (var b = 7; b >= 0; b--) bits += (cw >> b) & 1;
    }
    var bitIdx = 0;
    var direction = -1;
    var col = size - 1;
    while (col > 0) {
      if (col === 6) col--;
      for (var row = 0; row < size; row++) {
        var y = direction === -1 ? size - 1 - row : row;
        var x = col;
        if (modules[y][x] === null && bitIdx < bits.length) {
          modules[y][x] = bits[bitIdx] === '1' ? 1 : 0;
          bitIdx++;
        }
        if (col > 1) {
          x = col - 1;
          if (modules[y][x] === null && bitIdx < bits.length) {
            modules[y][x] = bits[bitIdx] === '1' ? 1 : 0;
            bitIdx++;
          }
        }
      }
      col -= 2;
      direction = -direction;
    }
    var masked = [];
    for (var y = 0; y < size; y++) {
      masked[y] = [];
      for (var x = 0; x < size; x++) {
        var v = modules[y][x];
        masked[y][x] = v === null ? 0 : ((x + y) % 2 === 0 ? (v ^ 1) : v);
      }
    }
    return masked;
  }

  // Render QR code to a canvas element
  function renderQRCanvas(canvas, text, options) {
    options = options || {};
    var cellSize = options.cellSize || 6;
    var margin = options.margin || 0;
    var logo = options.logo || null;
    var logoSize = options.logoSize || 0.2; // fraction of QR size
    
    var modules = qrEncode(text);
    var size = modules.length;
    var canvasSize = (size + margin * 2) * cellSize;
    canvas.width = canvasSize;
    canvas.height = canvasSize;
    var ctx = canvas.getContext('2d');
    
    // White background
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, canvasSize, canvasSize);
    
    // Draw modules
    ctx.fillStyle = '#000000';
    for (var y = 0; y < size; y++) {
      for (var x = 0; x < size; x++) {
        if (modules[y][x]) {
          ctx.fillRect(
            (x + margin) * cellSize,
            (y + margin) * cellSize,
            cellSize, cellSize
          );
        }
      }
    }
    
    // Draw logo in center if provided
    if (logo) {
      var logoPx = Math.floor(size * cellSize * logoSize);
      var logoX = (canvasSize - logoPx) / 2;
      var logoY = (canvasSize - logoPx) / 2;
      // White background behind logo for contrast
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(logoX - 4, logoY - 4, logoPx + 8, logoPx + 8);
      ctx.drawImage(logo, logoX, logoY, logoPx, logoPx);
    }
    
    return canvas;
  }

  function getDashboardUrl() {
    try {
      return window.location.protocol + '//' + window.location.hostname + ':8766';
    } catch (e) {
      return 'http://localhost:8766';
    }
  }

  function getVideoUrl(videoId) {
    try {
      return window.location.protocol + '//' + window.location.hostname + '/watch?v=' + videoId;
    } catch (e) {
      return 'http://localhost/watch?v=' + videoId;
    }
  }

  function getTimestampUrl(videoId, timestampSec) {
    var base = getVideoUrl(videoId);
    return base + '&t=' + Math.floor(timestampSec) + 's';
  }

  function getQueuePreviewUrls(count) {
    var urls = [];
    for (var i = 0; i < Math.min(count, 5); i++) {
      var ni = (qi + i) % queue.length;
      var nid = queue[ni] && queue[ni].id;
      if (nid) urls.push(getVideoUrl(nid));
    }
    return urls;
  }

  function getOptimalCellSize(canvasMaxPx) {
    var margin = 2;
    return Math.max(2, Math.floor(canvasMaxPx / (25 + 2 * margin)));
  }

  function renderBatchQRCodes(container, urls, options) {
    options = options || {};
    var maxPerRow = options.maxPerRow || 3;
    var canvasMaxPx = options.canvasMaxPx || 120;
    var cellSize = getOptimalCellSize(canvasMaxPx);
    
    container.innerHTML = '';
    var row = document.createElement('div');
    row.style.cssText = 'display:flex;gap:12px;flex-wrap:wrap;justify-content:center;margin-bottom:12px';
    
    urls.forEach(function(url, idx) {
      var canvas = document.createElement('canvas');
      canvas.style.cssText = 'background:#fff;padding:4px;border-radius:8px;box-shadow:0 4px 16px rgba(0,0,0,0.3)';
      renderQRCanvas(canvas, url, { cellSize: cellSize, margin: 2, logo: qrLogo, logoSize: 0.18 });
      
      var wrapper = document.createElement('div');
      wrapper.style.cssText = 'display:flex;flex-direction:column;align-items:center;gap:4px;max-width:' + (canvasMaxPx + 20) + 'px';
      wrapper.appendChild(canvas);
      
      var label = document.createElement('div');
      label.style.cssText = 'font-size:0.65rem;color:#94a3b8;text-align:center;max-width:' + canvasMaxPx + 'px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap';
      label.textContent = idx === 0 ? 'Now Playing' : 'Next #' + idx;
      wrapper.appendChild(label);
      
      row.appendChild(wrapper);
    });
    
    container.appendChild(row);
  }

  // Create a small TubeHaus logo for QR center
  function createLogo() {
    var canvas = document.createElement('canvas');
    canvas.width = 32;
    canvas.height = 32;
    var ctx = canvas.getContext('2d');
    // Draw a simple play triangle in purple
    ctx.fillStyle = '#a855f7';
    ctx.beginPath();
    ctx.moveTo(8, 4);
    ctx.lineTo(28, 16);
    ctx.lineTo(8, 28);
    ctx.closePath();
    ctx.fill();
    return canvas;
  }

  var qrLogo = createLogo();

  // Draw QR code on the persistent now-playing bar
  function drawNowPlayingQR() {
    var canvas = document.getElementById('np-qr');
    if (!canvas) return;
    // Replace div with canvas
    var newCanvas = document.createElement('canvas');
    newCanvas.id = 'np-qr';
    newCanvas.style.cssText = 'width:140px;height:140px;flex-shrink:0;background:#fff;padding:8px;border-radius:12px;box-shadow:0 8px 32px rgba(0,0,0,0.4)';
    canvas.parentNode.replaceChild(newCanvas, canvas);
    renderQRCanvas(newCanvas, getDashboardUrl(), { cellSize: 5, margin: 2, logo: qrLogo, logoSize: 0.18 });
  }

  // Update the persistent now-playing bar
  function updateNowPlayingBar() {
    var np = getNowPlaying();
    if (!np) return;
    var titleEl = document.getElementById('np-title');
    var channelEl = document.getElementById('np-channel');
    var barEl = document.getElementById('np-bar');
    var curEl = document.getElementById('np-cur');
    var durEl = document.getElementById('np-dur');
    var playIcon = document.getElementById('np-play-icon');
    var visualizerCanvas = document.getElementById('np-visualizer');
    var visualizerModeSelect = document.getElementById('np-visualizer-mode');
    var qualityEl = document.getElementById('np-quality-stats');

    if (titleEl) titleEl.textContent = np.title || np.id;
    if (channelEl) channelEl.textContent = np.channel || '';
    if (barEl && np.duration) {
      var pct = (np.currentTime / np.duration) * 100;
      barEl.style.width = pct + '%';
    }
    if (curEl) curEl.textContent = fmtTime(np.currentTime || 0);
    if (durEl) durEl.textContent = fmtTime(np.duration || 0);
    if (playIcon) {
      playIcon.innerHTML = np.paused
        ? '<path fill="currentColor" d="M8 5v14l11-7z"/>'
        : '<path fill="currentColor" d="M6 19h4V5H6v14zm8-14v14h4V5h-4z"/>';
    }
    
    // Update visualizer
    if (visualizerCanvas && audioAnalyser && visualizerModeSelect) {
      var mode = visualizerModeSelect.value;
      if (mode !== 'off') {
        drawVisualizer(visualizerCanvas, mode);
      } else {
        // Clear canvas
        var ctx = visualizerCanvas.getContext('2d');
        ctx.clearRect(0, 0, visualizerCanvas.width, visualizerCanvas.height);
      }
    }
    
    // Update quality stats overlay
    if (qualityEl) {
      updateQualityStats(qualityEl);
    }
  }
  
  // Quality stats: resolution, bitrate, codec, dropped frames
  function updateQualityStats(el) {
    var v = getVideoEl();
    if (!v || !v.getVideoPlaybackQuality) return;
    
    try {
      var q = v.getVideoPlaybackQuality();
      var dropped = q.droppedVideoFrames || 0;
      var total = q.totalVideoFrames || 1;
      var corrupted = q.corruptedVideoFrames || 0;
      var dropPct = ((dropped / total) * 100).toFixed(1);
      
      // Get current quality from player
      var player = document.querySelector('#movie_player') || document.querySelector('.html5-video-player');
      var qualityLabel = 'unknown';
      var bitrate = 0;
      var codec = 'avc1';
      
      if (player && player.getPlaybackQuality) {
        qualityLabel = player.getPlaybackQuality();
      }
      
      // Try to get bitrate from video element
      if (v.currentSrc) {
        // We can't directly get bitrate, but we can estimate from buffered data rate
        // or use the player's stats if available
      }
      
      var statsHtml = '';
      if (qualityLabel) {
        statsHtml += '<span class="qp-q">' + qualityLabel.toUpperCase() + '</span>';
      }
      if (v.videoWidth && v.videoHeight) {
        statsHtml += '<span class="qp-res">' + v.videoWidth + 'x' + v.videoHeight + '</span>';
      }
      if (dropped > 0) {
        statsHtml += '<span class="qp-drop" style="color:#ef4444">▼' + dropPct + '%</span>';
      }
      if (corrupted > 0) {
        statsHtml += '<span class="qp-corrupt" style="color:#f59e0b">⚠' + corrupted + '</span>';
      }
      
      el.innerHTML = statsHtml;
      el.style.display = statsHtml ? 'flex' : 'none';
    } catch (e) {
      el.style.display = 'none';
    }
  }
  
  // Audio meter visualization using Web Audio API analyser
  function updateAudioMeter(meterEl) {
    if (!audioAnalyser) return;
    var bufferLength = audioAnalyser.frequencyBinCount;
    var dataArray = new Uint8Array(bufferLength);
    audioAnalyser.getByteFrequencyData(dataArray);
    
    // Create bars for frequency bands (bass, mid, treble)
    var numBars = 24;
    var barWidth = Math.max(2, Math.floor(300 / numBars));
    
    // Clear and recreate bars
    meterEl.innerHTML = '';
    meterEl.style.width = (numBars * (barWidth + 2)) + 'px';
    
    for (var i = 0; i < numBars; i++) {
      // Map frequency bins to bars (logarithmic spacing)
      var binIndex = Math.floor(Math.pow(i / numBars, 1.5) * bufferLength);
      var value = dataArray[binIndex] || 0;
      var height = Math.max(2, Math.floor((value / 255) * 22));
      
      var bar = document.createElement('div');
      bar.style.cssText = 
        'width:' + barWidth + 'px;' +
        'height:' + height + 'px;' +
        'background:linear-gradient(0deg, #a855f7, #7c3aed);' +
        'border-radius:' + Math.floor(barWidth/2) + 'px;' +
        'transition:height 0.05s ease-out;' +
        'opacity:' + (0.3 + (value / 255) * 0.7);
      meterEl.appendChild(bar);
    }
    }
  }
  
  // ========== VISUALIZER MODES ==========
  function drawVisualizer(canvas, mode) {
    if (!audioAnalyser) return;
    
    var bufferLength = audioAnalyser.frequencyBinCount;
    var freqData = new Uint8Array(bufferLength);
    var timeData = new Uint8Array(audioAnalyser.fftSize);
    audioAnalyser.getByteFrequencyData(freqData);
    audioAnalyser.getByteTimeDomainData(timeData);
    
    var ctx = canvas.getContext('2d');
    var w = canvas.width;
    var h = canvas.height;
    ctx.clearRect(0, 0, w, h);
    
    // Set up gradient
    var gradient = ctx.createLinearGradient(0, 0, 0, h);
    gradient.addColorStop(0, '#a855f7');
    gradient.addColorStop(0.5, '#7c3aed');
    gradient.addColorStop(1, '#4c1d95');
    
    if (mode === 'bars') {
      drawBarsVisualizer(ctx, freqData, w, h, gradient);
    } else if (mode === 'waveform') {
      drawWaveformVisualizer(ctx, timeData, w, h, gradient);
    } else if (mode === 'circular') {
      drawCircularVisualizer(ctx, freqData, w, h, gradient);
    }
  }
  
  function drawBarsVisualizer(ctx, freqData, w, h, gradient) {
    var numBars = 64;
    var barWidth = w / numBars;
    var spacing = 1;
    
    for (var i = 0; i < numBars; i++) {
      // Logarithmic frequency mapping
      var binIndex = Math.floor(Math.pow(i / numBars, 1.3) * freqData.length);
      var value = freqData[binIndex] || 0;
      var barHeight = (value / 255) * h * 0.9;
      
      var x = i * (barWidth + spacing);
      var y = h - barHeight;
      
      ctx.fillStyle = gradient;
      ctx.fillRect(x, y, barWidth - spacing, barHeight);
      
      // Mirror effect (reflection)
      var reflectionHeight = barHeight * 0.3;
      var reflectionGradient = ctx.createLinearGradient(0, h, 0, h - reflectionHeight);
      reflectionGradient.addColorStop(0, 'rgba(168,85,247,0.2)');
      reflectionGradient.addColorStop(1, 'rgba(168,85,247,0)');
      ctx.fillStyle = reflectionGradient;
      ctx.fillRect(x, h, barWidth - spacing, -reflectionHeight);
    }
  }
  
  function drawWaveformVisualizer(ctx, timeData, w, h, gradient) {
    var centerY = h / 2;
    var amplitude = h * 0.4;
    
    ctx.beginPath();
    ctx.moveTo(0, centerY);
    
    var step = w / timeData.length;
    for (var i = 0; i < timeData.length; i++) {
      var value = (timeData[i] - 128) / 128; // -1 to 1
      var x = i * step;
      var y = centerY + value * amplitude;
      ctx.lineTo(x, y);
    }
    
    // Fill area under waveform
    ctx.lineTo(w, centerY);
    ctx.lineTo(0, centerY);
    ctx.closePath();
    
    var fillGradient = ctx.createLinearGradient(0, centerY - amplitude, 0, centerY + amplitude);
    fillGradient.addColorStop(0, 'rgba(168,85,247,0.3)');
    fillGradient.addColorStop(0.5, 'rgba(124,58,237,0.2)');
    fillGradient.addColorStop(1, 'rgba(76,29,149,0.1)');
    ctx.fillStyle = fillGradient;
    ctx.fill();
    
    // Draw waveform line
    ctx.beginPath();
    ctx.moveTo(0, centerY);
    for (var i = 0; i < timeData.length; i++) {
      var value = (timeData[i] - 128) / 128;
      var x = i * step;
      var y = centerY + value * amplitude;
      ctx.lineTo(x, y);
    }
    ctx.strokeStyle = '#a855f7';
    ctx.lineWidth = 2;
    ctx.stroke();
  }
  
  function drawCircularVisualizer(ctx, freqData, w, h, gradient) {
    var centerX = w / 2;
    var centerY = h / 2;
    var radius = Math.min(w, h) / 2 - 10;
    var numBars = 64;
    
    // Draw circular frequency bars
    for (var i = 0; i < numBars; i++) {
      var binIndex = Math.floor(Math.pow(i / numBars, 1.3) * freqData.length);
      var value = freqData[binIndex] || 0;
      var barLength = (value / 255) * radius * 0.7;
      
      var angle = (i / numBars) * Math.PI * 2 - Math.PI / 2;
      var innerRadius = radius * 0.3;
      var outerRadius = innerRadius + barLength;
      
      var x1 = centerX + Math.cos(angle) * innerRadius;
      var y1 = centerY + Math.sin(angle) * innerRadius;
      var x2 = centerX + Math.cos(angle) * outerRadius;
      var y2 = centerY + Math.sin(angle) * outerRadius;
      
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      
      var barGradient = ctx.createLinearGradient(x1, y1, x2, y2);
      barGradient.addColorStop(0, '#a855f7');
      barGradient.addColorStop(1, '#4c1d95');
      ctx.strokeStyle = barGradient;
      ctx.lineWidth = Math.max(2, w / 60);
      ctx.lineCap = 'round';
      ctx.stroke();
    }
    
    // Draw center circle
    ctx.beginPath();
    ctx.arc(centerX, centerY, radius * 0.25, 0, Math.PI * 2);
    var circleGradient = ctx.createRadialGradient(centerX, centerY, 0, centerX, centerY, radius * 0.25);
    circleGradient.addColorStop(0, 'rgba(168,85,247,0.3)');
    circleGradient.addColorStop(1, 'rgba(124,58,237,0.1)');
    ctx.fillStyle = circleGradient;
    ctx.fill();
  }
  
  function toggleOverlay() {
    if (overlayVisible) { hideOverlay(); } else { showOverlay(); }
  }

  function showOverlay() {
    if (overlayVisible) return;
    overlayVisible = true;
    try {
      var url = getDashboardUrl();
      var np = getNowPlaying();
      var videoUrl = np ? getVideoUrl(np.id) : null;
      var timestampUrl = (np && np.currentTime > 0) ? getTimestampUrl(np.id, np.currentTime) : null;
      var queueUrls = queue.length > 1 ? getQueuePreviewUrls(5) : [];
      
      overlayEl = document.createElement('div');
      overlayEl.id = 'th-overlay';
      overlayEl.style.cssText = 'position:fixed;top:0;left:0;width:100vw;height:100vh;' +
        'z-index:2147483647;background:rgba(15,23,42,0.95);color:#fff;' +
        'font:14px system-ui,sans-serif;display:flex;flex-direction:column;align-items:center;' +
        'justify-content:center;padding:24px;pointer-events:auto;overflow-y:auto;';
      
      // Create canvas for dashboard QR
      var dashCanvas = document.createElement('canvas');
      dashCanvas.id = 'overlay-qr-dash';
      dashCanvas.style.cssText = 'background:#fff;padding:6px;border-radius:8px;box-shadow:0 8px 32px rgba(0,0,0,0.4)';
      renderQRCanvas(dashCanvas, url, { cellSize: 10, margin: 2, logo: qrLogo, logoSize: 0.15 });
      
      // Create canvas for video QR if playing
      var videoCanvas = null;
      if (videoUrl) {
        videoCanvas = document.createElement('canvas');
        videoCanvas.id = 'overlay-qr-video';
        videoCanvas.style.cssText = 'background:#fff;padding:6px;border-radius:8px;box-shadow:0 8px 32px rgba(0,0,0,0.4)';
        renderQRCanvas(videoCanvas, videoUrl, { cellSize: 10, margin: 2, logo: qrLogo, logoSize: 0.15 });
      }
      
      // Create canvas for timestamp QR if playing
      var timestampCanvas = null;
      if (timestampUrl) {
        timestampCanvas = document.createElement('canvas');
        timestampCanvas.id = 'overlay-qr-timestamp';
        timestampCanvas.style.cssText = 'background:#fff;padding:6px;border-radius:8px;box-shadow:0 8px 32px rgba(0,0,0,0.4)';
        renderQRCanvas(timestampCanvas, timestampUrl, { cellSize: 10, margin: 2, logo: qrLogo, logoSize: 0.15 });
      }
      
      overlayEl.innerHTML =
        '<div style="background:rgba(255,255,255,0.08);backdrop-filter:blur(16px);' +
        'border:1px solid rgba(255,255,255,0.14);border-radius:20px;padding:28px;max-width:600px;pointer-events:auto;width:100%;box-sizing:border-box">' +
        '<div style="text-align:center;margin-bottom:16px">' +
        '<div style="font-size:1.1rem;color:#94a3b8;margin-bottom:8px">TubeHaus Control</div>' +
        '<div style="font-size:1rem;color:#e2e8f0;margin-bottom:12px">Scan to open the control dashboard on your phone:</div>' +
        '<div id="overlay-qr-dash-container"></div>' +
        '<div style="font-size:0.85rem;color:#64748b;margin-top:12px;word-break:break-all">' + url + '</div>' +
        '<button id="copy-dash-url" style="margin-top:12px;padding:8px 16px;border-radius:8px;border:1px solid rgba(255,255,255,0.2);background:rgba(168,85,247,0.2);color:#fff;cursor:pointer;font-size:0.85rem">Copy Dashboard URL</button>' +
        '</div>' +
        
        (videoUrl ? 
        '<div style="margin-top:24px;padding-top:24px;border-top:1px solid rgba(255,255,255,0.1)">' +
        '<div style="font-size:0.9rem;color:#94a3b8;margin-bottom:12px">Current Video Link</div>' +
        '<div style="display:flex;flex-direction:column;align-items:center;gap:8px">' +
        '<div id="overlay-qr-video-container"></div>' +
        '<button id="copy-video-url" style="padding:8px 16px;border-radius:8px;border:1px solid rgba(255,255,255,0.2);background:rgba(255,255,255,0.1);color:#fff;cursor:pointer;font-size:0.85rem">Copy Video URL</button>' +
        '<div style="font-size:0.7rem;color:#64748b;word-break:break-all;max-width:400px;text-align:center">' + videoUrl + '</div>' +
        '</div></div>' : '') +
        
        (timestampUrl ?
        '<div style="margin-top:24px;padding-top:24px;border-top:1px solid rgba(255,255,255,0.1)">' +
        '<div style="font-size:0.9rem;color:#94a3b8;margin-bottom:12px">Share Current Timestamp (' + fmtTime(np.currentTime || 0) + ')</div>' +
        '<div style="display:flex;flex-direction:column;align-items:center;gap:8px">' +
        '<div id="overlay-qr-timestamp-container"></div>' +
        '<button id="copy-timestamp-url" style="padding:8px 16px;border-radius:8px;border:1px solid rgba(255,255,255,0.2);background:rgba(168,85,247,0.15);color:#fff;cursor:pointer;font-size:0.85rem">Copy Timestamp URL</button>' +
        '<div style="font-size:0.7rem;color:#64748b;word-break:break-all;max-width:400px;text-align:center">' + timestampUrl + '</div>' +
        '</div></div>' : '') +
        
        (queueUrls.length > 1 ?
        '<div style="margin-top:24px;padding-top:24px;border-top:1px solid rgba(255,255,255,0.1)">' +
        '<div style="font-size:0.9rem;color:#94a3b8;margin-bottom:12px">Up Next Queue Preview</div>' +
        '<div id="overlay-qr-queue-container" style="display:flex;flex-direction:column;align-items:center;gap:8px"></div>' +
        '</div>' : '') +
        
        '<div style="display:grid;grid-template-columns:repeat(3, 110px);gap:16px;margin-top:20px;pointer-events:auto">' +
        '<button onclick="window.dispatchEvent(new KeyboardEvent(\"keydown\",{key:\"ArrowUp\"}))" style="width:100%;padding:12px;border-radius:10px;border:1px solid rgba(255,255,255,0.24);background:rgba(255,255,255,0.10);color:#e2e8f0;cursor:pointer;font-size:1rem">▲ Up</button>' +
        '<button onclick="window.dispatchEvent(new KeyboardEvent(\"keydown\",{key:\"ArrowLeft\"}))" style="width:100%;padding:12px;border-radius:10px;border:1px solid rgba(255,255,255,0.24);background:rgba(255,255,255,0.10);color:#e2e8f0;cursor:pointer;font-size:1rem">◀ Left</button>' +
        '<button onclick="window.dispatchEvent(new KeyboardEvent(\"keydown\",{key:\"Enter\"}))" style="width:100%;padding:12px;border-radius:10px;border:1px solid rgba(255,255,255,0.24);background:rgba(168,85,247,0.20);color:#fff;cursor:pointer;font-size:1rem">✓ Select</button>' +
        '<button onclick="window.dispatchEvent(new KeyboardEvent(\"keydown\",{key:\"ArrowRight\"}))" style="width:100%;padding:12px;border-radius:10px;border:1px solid rgba(255,255,255,0.24);background:rgba(255,255,255,0.10);color:#e2e8f0;cursor:pointer;font-size:1rem">Right ▶</button>' +
        '<button onclick="window.dispatchEvent(new KeyboardEvent(\"keydown\",{key:\"ArrowDown\"}))" style="width:100%;padding:12px;border-radius:10px;border:1px solid rgba(255,255,255,0.24);background:rgba(255,255,255,0.10);color:#e2e8f0;cursor:pointer;font-size:1rem">▼ Down</button>' +
        '<button onclick="window.dispatchEvent(new KeyboardEvent(\"keydown\",{key:\"b\"}))" style="width:100%;padding:12px;border-radius:10px;border:1px solid rgba(255,255,255,0.24);background:rgba(255,255,255,0.10);color:#e2e8f0;cursor:pointer;font-size:1rem">Browse</button>' +
        '<button onclick="window.dispatchEvent(new KeyboardEvent(\"keydown\",{key:\"m\"}))" style="width:100%;padding:12px;border-radius:10px;border:1px solid rgba(255,255,255,0.24);background:rgba(255,255,255,0.10);color:#e2e8f0;cursor:pointer;font-size:1rem">Mute</button>' +
        '<button onclick="window.dispatchEvent(new KeyboardEvent(\"keydown\",{key:\" \"}))" style="width:100%;padding:12px;border-radius:10px;border:1px solid rgba(255,255,255,0.24);background:rgba(255,255,255,0.10);color:#e2e8f0;cursor:pointer;font-size:1rem">Play/Pause</button>' +
        '<button onclick="window.dispatchEvent(new KeyboardEvent(\"keydown\",{key:\"q\"}))" style="width:100%;padding:12px;border-radius:10px;border:1px solid rgba(255,255,255,0.24);background:rgba(239,68,68,0.20);color:#fff;cursor:pointer;font-size:1rem">Close</button>' +
        '</div>' +
        '<div style="margin-top:16px;font-size:0.8rem;color:#64748b">Press Q to close</div>' +
        '</div>';
      
      (document.body || document.documentElement).appendChild(overlayEl);
      
      // Append canvases after DOM insertion
      setTimeout(function() {
        var dashContainer = document.getElementById('overlay-qr-dash-container');
        if (dashContainer && dashCanvas) dashContainer.appendChild(dashCanvas);
        
        var copyDashBtn = document.getElementById('copy-dash-url');
        if (copyDashBtn) {
          copyDashBtn.onclick = function() {
            navigator.clipboard.writeText(url).then(function() {
              copyDashBtn.textContent = 'Copied!';
              copyDashBtn.style.background = 'rgba(168,85,247,0.4)';
              setTimeout(function() {
                copyDashBtn.textContent = 'Copy Dashboard URL';
                copyDashBtn.style.background = 'rgba(168,85,247,0.2)';
              }, 1500);
            });
          };
        }
        
        if (videoCanvas) {
          var videoContainer = document.getElementById('overlay-qr-video-container');
          if (videoContainer) videoContainer.appendChild(videoCanvas);
          
          var copyVideoBtn = document.getElementById('copy-video-url');
          if (copyVideoBtn) {
            copyVideoBtn.onclick = function() {
              navigator.clipboard.writeText(videoUrl).then(function() {
                copyVideoBtn.textContent = 'Copied!';
                copyVideoBtn.style.background = 'rgba(168,85,247,0.3)';
                setTimeout(function() {
                  copyVideoBtn.textContent = 'Copy Video URL';
                  copyVideoBtn.style.background = 'rgba(255,255,255,0.1)';
                }, 1500);
              });
            };
          }
        }
        
        if (timestampCanvas) {
          var tsContainer = document.getElementById('overlay-qr-timestamp-container');
          if (tsContainer) tsContainer.appendChild(timestampCanvas);
          
          var copyTsBtn = document.getElementById('copy-timestamp-url');
          if (copyTsBtn) {
            copyTsBtn.onclick = function() {
              navigator.clipboard.writeText(timestampUrl).then(function() {
                copyTsBtn.textContent = 'Copied!';
                copyTsBtn.style.background = 'rgba(168,85,247,0.3)';
                setTimeout(function() {
                  copyTsBtn.textContent = 'Copy Timestamp URL';
                  copyTsBtn.style.background = 'rgba(168,85,247,0.15)';
                }, 1500);
              });
            };
          }
        }
        
        if (queueUrls.length > 1) {
          var queueContainer = document.getElementById('overlay-qr-queue-container');
          if (queueContainer) renderBatchQRCodes(queueContainer, queueUrls, { canvasMaxPx: 100 });
        }
      }, 0);
      
    } catch (e) {}
  }

  function hideOverlay() {
    overlayVisible = false;
    try {
      if (overlayEl && overlayEl.parentNode) overlayEl.parentNode.removeChild(overlayEl);
      overlayEl = null;
    } catch (e) {}
  }

  function showHelp() {
    if (helpEl) {
      helpEl.style.opacity = helpEl.style.opacity === '1' ? '0' : '1';
      return;
    }
    try {
      var helpEl = document.getElementById('th-help');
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
        '<tr><td style="padding:6px 0;color:#94a3b8">b</td><td style="padding:6px 0;text-align:right">Browse YouTube (trending/popular/search)</td></tr>' +
        '<tr><td style="padding:6px 0;color:#94a3b8">s (in browse)</td><td style="padding:6px 0;text-align:right">Search YouTube</td></tr>' +
        '<tr><td style="padding:6px 0;color:#94a3b8">? or h</td><td style="padding:6px 0;text-align:right">Toggle this help</td></tr>' +
        '<tr><td style="padding:6px 0;color:#94a3b8">q</td><td style="padding:6px 0;text-align:right">Toggle QR code + controls overlay</td></tr>' +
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

    applySettings();
  injectFullscreenStyle();
  setQuality();
  drawNowPlayingQR(); // draw QR once on init
  showOverlay(); // always show the QR + control overlay so channels can be configured by scanning
  
  // Enable TV mode for spatial navigation
  enableTVMode();
  
  applyRemoteSettings(function () {
    loadStored();
    loadSponsorBlockSetting();
    setTimeout(check, 500);
    scheduleCheck();
    setInterval(pollBridge, 3000);
    setInterval(syncVolumeToCEC, 5000);
    setInterval(syncNowPlayingToCEC, 5000);
    setInterval(applyRemoteSettings, 30000);
    setInterval(updateNowPlayingBar, 1000); // update now-playing bar every second
    addEventListener('keydown', handleKey);
    function backgroundFetch() {
      if (!queue.length) fetchQueue();
      setInterval(function () { fetchQueue(); }, MAX_AGE);
    }
    if (window.requestIdleCallback) requestIdleCallback(backgroundFetch, { timeout: 3000 });
    else setTimeout(backgroundFetch, 3000);

    // ========== History Sync to Control Server ==========
    var historySyncTimer = null;
    function syncHistoryToControl() {
      try {
        var hist = loadPlaybackHistory();
        if (hist.length === 0) return;
        // Only sync recent entries (last 50) to avoid large payloads
        var toSync = hist.slice(0, 50);
        fetch('http://localhost:8766/api/history/sync', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(toSync),
          keepalive: true
        }).catch(function() {});
      } catch (e) {}
    }
    
    // Sync every 30 seconds
    historySyncTimer = setInterval(syncHistoryToControl, 30000);
    // Initial sync after 10 seconds
    setTimeout(syncHistoryToControl, 10000);

    addEventListener('load', function () { setTimeout(check, 1000); });

    setTimeout(function () { location.reload(); }, 60 * 60 * 1000);
  });
})();
