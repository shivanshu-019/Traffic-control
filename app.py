from flask import Flask, render_template, jsonify, request, Response, send_file
from controller import TrafficController, APPROACHES
from database import init_db, save_snapshot, save_event, get_summary, get_events, export_csv
from vision import VisionEngine
import threading
import time
import cv2
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
SAMPLE_FILES = {a: os.path.join(DATA_DIR, f"{a}.mp4") for a in APPROACHES}

app = Flask(__name__)
app.config["SECRET_KEY"] = "traffic-management-local-demo"
init_db()
controller = TrafficController()
vision = VisionEngine()

camera_lock = threading.RLock()
cameras = {}
latest_frames = {a: None for a in APPROACHES}
latest_counts = {a: {k: 0 for k in ("car", "motorcycle", "bus", "truck")} for a in APPROACHES}
running = False
processing_thread = None


def _release_cameras():
    global cameras
    with camera_lock:
        old = list(cameras.values())
        cameras = {}
    for cap in old:
        try:
            cap.release()
        except Exception:
            pass


def stop_video():
    global running
    running = False
    thread = processing_thread
    if thread and thread.is_alive() and thread is not threading.current_thread():
        thread.join(timeout=2.0)
    _release_cameras()


def video_loop():
    global running, latest_counts, latest_frames
    while running:
        with camera_lock:
            current_cameras = dict(cameras)

        if len(current_cameras) != len(APPROACHES):
            time.sleep(0.1)
            continue

        frame_counts = {}
        for approach in APPROACHES:
            if not running:
                break
            cap = current_cameras.get(approach)
            if cap is None:
                continue
            ok, frame = cap.read()
            if not ok:
                # Each sample clip loops independently, preserving its approach label.
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, frame = cap.read()
            if not ok:
                frame_counts[approach] = latest_counts[approach]
                continue

            annotated, counts = vision.process(frame, approach)
            frame_counts[approach] = counts
            with camera_lock:
                latest_frames[approach] = annotated

        if running and len(frame_counts) == len(APPROACHES):
            latest_counts = frame_counts
            controller.update_direction_counts(frame_counts)
            totals = {kind: sum(frame_counts[a][kind] for a in APPROACHES)
                      for kind in ("car", "motorcycle", "bus", "truck")}
            save_snapshot(totals, controller.get_status())
        time.sleep(0.03)

    running = False


@app.route("/")
def index():
    return render_template("index.html")


@app.get("/api/status")
def api_status():
    return jsonify({
        "controller": controller.get_status(),
        "counts": latest_counts,
        "summary": get_summary(),
        "video_running": running,
        "ai_available": vision.available,
        "ai_message": vision.message,
        "camera_files": {a: os.path.basename(SAMPLE_FILES[a]) for a in APPROACHES},
    })


@app.get("/video_feed/<approach>")
def video_feed(approach):
    if approach not in APPROACHES:
        return jsonify({"error": "Unknown approach"}), 404

    def generate():
        while True:
            with camera_lock:
                frame = None if latest_frames[approach] is None else latest_frames[approach].copy()
            if frame is None:
                time.sleep(0.15)
                continue
            ok, buffer = cv2.imencode(".jpg", frame)
            if ok:
                yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" +
                       buffer.tobytes() + b"\r\n")
            time.sleep(0.05)

    return Response(generate(), mimetype="multipart/x-mixed-replace; boundary=frame")


@app.post("/api/video/start")
def start_video():
    global cameras, running, processing_thread, latest_frames, latest_counts
    data = request.get_json(silent=True) or {}
    source = data.get("source", "sample")
    if source != "sample":
        return jsonify({"error": "This four-camera configuration is set to sample video input."}), 400

    missing = [path for path in SAMPLE_FILES.values() if not os.path.isfile(path)]
    if missing:
        names = ", ".join(os.path.basename(p) for p in missing)
        return jsonify({
            "error": "Missing four approach videos in the data folder: " + names,
            "required": "data/north.mp4, data/east.mp4, data/south.mp4, data/west.mp4"
        }), 400

    stop_video()
    opened = {}
    for approach, path in SAMPLE_FILES.items():
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            cap.release()
            for opened_cap in opened.values():
                opened_cap.release()
            return jsonify({"error": f"Could not open {os.path.basename(path)}. Check that it is a valid MP4."}), 400
        opened[approach] = cap

    with camera_lock:
        cameras = opened
        latest_frames = {a: None for a in APPROACHES}
        latest_counts = {a: {k: 0 for k in ("car", "motorcycle", "bus", "truck")} for a in APPROACHES}

    running = True
    processing_thread = threading.Thread(target=video_loop, name="four-camera-video-loop", daemon=True)
    processing_thread.start()
    save_event("FOUR-CAMERA VIDEO STARTED", "Started sample video feeds for North, East, South and West approaches")
    return jsonify({"message": "All four sample camera streams started."})


@app.post("/api/video/stop")
def video_stop():
    stop_video()
    save_event("VIDEO STOPPED", "Stopped all four sample camera streams")
    return jsonify({"message": "All four camera streams stopped."})


@app.post("/api/mode")
def set_mode():
    data = request.get_json(silent=True) or {}
    mode = data.get("mode", "adaptive")
    if mode not in ("adaptive", "fixed"):
        return jsonify({"error": "Invalid mode"}), 400
    controller.set_mode(mode)
    return jsonify(controller.get_status())


@app.post("/api/emergency")
def emergency():
    data = request.get_json(silent=True) or {}
    approach = data.get("approach", "north")
    if approach not in APPROACHES:
        return jsonify({"error": "Invalid approach"}), 400
    controller.request_emergency(approach)
    save_event("EMERGENCY PRIORITY (MANUAL DEMO)",
               f"Manual demonstration priority requested for {approach.upper()} approach")
    return jsonify(controller.get_status())


@app.post("/api/violation-demo")
def violation_demo():
    data = request.get_json(silent=True) or {}
    approach = data.get("approach", "north")
    if approach not in APPROACHES:
        return jsonify({"error": "Invalid approach"}), 400
    save_event("RED-LIGHT VIOLATION (SIMULATED)",
               f"Simulated event on {approach.upper()} approach; not automatic enforcement")
    return jsonify({"message": "Demo violation event recorded"})


@app.post("/api/reset")
def reset():
    controller.reset()
    return jsonify(controller.get_status())


@app.get("/api/events")
def events():
    return jsonify(get_events())


@app.get("/reports/traffic.csv")
def report():
    path = export_csv()
    return send_file(path, as_attachment=True, download_name="traffic_report.csv")


if __name__ == "__main__":
    print("Smart AI Traffic Management - four-camera simulation")
    print("Required sample videos: data/north.mp4, data/east.mp4, data/south.mp4, data/west.mp4")
    print("Open http://127.0.0.1:5000")
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True, use_reloader=False)
