// Estimate angular displacement from one white mark on a dark wheel.
function locateMark(image, radius) {
  const {width, height, data} = image;
  let x = 0, y = 0, sum = 0;
  for (let j = 0; j < height; ++j) {
    for (let i = 0; i < width; ++i) {
      const dx = i - width/2, dy = j - height/2;
      const distance = dx*dx + dy*dy;
      if (distance < 0.53*radius*radius || distance > 1.61*radius*radius) continue;
      const p = 4*(j*width+i);
      const w = Math.max(0, Math.min(data[p],data[p+1],data[p+2])-105)**2;
      x += w*dx;
      y += w*dy;
      sum += w;
    }
  }
  if (sum < 2000 || Math.hypot(x,y) < 0.55*sum*radius) return null;
  return Math.atan2(y,x);
}

function rotation(frames) {
  if (frames.length < 12) return null;
  const good = frames.filter(f => f.angle !== null);
  if (good.length < frames.length*0.85) return null;
  const elapsed = good.at(-1).t - good[0].t;
  if (elapsed < 0.75 || good.length/elapsed < 14) return null;
  let total = 0, travel = 0, excursion = 0;
  for (let i=1; i<good.length; ++i) {
    const diff = good[i].angle - good[i-1].angle;
    const delta = Math.atan2(Math.sin(diff), Math.cos(diff));
    if (Math.abs(delta) > 2.6 || good[i].t-good[i-1].t > .14) return null;
    total += delta;
    travel += Math.abs(delta);
    excursion = Math.max(excursion, Math.abs(total));
  }
  if (excursion < .16) return 0;
  if (Math.abs(total) < .75*travel) return null;
  return Math.round(total*60/(2*Math.PI*elapsed)*10)/10;
}

if (typeof module !== 'undefined') module.exports = {rotation, locateMark};
else window.wheel = (() => {
  const video = document.querySelector('#preview'), label = document.querySelector('#wheelStatus');
  const auto = document.querySelector('#auto');
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d', {willReadFrequently:true});
  let center, mark, radius, frames = [], lastFrame = 0, running = false, callback;
  let selectedAngle, pending = null;
  const prompt = 'Click the center of one wheel, then its single white mark.';
  function clear() {
    if (running) stop();
    running = false;
    pending = null;
    if (callback !== undefined) video.cancelVideoFrameCallback(callback);
    center = mark = null;
    frames = [];
    auto.disabled = true;
    label.textContent = prompt;
  }
  video.onclick = event => {
    if (running || !video.videoWidth) return;
    const box = video.getBoundingClientRect();
    const point = [(event.clientX-box.left)*video.videoWidth/box.width,
                   (event.clientY-box.top)*video.videoHeight/box.height];
    if (!center || mark) {
      clear();
      center = point;
      label.textContent = 'Now click the white mark on that wheel.';
      return;
    }
    mark = point;
    radius = Math.hypot(mark[0]-center[0],mark[1]-center[1]);
    selectedAngle = Math.atan2(mark[1]-center[1],mark[0]-center[0]);
    const half = Math.ceil(radius*1.3);
    if (!video.requestVideoFrameCallback || radius < 10 ||
        Math.min(...center,video.videoWidth-center[0],video.videoHeight-center[1]) < half) {
      label.textContent = 'Use a recent browser and show the whole wheel closer. Click center again.';
      return;
    }
    canvas.width = canvas.height = half*2;
    label.textContent = 'Checking the stationary mark…';
    callback = video.requestVideoFrameCallback(frame);
  };
  function frame(now, info) {
    callback = video.requestVideoFrameCallback(frame);
    const side = canvas.width;
    ctx.drawImage(video,center[0]-side/2,center[1]-side/2,side,side,0,0,side,side);
    const angle = locateMark(ctx.getImageData(0,0,side,side),radius);
    lastFrame = performance.now();
    const t = info.mediaTime;
    frames.push({angle,t});
    while (frames.length && t-frames[0].t > 1.4) frames.shift();
    const rpm = rotation(frames);
    if (!running) {
      const valid = rpm === 0 && angle !== null && Math.cos(selectedAngle-angle) > .95 &&
                    window.mediaCheck.summary() && !document.querySelector('#start').disabled;
      auto.disabled = !valid;
      label.textContent = valid ? 'Stationary mark detected. Ready for automatic measurement.' :
        'Checking mark… Keep the wheel still. To reselect, click center then mark.';
    } else if (pending && t-frames[0].t >= 1.2) {
      const audio = window.mediaCheck.summary();
      if (rpm === null || !audio) {
        label.textContent = 'Tracking uncertain. Check light, framing and the wheel mark.';
        stop();
      } else {
        label.textContent = 'Last estimate · ' + rpm + ' RPM (clockwise positive)';
        ws.send(pending + ':' + JSON.stringify([rpm,...audio]));
      }
      pending = null;
    }
  }
  auto.onclick = () => {
    if (performance.now()-lastFrame > 300 || document.hidden || auto.disabled || !window.mediaCheck.summary()) return;
    running = true;
    auto.hidden = true;
    document.querySelector('#choices').style.display = 'none';
    document.querySelector('#reconnect').hidden = true;
    document.querySelector('#start').hidden = true;
    document.querySelector('section').hidden = false;
    document.querySelector('#stop').scrollIntoView({block:'center'});
    ws.send('auto');
  };
  document.addEventListener('visibilitychange', () => { if (running && document.hidden) stop(); });
  setInterval(() => {
    if (performance.now()-lastFrame > 650) {
      auto.disabled = true;
      if (running) stop();
    }
  },200);
  function measure(n) {
    frames = [];
    pending = n;
    label.textContent = 'Measuring wheel rotation…';
  }
  function finish() { running = false; pending = null; }
  clear();
  return {clear,measure,finish};
})();
