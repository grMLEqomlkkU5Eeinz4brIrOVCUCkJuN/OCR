#!/usr/bin/env python3
from flask import Flask, Response, render_template_string
from picamera2 import Picamera2
import io
from PIL import Image
import time

app = Flask(__name__)

# Simple HTML page to show the stream
HTML = """
<html>
  <head><title>Raspberry Pi Camera MJPEG</title></head>
  <body>
    <h1>Camera Stream</h1>
    <img src="{{ url_for('stream') }}" width="640" />
  </body>
</html>
"""

# Initialize camera
picam2 = Picamera2()
config = picam2.create_preview_configuration({"size": (640, 480)})
picam2.configure(config)
picam2.start()
time.sleep(0.2)  # camera warm-up

def generate_mjpeg():
    while True:
        frame = picam2.capture_array()
        img = Image.fromarray(frame)
        if img.mode == "RGBA":
            img = img.convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=80)
        jpg = buf.getvalue()
        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n'
               b'Content-Length: ' + f"{len(jpg)}".encode() + b'\r\n\r\n' + jpg + b'\r\n')
        time.sleep(0.03)


@app.route('/')
def index():
    return render_template_string(HTML)

@app.route('/stream')
def stream():
    return Response(generate_mjpeg(),
                    mimetype='multipart/x-mixed-replace; boundary=frame')

if __name__ == '__main__':
    # Run on all interfaces port 8000
    app.run(host='0.0.0.0', port=8000, threaded=True)

