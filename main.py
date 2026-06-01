#!/usr/bin/env python3
from flask import Flask, Response, render_template_string
from picamera2 import Picamera2
import io
from PIL import Image
import atexit
import threading

app = Flask(__name__)

HTML = """
<html>
  <head>
    <title>Raspberry Pi Camera MJPEG</title>
    <style>
      body { margin: 0; background: #000; color: #fff; font-family: sans-serif; }
      #wrap { text-align: center; }
      #stream { max-width: 100%; height: auto; display: block; margin: 0 auto; }
      /* When the wrapper is fullscreen, fit the video to the screen */
      #wrap:fullscreen { display: flex; align-items: center; justify-content: center; background: #000; }
      #wrap:fullscreen #stream { width: 100%; height: 100%; object-fit: contain; }
    </style>
  </head>
  <body>
    <div id="wrap">
      <button onclick="toggleFullscreen()">Fullscreen</button>
      <a href="{{ url_for('ocr_page') }}" style="color:#6cf;margin-left:1em;">OCR view</a>
      <img id="stream" src="{{ url_for('stream') }}" width="{{ width }}" height="{{ height }}" />
    </div>
    <script>
      function toggleFullscreen() {
        const el = document.getElementById('wrap');
        if (!document.fullscreenElement) {
          el.requestFullscreen();
        } else {
          document.exitFullscreen();
        }
      }
    </script>
  </body>
</html>
"""

OCR_HTML = """
<html>
  <head>
    <title>Camera OCR</title>
    <script src="https://cdn.jsdelivr.net/npm/tesseract.js@5/dist/tesseract.min.js"></script>
    <style>
      body { margin: 0; background: #111; color: #eee; font-family: sans-serif; }
      #layout { display: flex; flex-wrap: wrap; gap: 1em; padding: 1em; }
      #stream { max-width: 100%; height: auto; border: 1px solid #333; }
      #panel { flex: 1; min-width: 280px; }
      #status { color: #6cf; font-size: 0.9em; margin-bottom: 0.5em; }
      #text { white-space: pre-wrap; background: #000; padding: 0.75em;
              border: 1px solid #333; min-height: 8em; }
    </style>
  </head>
  <body>
    <div id="layout">
      <img id="stream" src="{{ url_for('stream') }}" width="{{ width }}" height="{{ height }}"
           crossorigin="anonymous" />
      <div id="panel">
        <a href="{{ url_for('index') }}" style="color:#6cf;">&larr; Stream</a>
        <div id="status">Loading OCR engine…</div>
        <div id="text"></div>
      </div>
    </div>
    <canvas id="canvas" style="display:none;"></canvas>
    <script>
      const INTERVAL_MS = 2000;   // pause between OCR passes
      const img = document.getElementById('stream');
      const canvas = document.getElementById('canvas');
      const ctx = canvas.getContext('2d');
      const statusEl = document.getElementById('status');
      const textEl = document.getElementById('text');

      (async () => {
        // Single reusable worker so the model loads once, not per frame.
        const worker = await Tesseract.createWorker('eng');
        statusEl.textContent = 'Ready — scanning…';

        async function scan() {
          if (img.naturalWidth) {
            canvas.width = img.naturalWidth;
            canvas.height = img.naturalHeight;
            ctx.drawImage(img, 0, 0);   // grab the current live frame
            try {
              const { data } = await worker.recognize(canvas);
              const t = data.text.trim();
              if (t) {
                textEl.textContent = t;
                statusEl.textContent = 'Scanned ' + new Date().toLocaleTimeString();
              }
            } catch (e) {
              statusEl.textContent = 'OCR error: ' + e;
            }
          }
          setTimeout(scan, INTERVAL_MS);   // schedule next pass after this one finishes
        }
        scan();
      })();
    </script>
  </body>
</html>
"""

picam2 = Picamera2()
# Stream at 1080p. Swap to a smaller (w, h) tuple for a faster stream,
# or picam2.sensor_resolution for the sensor's native full resolution.
RESOLUTION = (1920, 1080)
# RGB888 gives us 3 channels straight from the ISP, so no RGBA->RGB conversion.
config = picam2.create_preview_configuration({"size": RESOLUTION, "format": "RGB888"})
picam2.configure(config)
picam2.start()


class FrameBuffer:
    """Holds the latest encoded JPEG frame, refreshed by a single capture
    thread. Clients block until a new frame is available, so any number of
    viewers share one capture loop instead of each driving the camera."""

    def __init__(self):
        self._frame = None
        self._cond = threading.Condition()

    def set(self, frame):
        with self._cond:
            self._frame = frame
            self._cond.notify_all()

    def wait(self):
        with self._cond:
            self._cond.wait()
            return self._frame


frames = FrameBuffer()


def capture_loop():
    while True:
        arr = picam2.capture_array()
        img = Image.fromarray(arr)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=80)
        frames.set(buf.getvalue())


capture_thread = threading.Thread(target=capture_loop, daemon=True)
capture_thread.start()


def shutdown():
    picam2.stop()


atexit.register(shutdown)


def generate_mjpeg():
    while True:
        jpg = frames.wait()
        if jpg is None:
            continue
        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n'
               b'Content-Length: ' + f"{len(jpg)}".encode() + b'\r\n\r\n' + jpg + b'\r\n')


@app.route('/')
def index():
    return render_template_string(HTML, width=RESOLUTION[0], height=RESOLUTION[1])

@app.route('/ocr')
def ocr_page():
    return render_template_string(OCR_HTML, width=RESOLUTION[0], height=RESOLUTION[1])

@app.route('/stream')
def stream():
    return Response(generate_mjpeg(),
                    mimetype='multipart/x-mixed-replace; boundary=frame')

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8000, threaded=True)

