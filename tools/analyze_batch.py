"""Analyze one trial in RAM with system Python and NumPy. Write only JSON numbers."""
import json
import sys
import numpy as np
from wheel_signal import summarize, wheel_signal

def main():
    args = json.loads(sys.argv[1])
    times = np.asarray(args['times'])
    images = np.frombuffer(sys.stdin.buffer.read(),np.uint8).reshape(len(times),240,320)
    output = []
    for start,end,target in args['intervals']:
        fps, windows, estimate = summarize(times,images,args['wheels'],start,end)
        output.append(dict(target=target, fps=round(fps,2), peak=estimate, windows=[
            [round(t,3),round(l.hz,3),round(r.hz,3),round(l.fraction,3),round(r.fraction,3),bool(ok)]
            for t,l,r,ok in windows]))
    # Retain only timing and numerical angular projections for offline fitting.
    output[1]['times'] = times.round(6).tolist()
    output[1]['end'] = args['intervals'][1][1]
    output[1]['phase'] = []
    for wheel in args['wheels']:
        z = wheel_signal(images,*wheel)
        output[1]['phase'].append(np.column_stack([z.real,z.imag]).round(2).tolist())
    print(json.dumps(output,allow_nan=False))

if __name__ == '__main__':
    main()
