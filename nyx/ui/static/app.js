/* The window: talks to Nyx over a WebSocket and keeps the page in step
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
  var desktop = window.nyxDesktop || null;                // running as the desktop overlay (desktop/main.js)
  if (desktop || params.has('overlay')) body.classList.add('overlay');
  if (desktop) body.classList.add('desktop', 'vanished');     // hidden until she's needed

  // Desktop mode: she materialises when she's working and fades away a little
  // after she's done. Showing her never takes focus from what you're doing.
  var away = 0, engaged = false;
  // She shows up only when asked: you type or talk to her, or a reminder you
  // set goes off. Booting, her startup greeting and background work stay invisible.
  function engage() { engaged = true; presence(state); }
  function presence(s) {
    if (!desktop) return;
    clearTimeout(away);
    if (s === 'listening' || s === 'confirm') engaged = true;
    if (engaged && s !== 'idle' && s !== 'offline' && s !== 'booting') {
      desktop.visible(true);
      if (body.classList.contains('vanished') && window.Holo.appear) window.Holo.appear();
      requestAnimationFrame(function () { body.classList.remove('vanished'); });
    } else {
      away = setTimeout(function () {
        body.classList.add('vanished');
        away = setTimeout(function () { desktop.visible(false); engaged = false; }, 600);
      }, 2500);
    }
  }
  var token = params.get('t'), demo = params.has('demo') || !token;
  var ws = null, retry = 0, state = 'booting';

  function setState(s) {
    state = s; body.dataset.state = s; $('stateLabel').textContent = LABELS[s] || s.toUpperCase();
    window.Holo.set(s);
    presence(s);
    if (s !== 'confirm') hideConfirm();
  }
  function named(n) {              // her name, as set on this PC (NYX_NAME)
    document.title = n;
    document.querySelectorAll('[data-tpl]').forEach(function (el) {
      el.dataset.tpl.replace(/\{n\}/g, n).replace(/\{N\}/g, n.toUpperCase()).split(';').forEach(function (pair) {
        var i = pair.indexOf(':'), a = pair.slice(0, i), v = pair.slice(i + 1);
        if (a === 'text') el.textContent = v; else el.setAttribute(a, v);
      });
    });
  }
  function caption(role, text) {
    if (role === 'user') { you.textContent = text; return; }
    said.textContent = text; said.classList.remove('fresh'); void said.offsetWidth; said.classList.add('fresh');
    if (window.Holo.say) window.Holo.say(text);
    hush();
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

  /* --------------------------------------------------------- overlay */
  // The overlay window lets clicks through to the desktop, except over her
  // and over her controls. The speech bubble fades out when she's quiet.
  var interactive = false, quietTimer = 0;
  function setInteractive(on) {
    if (on === interactive) return;
    interactive = on; body.classList.toggle('hovering', on);
    if (desktop) desktop.interactive(on);
  }
  if (body.classList.contains('overlay')) {
    document.addEventListener('mousemove', function (e) {
      var el = document.elementFromPoint(e.clientX, e.clientY);
      var onUi = el && el.closest && el.closest('.talk, .input, .confirm, .overlay-controls, .toast');
      var onHer = window.Holo.hit && window.Holo.hit(e.clientX, e.clientY);
      setInteractive(!!(onUi || onHer) || document.activeElement === $('text'));
    });
    document.addEventListener('mouseleave', function () { if (document.activeElement !== $('text')) setInteractive(false); });
    $('holo3') && $('holo3').addEventListener('click', function () {});
    document.querySelector('.stage').addEventListener('click', function (e) {
      if (window.Holo.hit && window.Holo.hit(e.clientX, e.clientY)) { send({ type: 'talk' }); }
    });
    $('closeBtn').addEventListener('click', function () { if (desktop) desktop.quit(); else window.close(); });
  }
  function hush() {
    if (!body.classList.contains('overlay')) return;
    clearTimeout(quietTimer);
    document.querySelector('.talk').classList.remove('quiet');
    quietTimer = setTimeout(function () {
      if (state === 'idle') document.querySelector('.talk').classList.add('quiet');
    }, 9000);
  }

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
          if (m.name) named(m.name);
          if (!m.voice) { body.classList.add('no-voice'); $('text').placeholder = 'Type to ' + (m.name || 'Nyx'); }
          (m.history || []).forEach(function (h) { caption(h.role, h.text); });
          setState(m.state); break;
        case 'state': setState(m.state); break;
        case 'level': window.Holo.level(m.v); break;
        case 'transcript': if (m.role === 'user') engage(); caption(m.role, m.text); break;
        case 'tool':
          showTool(m.name, m.status);
          if (m.status === 'running' && /^(open_app|browse|files|window|browser_tab|play|message|settings)$/.test(m.name) && window.Holo.handoff) window.Holo.handoff();
          break;
        case 'confirm': showConfirm(m.prompt); break;
        case 'confirm_done': hideConfirm(); break;
        case 'toast': engage(); toast(m.text); break;
      }
    };
    ws.onclose = function (e) {
      if (e.code === 4403) { setState('offline'); caption('nyx', 'This window isn’t authorised. Use the link printed in the terminal.'); return; }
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
      setState(s[0]); if (s[1]) caption(s[0] === 'listening' ? 'user' : 'nyx', s[1]);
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
        if (only === 'listening') caption('user', texts.listening); else if (only !== 'confirm') caption('nyx', texts[only]);
        if (only === 'confirm') { caption('user', 'close chrome'); caption('nyx', 'Close Chrome? Say yes or no.'); showConfirm(texts.confirm); }
        if (only === 'thinking') { caption('user', 'what’s the weather like?'); showTool('get_weather', 'running'); }
      }, +(params.get('delay') || 2800));
    } else {
      runDemo([
        ['idle', 'Projection online.', 4200],
        ['listening', 'nyx, what’s the weather like?', 2600],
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
