import cv2
from collections import Counter


class VisionEngine:
    """YOLO detector shared by four independent approach-camera video streams."""

    VEHICLE_LABELS = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}

    def __init__(self):
        self.model = None
        self.available = False
        self.message = "AI model not loaded yet."
        try:
            from ultralytics import YOLO
            self.model = YOLO("yolov8n.pt")
            self.available = True
            self.message = "YOLOv8 nano loaded; four camera streams ready."
        except Exception as exc:
            self.message = f"YOLO unavailable: {exc}"

    def process(self, frame, approach):
        counts = Counter({name: 0 for name in self.VEHICLE_LABELS.values()})
        annotated = frame.copy()

        if self.model is not None:
            try:
                result = self.model.predict(
                    frame, imgsz=640, conf=0.35, verbose=False, max_det=150
                )[0]
                for box in result.boxes:
                    class_id = int(box.cls[0])
                    if class_id not in self.VEHICLE_LABELS:
                        continue
                    name = self.VEHICLE_LABELS[class_id]
                    counts[name] += 1
                    x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())
                    cv2.rectangle(annotated, (x1, y1), (x2, y2), (40, 220, 120), 2)
                    cv2.putText(
                        annotated, name, (x1, max(20, y1 - 7)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (40, 220, 120), 2
                    )
            except Exception as exc:
                self.message = f"Detection error: {exc}"
        else:
            cv2.putText(
                annotated, "YOLO NOT AVAILABLE", (20, 35),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2
            )

        title = f"{approach.upper()} APPROACH"
        cv2.rectangle(annotated, (8, 8), (220, 42), (12, 25, 42), -1)
        cv2.putText(annotated, title, (16, 31), cv2.FONT_HERSHEY_SIMPLEX,
                    0.65, (80, 230, 220), 2)
        cv2.putText(
            annotated, "SIMULATION ONLY - NO REAL SIGNAL CONTROL",
            (12, annotated.shape[0] - 15), cv2.FONT_HERSHEY_SIMPLEX,
            0.45, (0, 0, 255), 2
        )
        return annotated, dict(counts)
