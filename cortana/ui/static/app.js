/* The window: talks to Cortana over a WebSocket and keeps the page in step
   with her state. Open the page with ?demo to see the states cycle without
   the assistant running (used for screenshots and the README). */
(function () {
  'use strict';

  var $ = function (id) { return document.getElementById(id); };
  var body = document.body, said = $('said'), you = $('you'), tool = $('tool');
  var LABELS = { booting: 'INITIALISING', idle: 'STANDBY', listening: 'LISTENING', thinking: 'PROCESSING',
                 speaking: 'SPEAKING', confirm: 'AWAITING CONFIRMATION', offline: 'LINK LOST' };
  var TOOL_NAMES = { open_app: 'launching app', close_app: 'closing app', browse: 'opening browser',
    web_answer: 'querying the net', get_weather: 'reading weather', system_status: 'scanning system',
    media: 'media control', computer: 'system control', clipboard: 'clipboard', files: 'file system',
    delete_file: 'recycle bin', reminders: 'scheduling', notes: 'notes', memory: 'memory core',
    calculate: 'calculating', get_datetime: 'chronometer' };

  var params = new URLSearchParams(location.search);
  var token = params.get('t'), demo = params.has('demo') || !token;
  var ws = null, retry = 0, state = 'booting';

  function setState(s) {
    state = s; body.dataset.state = s; $('stateLabel').textContent = LABELS[s] || s.toUpperCase();
    window.Holo.set(s);
    if (s !== 'confirm') hideConfirm();
  }
  function caption(role, text) {
    if (role === 'user') { you.textContent = text; return; }
    said.textContent = text; said.classList.remove('fresh'); void said.offsetWidth; said.classList.add('fresh');
  }
  var toolTimer = 0;
  function showTool(name, status) {
    clearTimeout(toolTimer);
    tool.innerHTML = '<b>›</b> ' + (TOOL_NAMES[name] || name.replace(/_/g, ' ')) +
      (status === 'error' ? ' · failed' : status === 'declined' ? ' · denied' : '');
    tool.classList.add('on');
    toolTimer = setTimeout(function () { tool.classList.remove('on'); }, status === 'running' ? 6000 : 1800);
  }

  /* --------------------------------------------------------- confirmation */
  var confirmTick = 0;
  function showConfirm(prompt) {
    $('confirmText').textContent = prompt; $('confirm').hidden = false; $('form').hidden = true;
    var t0 = Date.now(), total = 15000, bar = $('confirmBar');
    clearInterval(confirmTick);
    confirmTick = setInterval(function () {
      var left = Math.max(0, total - (Date.now() - t0));
      $('confirmTime').textContent = Math.ceil(left / 1000);
      bar.style.transform = 'scaleX(' + (left / total).toFixed(3) + ')';
      if (!left) clearInterval(confirmTick);
    }, 100);
    setTimeout(function () { $('deny').focus(); }, 50);         // safe default under the keyboard
  }
  function hideConfirm() { clearInterval(confirmTick); $('confirm').hidden = true; $('form').hidden = false; }
  function answer(ok) { send({ type: 'confirm', ok: ok }); hideConfirm(); }
  $('allow').addEventListener('click', function () { answer(true); });
  $('deny').addEventListener('click', function () { answer(false); });

  /* --------------------------------------------------------- input */
  $('form').addEventListener('submit', function (e) {
    e.preventDefault();
    var v = $('text').value.trim(); if (!v) return;
    $('text').value = ''; send({ type: 'text', text: v });
    if (demo) { caption('user', v); runDemo([['thinking', 'Thinking about “' + v + '”…', 1600], ['speaking', 'In the demo I only pretend. Run me locally to really ask.', 3200], ['idle', null, 0]]); }
  });
  $('mic').addEventListener('click', function () { send({ type: 'talk' }); if (demo) runDemo([['listening', null, 2600], ['idle', null, 0]]); });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') { send({ type: 'stop' }); if (!$('confirm').hidden) answer(false); }
  });

  var toastTimer = 0;
  function toast(text) {
    var el = $('toast'); el.textContent = text; el.hidden = false;
    clearTimeout(toastTimer); toastTimer = setTimeout(function () { el.hidden = true; }, 9000);
  }

  /* --------------------------------------------------------- socket */
  function send(msg) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(msg)); }
  function connect() {
    ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws?t=' + encodeURIComponent(token));
    ws.onopen = function () { retry = 0; };
    ws.onmessage = function (e) {
      var m; try { m = JSON.parse(e.data); } catch (_) { return; }
      switch (m.type) {
        case 'hello':
          if (!m.voice) { body.classList.add('no-voice'); $('text').placeholder = 'Type to Cortana'; }
          (m.history || []).forEach(function (h) { caption(h.role, h.text); });
          setState(m.state); break;
        case 'state': setState(m.state); break;
        case 'level': window.Holo.level(m.v); break;
        case 'transcript': caption(m.role, m.text); break;
        case 'tool': showTool(m.name, m.status); break;
        case 'confirm': showConfirm(m.prompt); break;
        case 'confirm_done': hideConfirm(); break;
        case 'toast': toast(m.text); break;
      }
    };
    ws.onclose = function (e) {
      if (e.code === 4403) { setState('offline'); caption('cortana', 'This window isn’t authorised. Use the link Cortana printed.'); return; }
      setState('offline');
      setTimeout(connect, Math.min(8000, 500 * Math.pow(2, retry++)));
    };
  }

  /* --------------------------------------------------------- demo */
  var demoTimer = 0, demoLevel = 0;
  function runDemo(steps, loop) {
    clearTimeout(demoTimer);
    var i = 0;
    (function next() {
      var s = steps[i++ % steps.length];
      if (!loop && i > steps.length) return;
      setState(s[0]); if (s[1]) caption(s[0] === 'listening' ? 'user' : 'cortana', s[1]);
      if (s[0] === 'confirm') showConfirm(s[1]);
      if (s[3]) showTool(s[3], 'running');
      if (s[2]) demoTimer = setTimeout(next, s[2]);
    })();
  }
  if (demo) {
    $('hint').textContent = 'Demo · she runs locally on your PC';
    var only = params.get('state');
    (function levels() {                       // fake voice: syllables for speaking, noise for listening
      var t = performance.now() / 1000;
      if (state === 'speaking') demoLevel = Math.max(0, Math.sin(t * 13) * .5 + Math.sin(t * 5.3) * .35 + .25);
      else if (state === 'listening' || state === 'confirm') demoLevel = Math.max(0, Math.sin(t * 9) * .4 + Math.sin(t * 2.1) * .3 + .1);
      else demoLevel = 0;
      window.Holo.level(demoLevel); requestAnimationFrame(levels);
    })();
    if (only) {
      var texts = { idle: 'Projection online.', listening: 'open spotify and play something calm',
        thinking: 'Give me a second.', speaking: 'Good afternoon. It’s 31 degrees in Pune, clear skies all day.',
        confirm: 'Close Chrome (14 processes)? Unsaved work there could be lost.' };
      setTimeout(function () {
        setState(only);
        if (only === 'listening') caption('user', texts.listening); else if (only !== 'confirm') caption('cortana', texts[only]);
        if (only === 'confirm') { caption('user', 'close chrome'); caption('cortana', 'Close Chrome? Say yes or no.'); showConfirm(texts.confirm); }
        if (only === 'thinking') { caption('user', 'what’s the weather like?'); showTool('get_weather', 'running'); }
      }, +(params.get('delay') || 2800));
    } else {
      runDemo([
        ['idle', 'Projection online.', 4200],
        ['listening', 'cortana, what’s the weather like?', 2600],
        ['thinking', null, 2400, 'get_weather'],
        ['speaking', 'Thirty-one degrees in Pune and clear all day. Good day for a walk.', 4200],
        ['idle', null, 3000],
        ['listening', 'close chrome', 1800],
        ['confirm', 'Close Chrome (14 processes)? Unsaved work there could be lost.', 4800],
        ['speaking', 'Okay, I’ll leave it open.', 2400]
      ], true);
    }
  } else {
    connect();
  }
})();
