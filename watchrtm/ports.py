"""Port layout and conversions shared by the RTCs, without importing OpenRTM."""

G = 9.80665  # m/s^2 per g; Core Motion reports acceleration in g
MOTION_PORTS = {"lateralAcceleration": "lateral", "verticalAcceleration": "vertical", "heading": "yaw"}


def to_time(t):
    """Split Unix seconds into the (sec, nsec) pair used by RTC::Time."""
    sec = int(t)
    nsec = round((t - sec) * 1e9)
    if nsec >= 1_000_000_000:
        sec, nsec = sec + 1, nsec - 1_000_000_000
    return sec, nsec


def from_time(sec, nsec):
    return sec + nsec / 1e9


def split(sample):
    """Return (port name, value) pairs for one decoded Watch sample. Acceleration is in m/s^2."""
    kind = sample["kind"]
    if kind == "motion":
        return [
            ("acceleration", (sample["ax"] * G, sample["ay"] * G, sample["az"] * G)),
            ("lateralAcceleration", sample["lateral"] * G),
            ("verticalAcceleration", sample["vertical"] * G),
            ("heading", sample["yaw"]),
        ]
    if kind == "heart":
        return [("heartRate", sample["bpm"])]
    if kind == "sleep":
        return [("sleep", [sample["start"], sample["t"], float(sample["stage"])])]
    return []


class MotionJoiner:
    """Rebuild motion samples from the three ports that share the same timestamp."""

    limit = 256

    def __init__(self):
        self.parts = {}
        self.done = None

    def add(self, port, stamp, value):
        if self.done is not None and stamp <= self.done:
            return None
        field = MOTION_PORTS[port]
        part = self.parts.setdefault(stamp, {})
        part[field] = value / G if port != "heading" else value
        if len(part) < len(MOTION_PORTS):
            if len(self.parts) > self.limit:
                del self.parts[min(self.parts)]
            return None
        self.done = stamp
        self.parts = {key: values for key, values in self.parts.items() if key > stamp}
        return {"kind": "motion", "t": from_time(*stamp), **part}
