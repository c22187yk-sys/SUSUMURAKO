from collections import deque
from statistics import median
from uuid import uuid4
import time


class Analyzer:
    def __init__(self, rules):
        self.rules = rules
        self.last_sample = {}
        self.gesture_armed = {"lateralGesture": False, "verticalGesture": False}
        self.last_detection = {}
        self.baseline = deque(maxlen=12)
        self.low_count = 0
        self.alarm_latched = False

    def process(self, sample, now):
        kind, timestamp = sample["kind"], sample["t"]
        age_limit = self.rules.motion_max_age_s if kind == "motion" else self.rules.heart_max_age_s
        previous = self.last_sample.get(kind, float("-inf"))
        if kind == "sleep" or not -2 <= now - timestamp <= age_limit or timestamp <= previous:
            return []
        self.last_sample[kind] = timestamp
        if kind == "motion":
            return self.motion(sample, now, timestamp - previous)
        return self.heart(sample, now, timestamp - previous)

    def detect(self, kind, value, now):
        self.last_detection[kind] = now
        return kind, value

    def motion(self, sample, now, gap):
        if gap > self.rules.motion_max_age_s:
            self.gesture_armed = {"lateralGesture": False, "verticalGesture": False}
        delta = (sample["yaw"] - self.rules.heading_deg + 180) % 360 - 180
        detections = []
        if abs(delta) <= self.rules.heading_tolerance_deg:
            self.gesture(detections, "lateralGesture", sample["lateral"], self.rules.curtain_trigger_g, now)
        else:
            self.gesture_armed["lateralGesture"] = False
        if self.rules.light_enabled:
            self.gesture(detections, "verticalGesture", sample["vertical"], self.rules.light_trigger_g, now)
        return detections

    def gesture(self, detections, kind, value, threshold, now):
        if abs(value) <= self.rules.release_g:
            self.gesture_armed[kind] = True
        elif abs(value) >= threshold and self.gesture_armed[kind]:
            self.gesture_armed[kind] = False
            if now - self.last_detection.get(kind, float("-inf")) >= self.rules.gesture_cooldown_s:
                detections.append(self.detect(kind, 1 if value > 0 else -1, now))

    def heart(self, sample, now, gap):
        bpm = sample["bpm"]
        if gap > self.rules.heart_max_gap_s:
            self.low_count = 0
            self.baseline.clear()
        if bpm > self.rules.alarm_threshold_bpm:
            self.low_count = 0
            self.baseline.append(bpm)
            if bpm >= self.rules.alarm_threshold_bpm + 5:
                self.alarm_latched = False
            return []
        if len(self.baseline) < 3 or median(self.baseline) - bpm < self.rules.alarm_drop_bpm:
            self.low_count = 0
            return []
        self.low_count += 1
        elapsed = now - self.last_detection.get("heartRateDropDetected", float("-inf"))
        if self.low_count >= self.rules.alarm_min_samples and not self.alarm_latched and elapsed >= self.rules.alarm_cooldown_s:
            self.alarm_latched = True
            return [self.detect("heartRateDropDetected", True, now)]
        return []


def watch_alarm_demo(rules):
    """Exercise the same drop rule with a separate baseline and no recording."""
    analyzer = Analyzer(rules)
    low = min(52, rules.alarm_threshold_bpm)
    high = max(80, rules.alarm_threshold_bpm + 1, low + rules.alarm_drop_bpm + 1)
    count = 3 + rules.alarm_min_samples
    interval = min(0.1, rules.heart_max_gap_s / 2)
    now = time.time()
    for index, bpm in enumerate([high] * 3 + [low] * rules.alarm_min_samples):
        timestamp = now - (count - index - 1) * interval
        sample = {"kind": "heart", "bpm": bpm, "t": timestamp}
        detections = analyzer.process(sample, timestamp)
    if detections != [("heartRateDropDetected", True)]:
        raise RuntimeError("テスト心拍データで通知条件が成立しませんでした")
    return {"v": 1, "id": str(uuid4()), "target": "alarm", "action": "ring", "t": now, "test": True}
