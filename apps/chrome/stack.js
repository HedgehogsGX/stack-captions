// This isolated world lives only for the current document. No server or saved history.
(() => {
  if (globalThis.stackCaptions) return;
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  let mark, panel, running, timer;

  function clock(t) {
    const ms = Math.round(t * 1000);
    const pad = x => String(x).padStart(2, '0');
    return `${pad(Math.floor(ms / 60000))}:${pad(Math.floor(ms / 1000) % 60)}.${String(ms % 1000).padStart(3, '0')}`;
  }

  function seconds(text) {
    text = text.trim().replace(',', '.');
    const parts = text.split(':').map(Number);
    if (!/^(?:\d+:){0,2}\d+(?:\.\d+)?$/.test(text) || parts.slice(1).some(v => v >= 60)) {
      throw Error('Enter both times in seconds, M:SS or H:MM:SS.');
    }
    return parts.reduce((t, n) => t * 60 + n, 0);
  }

  function player() {
    const videos = [];
    function scan(root) {
      for (const video of root.querySelectorAll('video')) {
        const r = video.getBoundingClientRect();
        const view = video.ownerDocument.defaultView;
        const area = Math.max(0, Math.min(r.right, view.innerWidth) - Math.max(0, r.left)) *
                     Math.max(0, Math.min(r.bottom, view.innerHeight) - Math.max(0, r.top));
        if (area && video.videoWidth && view.getComputedStyle(video).visibility !== 'hidden') {
          videos.push({video, area, playing: !video.paused && !video.ended});
        }
      }
      for (const iframe of root.querySelectorAll('iframe')) {
        if (iframe.contentDocument) scan(iframe.contentDocument);
      }
      for (const node of root.querySelectorAll('*')) if (node.shadowRoot) scan(node.shadowRoot);
    }
    scan(document);
    return videos.sort((a, b) => b.playing - a.playing || b.area - a.area)[0]?.video;
  }

  function clean(text) {
    return text.replace(/<br\s*\/?>/gi, '\n').replace(/<[^>\n]*>|\{\\[^}]*\}/g, '')
      .replace(/&(amp|lt|gt|nbsp|quot|#39);/g, (_, x) => ({amp: '&', lt: '<', gt: '>', nbsp: ' ', quot: '"', '#39': "'"})[x])
      .split('\n').map(line => line.trim()).filter(Boolean);
  }

  function parse(text) {
    const cues = [];
    for (const block of text.replaceAll('\r', '').split(/\n[ \t]*\n+/)) {
      const lines = block.trim().split('\n');
      const i = lines.findIndex(line => line.includes('-->'));
      if (i < 0 || i > 1) continue;
      const m = lines[i].match(/^(\S+)\s+-->\s+(\S+)/);
      if (m) cues.push({startTime: seconds(m[1]), endTime: seconds(m[2]), text: lines.slice(i + 1).join('\n')});
    }
    return cues;
  }

  function select(cues, a, b) {
    const list = [];
    for (const cue of [...cues].sort((x, y) => x.startTime - y.startTime)) {
      const start = Math.max(a, cue.startTime), end = Math.min(b, cue.endTime);
      if (end <= start || !cue.text) continue;
      const lines = clean(cue.text);
      if (!lines.length) continue;
      const prev = list.at(-1);
      if (prev && start === prev.start && end === prev.end) {
        prev.lines.push(...lines.filter(line => !prev.lines.includes(line)));
      } else {
        if (prev && lines.length > 1 && start - prev.end < .12 && prev.lines.at(-1) === lines[0]) lines.shift();
        list.push({start, end, lines});
      }
    }
    return list;
  }

  async function seek(video, time) {
    if (Math.abs(video.currentTime - time) < .001 && video.readyState >= 2 && !video.seeking) return;
    await new Promise((resolve, reject) => {
      const done = () => {
        clearTimeout(timeout);
        video.removeEventListener('seeked', done);
        resolve();
      };
      const timeout = setTimeout(() => {
        video.removeEventListener('seeked', done);
        reject(Error('The player could not seek. Try a buffered, non-live range.'));
      }, 8000);
      video.addEventListener('seeked', done, {once: true});
      video.currentTime = time;
    });
  }

  // Custom players such as YouTube may draw enabled captions in HTML rather
  // than exposing a WebVTT track. Sample this visible text only as a fallback.
  async function visibleCues(video, a, b, progress) {
    const root = video.closest('.html5-video-player, .bpx-player-container, .video-js');
    if (!root) return [];
    if (b - a > 120) throw Error('Select up to two minutes for on-screen captions, or attach an SRT/VTT.');
    const list = [];
    const step = .5;
    let last = '';
    for (let t = a; t < b; t += step) {
      progress(`Reading captions · ${Math.round((t - a) * 100 / (b - a))}%`);
      const end = Math.min(b, t + step);
      await seek(video, (t + end) / 2);
      await wait(140);
      const nodes = root.querySelectorAll('.ytp-caption-window-container .caption-visual-line, .bpx-player-subtitle-panel-text, .vjs-text-track-display .vjs-text-track-cue');
      const text = [...nodes].filter(n => n.getClientRects().length).map(n => n.innerText.trim()).filter(Boolean).join('\n');
      if (text && text === last) list.at(-1).endTime = end;
      else if (text) list.push({startTime: t, endTime: end, text});
      last = text;
    }
    return list;
  }

  function canvas(width, height) {
    const c = document.createElement('canvas');
    c.width = width;
    c.height = height;
    return c.getContext('2d', {alpha: false});
  }

  function rows(ctx, lines) {
    const result = [];
    const cjk = s => /[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]/.test(s);
    const bilingual = lines.some(cjk) && lines.some(s => !cjk(s));
    for (const [i, text] of lines.entries()) {
      const size = i && bilingual ? 28 : cjk(text) ? 41 : 37;
      const font = `500 ${size}px Arial, sans-serif`;
      ctx.font = font;
      let line = '';
      const flush = () => {
        if (line.trim()) result.push({text: line.trim(), font, height: size + 6});
        line = '';
      };
      for (const part of new Intl.Segmenter(undefined, {granularity: 'word'}).segment(text)) {
        const word = part.segment;
        if (ctx.measureText(line + word).width > 1100) flush();
        for (const ch of word) {
          if (ctx.measureText(line + ch).width > 1100) flush();
          line += ch;
        }
      }
      flush();
    }
    return result;
  }

  async function render(video, cues, progress) {
    const w = 1200, h = Math.round(w * video.videoHeight / video.videoWidth);
    const measure = canvas(1, 1);
    let height = 0;
    const panels = cues.map(({start, end, lines}, i) => {
      const text = rows(measure, lines), scene = i ? Math.min(54, Math.round(h * .84)) : h;
      const y = height;
      height += scene + text.reduce((n, row) => n + row.height, 0) - Math.floor(text[0].height / 2) + 4;
      return {y, scene, text, at: (start + end) / 2};
    });
    if (height > 32000) throw Error('This image is too tall. Select a shorter interval.');
    const ctx = canvas(w, height);
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.lineJoin = 'round';
    ctx.lineWidth = 3;
    for (const [i, {y, scene, text, at}] of panels.entries()) {
      progress(`Building panel ${i + 1} of ${panels.length}…`);
      await seek(video, at);
      progress(`Building panel ${i + 1} of ${panels.length}…`);
      const scale = video.videoHeight / h;
      const top = i ? (Math.round(h * .84) - scene) * scale : 0;
      ctx.drawImage(video, 0, top, video.videoWidth, scene * scale, 0, y, w, scene);
      const fade = Math.min(scene, 78), bottom = y + scene;
      const gradient = ctx.createLinearGradient(0, bottom - fade, 0, bottom);
      gradient.addColorStop(0, '#0000');
      gradient.addColorStop(1, '#000a');
      ctx.fillStyle = gradient;
      ctx.fillRect(0, bottom - fade, w, fade);
      ctx.fillStyle = 'white';
      let offset = bottom - text[0].height / 2;
      for (const row of text) {
        ctx.font = row.font;
        ctx.strokeText(row.text, w / 2, offset + row.height / 2);
        ctx.fillText(row.text, w / 2, offset + row.height / 2);
        offset += row.height;
      }
    }
    return new Promise((resolve, reject) => ctx.canvas.toBlob(blob => blob ? resolve(blob) : reject(Error('Unable to encode PNG.'))));
  }

  function close() {
    clearTimeout(timer);
    panel?.remove();
    panel = undefined;
  }

  function view() {
    close();
    panel = document.createElement('div');
    panel.popover = 'manual';
    panel.style.cssText = 'all:initial!important;position:fixed!important;inset:18px 18px auto auto!important;display:block!important;';
    const root = panel.attachShadow({mode: 'closed'});
    const add = (parent, type, text = '') => {
      const node = document.createElement(type);
      node.textContent = text;
      parent.append(node);
      return node;
    };
    add(root, 'style', `
      * {box-sizing:border-box} section {font:14px/1.42 system-ui,sans-serif;color:#1a2624;background:#fbfcfb;width:min(328px,90vw);border:1px solid #d6dedb;border-radius:16px;padding:18px;box-shadow:0 8px 40px #08231b30}
      header,main,footer {display:flex;align-items:center;gap:12px;justify-content:space-between} header {font-size:16px;font-weight:650} header:before {content:'▤';color:#186453;font-size:22px} header span {flex:1}
      main,footer {margin-top:14px} label,p,small {font-size:13px;color:#455c55} p {margin:10px 0 0;overflow-wrap:anywhere} small {display:block;margin-top:12px}
      input,button {font:inherit;border-radius:8px} input {width:100%;margin-top:5px;background:white;border:1px solid #bdcac6;padding:9px;color:#172a24;font-size:15px;font-variant-numeric:tabular-nums}
      button {cursor:pointer;background:none;border:none;color:#186453;font-weight:600;padding:6px 0} button:hover {text-decoration:underline} button[type=submit] {background:#186453;color:white;padding:10px 14px} button:disabled {opacity:.55;cursor:wait} header button {padding:0 4px;font-size:18px} button.attach {font-size:12px;max-width:130px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
    `);
    const box = add(root, 'section'), header = add(box, 'header');
    add(header, 'span', 'Stack Captions');
    const quit = add(header, 'button', '×');
    quit.title = 'Close / cancel';
    quit.onclick = () => { if (running) running.cancel = true; else { mark = null; close(); } };
    for (const name of ['keydown', 'keyup', 'keypress']) box.addEventListener(name, e => {
      e.stopPropagation();
      if (e.key === 'Escape') quit.click();
    });
    document.documentElement.append(panel);
    panel.showPopover();
    return {box, add};
  }

  function notice(text, duration = 0) {
    const {box, add} = view();
    add(box, 'p', text);
    if (duration) timer = setTimeout(close, duration);
  }

  function editor(video, automatic) {
    const {box, add} = view();
    const form = add(box, 'form'), fields = add(form, 'main');
    const start = add(add(fields, 'label', 'Start'), 'input');
    const end = add(add(fields, 'label', 'End'), 'input');
    const time = video.currentTime, source = video.currentSrc, page = location.href.split('#')[0];
    start.value = clock(mark?.time ?? time);
    end.value = mark && time > mark.time ? clock(time) : '';
    end.placeholder = 'MM:SS';
    const footer = add(form, 'footer');
    const attachment = add(footer, 'button', '+ SRT or VTT');
    attachment.type = 'button';
    attachment.className = 'attach';
    const file = add(form, 'input');
    file.type = 'file';
    file.accept = '.srt,.vtt';
    file.hidden = true;
    file.onchange = () => { attachment.textContent = file.files[0]?.name || '+ SRT or VTT'; };
    attachment.onclick = () => file.click();
    const save = add(footer, 'button', 'Download PNG');
    save.type = 'submit';
    const status = add(box, 'small', 'Use seconds, M:SS or H:MM:SS. Playback returns to your position after capture.');
    form.onsubmit = async event => {
      event.preventDefault();
      if (running) return;
      const sameVideo = () => video.isConnected && video.currentSrc === source && page === location.href.split('#')[0];
      const progress = message => {
        if (running.cancel) throw Error('Capture cancelled.');
        if (!sameVideo()) throw Error('Video changed. Open Stack Captions again.');
        status.textContent = message;
      };
      running = {};
      let restore, track, mode, blob;
      try {
        const a = seconds(start.value), b = seconds(end.value);
        if (b <= a) throw Error('End must be later than start.');
        if (!Number.isFinite(video.duration) || b > video.duration + .001) throw Error('Choose a range inside a non-live video.');
        progress('Reading captions…');
        for (const el of form.elements) el.disabled = true;
        const test = canvas(1, 1);
        test.drawImage(video, 0, 0, 1, 1);
        test.getImageData(0, 0, 1, 1);
        restore = {position: video.currentTime, play: !video.paused};
        video.pause();
        let cues;
        if (file.files.length) {
          cues = select(parse(await file.files[0].text()), a, b);
        } else {
          const tracks = [...video.textTracks].filter(t => ['captions', 'subtitles'].includes(t.kind));
          track = tracks.find(t => t.mode === 'showing') || tracks.find(t => t.cues?.length) || tracks[0];
          mode = track?.mode;
          if (mode === 'disabled') {
            track.mode = 'hidden';
            for (let i = 0; i < 25 && !track.cues?.length; ++i) await wait(80);
          }
          cues = select(track?.cues || [], a, b);
          if (!cues.length) cues = select(await visibleCues(video, a, b, progress), a, b);
        }
        if (!cues.length) throw Error('No readable captions. Turn on CC or attach a matching SRT/VTT.');
        blob = await render(video, cues, progress);
        progress('Restoring playback…');
      } catch (error) {
        blob = null;
        status.textContent = error.name === 'SecurityError' ? 'This site blocks frame access. Try a public video link in the desktop app.' : error.message;
      } finally {
        if (mode === 'disabled') track.mode = mode;
        if (restore && sameVideo()) {
          await seek(video, restore.position).catch(() => {});
          if (restore.play) video.play().catch(() => {});
        }
        if (running.cancel) blob = null;
        running = null;
        for (const el of form.elements) el.disabled = false;
      }
      if (blob) {
        mark = null;
        const link = document.createElement('a');
        link.download = `Stack Captions ${Date.now()}.png`;
        link.href = URL.createObjectURL(blob);
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 60000);
        notice('PNG sent to Downloads.', 2800);
      }
    };
    if (automatic) form.requestSubmit();
    else end.focus();
  }

  globalThis.stackCaptions = action => {
    if (running) return;
    const video = player();
    if (!video) return notice('Play a visible video first. Open embedded videos on their own website.');
    const page = location.href.split('#')[0];
    if (mark && (mark.page !== page || mark.video !== video || mark.src !== video.currentSrc)) mark = null;
    if (action === 'mark' && !mark) {
      mark = {video, time: video.currentTime, src: video.currentSrc, page};
      return notice(`Start marked at ${clock(mark.time)}. Press again at the end to download.`, 4000);
    }
    editor(video, action === 'mark');
  };
})();
