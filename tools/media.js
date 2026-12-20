// Process both streams in this tab. Only summary numbers accompany a rating.
window.mediaCheck = (() => {
  const el = id => document.getElementById(id);
  const video = el('preview'), status = el('mediaStatus');
  const canvas = document.createElement('canvas');
  canvas.width = 96;
  canvas.height = 54;
  const ctx = canvas.getContext('2d', {willReadFrequently:true});
  let stream, audio, timer, previous, samples = [], generation = 0;

  function reset() {
    samples = [];
    previous = null;
  }

  let microphone, analyser, wave, spectrum, micTicket = 0;

  function closeMic(message = '') {
    micTicket++;
    microphone?.getTracks().forEach(t => t.stop());
    microphone = analyser = null;
    audio?.close().catch(() => {});
    audio = null;
    samples = [];
    el('level').hidden = true;
    el('micStatus').textContent = message;
    el('enableMic').disabled = false;
    el('enableMic').hidden = !stream;
  }

  function close(message = 'Camera and microphone off') {
    window.wheel?.clear();
    generation++;
    clearInterval(timer);
    stream?.getTracks().forEach(track => track.stop());
    stream = null;
    closeMic();
    video.srcObject = null;
    reset();
    el('mediaLive').hidden = true;
    el('disableMedia').hidden = true;
    el('enableMedia').disabled = false;
    status.textContent = message;
  }

  function sound() {
    if (!analyser || audio.state !== 'running') return [null, null];
    analyser.getFloatTimeDomainData(wave);
    let power = 0;
    for (const value of wave) power += value * value;
    const db = Math.max(-100, 10 * Math.log10(power / wave.length));
    analyser.getFloatFrequencyData(spectrum);
    const hz = audio.sampleRate / analyser.fftSize;
    let peak = Math.ceil(40 / hz);
    for (let i = peak + 1; i < Math.min(spectrum.length, 5000 / hz); i++) {
      if (spectrum[i] > spectrum[peak]) peak = i;
    }
    const tone = db > -75 && Number.isFinite(spectrum[peak]) ? Math.round(peak * hz) : 0;
    return [db, tone];
  }

  function sample() {
    if (!video.videoWidth || video.readyState < 2) return;
    const [db, tone] = sound();
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    let change = 0;
    if (previous) {
      for (let i = 0; i < pixels.length; i += 4) {
        change += Math.abs(pixels[i+1] - previous[i+1]);
      }
      change *= 100 / (255 * canvas.width * canvas.height);
      samples.push({time: performance.now(), db, tone, change});
      if (samples.length > 10) samples.shift();
    }
    previous = pixels;
    el('level').hidden = db === null;
    if (db !== null) el('level').value = db;
    const soundText = db === null ? 'Camera only' :
      Math.round(db) + ' dBFS · ' + (tone ? tone + ' Hz' : 'quiet');
    el('readings').textContent = soundText + ' · ' + change.toFixed(2) + '% frame change';
    status.textContent = 'Live · ' + video.videoWidth + ' × ' + video.videoHeight;
  }

  function summary() {
    const recent = samples.filter(s => performance.now() - s.time <= 1100);
    if (recent.length < 3) return null;
    return ['db','tone','change'].map(key => {
      if (recent.some(s => s[key] === null)) return null;
      const sorted = recent.map(s => s[key]).sort((a,b) => a-b);
      return Number(sorted[Math.floor(sorted.length / 2)].toFixed(2));
    });
  }

  function explain(kind, error) {
    const hints = {
      NotAllowedError: 'Access denied. Allow this device in site permissions.',
      NotFoundError: 'No matching input. Check the USB connection and browser device settings.',
      NotReadableError: 'Close other tabs and apps using the device, then retry.',
      OverconstrainedError: 'Choose the default input and retry.',
      AbortError: 'Reconnect the device and retry.'
    };
    return [kind, error.name, error.message, hints[error.name]].filter(Boolean).join(' · ');
  }

  async function refresh() {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    const devices = await navigator.mediaDevices.enumerateDevices().catch(() => []);
    for (const [id, kind, input] of [['camera','videoinput',stream], ['mic','audioinput',microphone]]) {
      const list = el(id);
      const selected = input?.getTracks()[0]?.getSettings().deviceId || list.value;
      list.replaceChildren(new Option('Browser default', ''));
      for (const d of devices.filter(d => d.kind === kind && d.deviceId)) {
        const active = d.deviceId === selected;
        list.add(new Option(d.label || id + ' ' + list.length, d.deviceId, active, active));
      }
    }
    el('devices').hidden = false;
  }

  async function open() {
    const camera = el('camera').value;
    close('Waiting for camera…');
    const ticket = generation;
    el('enableMedia').disabled = true;
    el('disableMedia').hidden = false;
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error('Open the printed localhost URL in a desktop browser.');
      const get = video => navigator.mediaDevices.getUserMedia({video, audio:false});
      const choice = camera ? {deviceId:{exact:camera}} : {};
      let input;
      try {
        input = await get({...choice, width:{ideal:1280}, height:{ideal:720}, frameRate:{ideal:60}});
      } catch (err) {
        if (ticket !== generation || !['NotFoundError','OverconstrainedError'].includes(err.name)) throw err;
        input = await get(camera ? choice : true);
      }
      if (ticket !== generation) {
        input.getTracks().forEach(t => t.stop());
        return;
      }
      stream = input;
      input.getVideoTracks()[0].onended = () => {
        if (ticket === generation) close('Camera disconnected. Check the cable and enable again.');
      };
      video.srcObject = input;
      el('mediaLive').hidden = false;
      el('readings').textContent = 'Starting…';
      status.textContent = 'Starting preview…';
      const startup = setTimeout(() => {
        if (ticket === generation) close('Camera stalled. Close other camera apps and retry.');
      }, 10000);
      await video.play().finally(() => clearTimeout(startup));
      if (ticket !== generation) return;
      timer = setInterval(sample, 100);
      el('enableMic').hidden = false;
      el('micLabel').hidden = false;
      refresh();
    } catch (error) {
      if (ticket === generation) {
        close(explain('Camera', error));
        refresh();
      }
    }
  }

  async function openMic() {
    if (!stream) return;
    closeMic('Waiting for microphone…');
    const ticket = micTicket;
    const mic = el('mic').value;
    el('enableMic').disabled = true;
    try {
      audio = new AudioContext();
      const resumed = audio.resume();
      resumed.catch(() => {});
      const input = await navigator.mediaDevices.getUserMedia({video:false, audio:{
        ...(mic ? {deviceId:{exact:mic}} : {}), echoCancellation:false,
        noiseSuppression:false, autoGainControl:false
      }});
      if (ticket !== micTicket) {
        input.getTracks().forEach(t => t.stop());
        return;
      }
      microphone = input;
      input.getAudioTracks()[0].onended = () => {
        if (ticket === micTicket) closeMic('Microphone disconnected. Camera still active.');
      };
      const timeout = setTimeout(() => {
        if (ticket === micTicket) closeMic('Audio stalled. Camera still active.');
      }, 8000);
      await resumed.finally(() => clearTimeout(timeout));
      if (ticket !== micTicket) return;
      analyser = audio.createAnalyser();
      analyser.fftSize = 4096;
      analyser.smoothingTimeConstant = 0.3;
      audio.createMediaStreamSource(input).connect(analyser);
      wave = new Float32Array(analyser.fftSize);
      spectrum = new Float32Array(analyser.frequencyBinCount);
      samples = [];
      el('micStatus').textContent = 'Microphone live';
      el('enableMic').hidden = true;
      refresh();
    } catch (error) {
      if (ticket === micTicket) closeMic(explain('Microphone',error) + ' Camera still active.');
    }
  }
  el('enableMedia').onclick = open;
  el('enableMic').onclick = openMic;
  el('disableMedia').onclick = () => close();
  el('camera').onchange = () => { if (stream) open(); };
  el('mic').onchange = () => { if (microphone) openMic(); };
  navigator.mediaDevices?.addEventListener?.('devicechange', refresh);
  refresh();
  window.addEventListener('pagehide', () => close());
  return {summary, reset, close};
})();
