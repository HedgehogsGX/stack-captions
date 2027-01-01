// Also executed by macOS via the front browser's Apple Events interface.
(() => {
  const players = [];
  function scan(root) {
    for (const v of root.querySelectorAll('video')) {
      const box = v.getBoundingClientRect();
      const view = v.ownerDocument.defaultView;
      const area = Math.max(0, Math.min(box.right, view.innerWidth) - Math.max(0, box.left)) *
                   Math.max(0, Math.min(box.bottom, view.innerHeight) - Math.max(0, box.top));
      if (area && v.readyState && view.getComputedStyle(v).visibility !== 'hidden') {
        players.push({v, area, playing: !v.paused && !v.ended});
      }
    }
    for (const frame of root.querySelectorAll('iframe')) {
      try { if (frame.contentDocument) scan(frame.contentDocument); } catch (_) {}
    }
    for (const el of root.querySelectorAll('*')) if (el.shadowRoot) scan(el.shadowRoot);
  }
  scan(document);
  players.sort((a, b) => b.playing - a.playing || b.area - a.area);
  if (!players.length) return JSON.stringify({error: 'Play a visible video first. For embedded players, open the video on its own site.'});
  const {v} = players[0];
  const tracks = Array.from(v.textTracks).filter(t => ['captions', 'subtitles'].includes(t.kind));
  const track = tracks.find(t => t.mode === 'showing') || tracks.find(t => t.cues?.length);
  const cues = [];
  if (track?.cues) {
    for (const cue of track.cues) {
      if (cue.text && cues.length < 5000) cues.push([cue.startTime, cue.endTime, cue.text]);
    }
    if (track.cues.length > 5000 || JSON.stringify(cues).length > 350000) cues.length = 0;
  }
  const media = /^https?:\/\/.*\.(mp4|mov|webm|m4v|mkv)([?#]|$)/i.test(v.currentSrc) ? v.currentSrc : '';
  return JSON.stringify({page: location.href, media, title: document.title.slice(0, 180),
    time: v.currentTime, duration: v.duration, language: track?.language || '', cues});
})()
