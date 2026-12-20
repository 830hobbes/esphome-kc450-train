"""Headless Firefox smoke test with simulated devices and a demo train."""
import csv
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from websockets.sync.client import connect

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    for name in ('throttle_test.py', 'throttle_test.html', 'media.js', 'wheel.js'):
        path = root / 'tools' / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(Path(__file__).with_name(name).read_bytes())
    (root / 'user.js').write_text('''
user_pref("media.navigator.streams.fake", true);
user_pref("media.navigator.permission.disabled", true);
user_pref("media.autoplay.default", 0);
''')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    server = subprocess.Popen([sys.executable, str(root/'tools/throttle_test.py'), '--demo'],
                              stdout=subprocess.PIPE, text=True)
    browser = subprocess.Popen(['firefox', '--headless', '--no-remote', '--profile', folder,
                                '--remote-debugging-port', str(port), 'about:blank'],
                               stdout=subprocess.DEVNULL)
    try:
        url = server.stdout.readline().split()[1]
        for _ in range(80):
            try:
                ws = connect(f'ws://127.0.0.1:{port}/session', proxy=None, legacy=True)
                break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError('Firefox did not start')

        def call(method, **params):
            ws.send(json.dumps(dict(id=1, method=method, params=params)))
            result = json.loads(ws.recv(timeout=15))
            assert 'result' in result, result
            return result['result']

        call('session.new', capabilities={})
        context = call('browsingContext.getTree')['contexts'][0]['context']
        call('browsingContext.navigate', context=context, url=url, wait='complete')
        call("browsingContext.activate", context=context)

        def js(expr):
            res = call('script.evaluate', expression=expr, target={'context':context}, awaitPromise=True)
            assert res['type'] == 'success', res
            return res['result'].get('value')

        def wait(expr):
            for _ in range(70):
                if js(expr):
                    return
                time.sleep(.1)
            raise AssertionError(js('document.body.innerText'))

        wait('!document.querySelector("#start").disabled')
        js('''window.originalGet = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
            navigator.mediaDevices.getUserMedia = async () => {
                throw new DOMException("Denied", "NotAllowedError");
            };
            document.querySelector("#enableMedia").click()''')
        wait('document.querySelector("#mediaStatus").textContent.includes("Access denied")')
        assert js('!document.querySelector("#enableMedia").disabled')
        js('''navigator.mediaDevices.getUserMedia = async opts => {
             const input = await window.originalGet(opts); window.tracks = (window.tracks || []).concat(input.getTracks()); return input;
           };''')
        js('document.querySelector("#enableMedia").click()')
        wait('window.mediaCheck?.summary()?.[2] >= 0')
        assert js('window.tracks.length === 1 && window.tracks[0].kind === "video"')
        js('document.querySelector("#enableMic").click()')
        wait('window.mediaCheck?.summary()?.[1] > 0')
        print(js('document.querySelector("#readings").textContent'))
        assert js('document.querySelector("#camera").length && document.querySelector("#mic").length')
        assert not list(root.rglob('*.csv'))
        js('document.querySelector("#start").click()')
        wait('!document.querySelector("#choices button").disabled')
        js('document.querySelector("#choices button").click()')
        wait('document.querySelector("#value").textContent === "2"')
        js('document.querySelector("#disableMedia").click()')
        assert js('window.tracks.length===2 && window.tracks.every(t=>t.readyState==="ended")')
        js('document.querySelector("#stop").click()')
        wait('document.querySelector("section").hidden')
        with next((root/'.build').glob('demo-*.csv')).open() as f:
            row, = csv.DictReader(f)
        print(row)
        assert 970 <= float(row['peak_hz']) <= 1030 and float(row['frame_change_pct']) > 0
        print('Media smoke test passed')
        call('browsingContext.navigate', context=context, url=url, wait='complete')
        wait('!document.querySelector("#start").disabled')
        js('document.querySelector("#enableMedia").click()')
        wait('window.mediaCheck?.summary()?.[2] >= 0')
        js('''navigator.mediaDevices.getUserMedia = async () => {
            throw new DOMException("The object can not be found here.", "NotFoundError");
        }; document.querySelector("#enableMic").click()''')
        wait('document.querySelector("#micStatus").textContent.includes("NotFoundError")')
        wait('window.mediaCheck.summary()?.[0] === null')

        js('''const draw = CanvasRenderingContext2D.prototype.drawImage;
          CanvasRenderingContext2D.prototype.drawImage = function(...args) {
            if (args.length !== 9) return draw.apply(this,args);
            const c = this.canvas.width/2;
            const a = document.querySelector("#value").textContent==="1" ? performance.now()*0.00628 : 0;
            this.fillStyle = "black"; this.fillRect(0,0,2*c,2*c);
            this.fillStyle = "white"; this.beginPath();
            this.arc(c+40*Math.cos(a),c+40*Math.sin(a),5,0,7); this.fill();
          };
          const v=document.querySelector("video"), b=v.getBoundingClientRect();
          for(const offset of [0,40]) v.dispatchEvent(new MouseEvent('click',{
            clientX:b.left+b.width*(.5+offset/v.videoWidth),clientY:b.top+b.height/2}));''')
        wait('!document.querySelector("#auto").disabled')
        js('document.querySelector("#auto").click()')
        wait('document.querySelector("#value").textContent==="2"')
        wait('document.querySelector("#status").textContent.includes("Retrying")')
        wait('document.querySelector("#status").textContent.includes("No rotation")')
        with next((root/'.build').glob('demo-wheel-*.csv')).open() as f:
            rows = list(csv.DictReader(f))
        assert [r["throttle"] for r in rows] == ["1","2","2"], rows
        assert all(r["level_dbfs"] == r["peak_hz"] == "" for r in rows)
        assert 50 < float(rows[0]["rpm_clockwise"]) < 70, rows
        print("Automatic wheel test passed", rows)
        ws.close()
    finally:
        for p in (browser, server):
            p.terminate()
            p.wait(timeout=10)
