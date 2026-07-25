"""
Pi GPS Tracker
==============
Logs where you are. Reads a GPS module, works out position and speed,
and sends each fix to meow meow scratch.

GPS satellites carry atomic clocks and broadcast the time constantly.
Your receiver listens to several at once and compares how long each
signal took to arrive. Since radio travels at a known speed, those
travel times give distances -- and distances from several known points
pin down exactly where you are. It's triangulation, using clocks.

The module talks in NMEA: plain text lines, one per fact, arriving
continuously down a serial port.

Setup:
  pip install -r requirements.txt
  export MEOW_API_KEY="your-key"
  python gps_tracker.py
"""

# --- Imports ---
import os
import sys
import time
import math
from datetime import datetime, timezone

# serial (pyserial): reads the stream of text the GPS module sends
import serial
# pynmea2: parses NMEA sentences into objects with named fields
import pynmea2

from meow_sdk import Meow, MeowError, AuthError, RateLimitError

# --- Configuration ---

API_KEY = os.environ.get("MEOW_API_KEY")
if not API_KEY:
    print("Set MEOW_API_KEY environment variable")
    sys.exit(1)

APP = "pi-gps-tracker"
ENDPOINT = "positions"

SERIAL_PORT = "/dev/serial0"
# 9600 is the default for NEO-6M and most similar modules.
BAUD_RATE = 9600

# Only log a new position once you've moved this far, in metres. Without
# it a stationary tracker would upload thousands of near-identical fixes
# as the reading wanders.
MIN_MOVE_METRES = 15

# Never log more often than this, even when moving fast.
MIN_INTERVAL_S = 10

# Ignore fixes with fewer satellites than this. Three or four satellites
# gives a position, but a poor one that can be hundreds of metres out.
MIN_SATELLITES = 4

# Earth's radius in metres, for distance calculations.
EARTH_RADIUS_M = 6371000


def distance_between(lat1, lon1, lat2, lon2):
    """Distance in metres between two points on Earth.

    This is the haversine formula. You cannot use plain Pythagoras
    because the Earth is curved -- and because a degree of longitude is
    a different distance at the equator than near the poles.
    """
    # Trig functions work in radians, not degrees.
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    delta_lat = math.radians(lat2 - lat1)
    delta_lon = math.radians(lon2 - lon1)

    a = (math.sin(delta_lat / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(delta_lon / 2) ** 2)
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    return EARTH_RADIUS_M * c


def main():
    try:
        port = serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=1)
    except serial.SerialException as e:
        print(f"Could not open {SERIAL_PORT}: {e}")
        print("Have you freed the serial port in raspi-config? See the README.")
        sys.exit(1)

    api = Meow(api_key=API_KEY)

    last_lat = last_lon = None
    last_sent = 0.0
    total_metres = 0.0
    announced_fix = False

    print("GPS tracker running")
    print("A first fix outdoors can take several minutes. Be patient.")
    print("Press Ctrl+C to stop\n")

    try:
        while True:
            # Read one line of text from the module.
            try:
                line = port.readline().decode("ascii", errors="replace").strip()
            except serial.SerialException as e:
                print(f"Serial problem: {e}")
                time.sleep(1)
                continue

            # We only care about GGA sentences, which carry position,
            # altitude and satellite count. The module also sends several
            # other types we can ignore.
            if not line.startswith("$") or "GGA" not in line:
                continue

            try:
                msg = pynmea2.parse(line)
            except pynmea2.ParseError:
                # A corrupted line -- serial data isn't perfect. Skip it.
                continue

            # gps_qual is 0 when the receiver has no fix yet.
            if not msg.gps_qual or msg.gps_qual == 0:
                if not announced_fix:
                    print("  waiting for a fix...", end="\r")
                continue

            satellites = int(msg.num_sats) if msg.num_sats else 0
            if satellites < MIN_SATELLITES:
                continue

            lat = msg.latitude
            lon = msg.longitude
            if lat == 0 and lon == 0:
                continue

            if not announced_fix:
                print(f"\nGot a fix on {satellites} satellites!\n")
                announced_fix = True

            now = time.time()

            # How far have we moved since the last logged position?
            moved = None
            if last_lat is not None:
                moved = distance_between(last_lat, last_lon, lat, lon)

            # Log the first fix, then only after real movement.
            should_log = (
                last_lat is None
                or (moved >= MIN_MOVE_METRES
                    and now - last_sent >= MIN_INTERVAL_S)
            )
            if not should_log:
                continue

            if moved:
                total_metres += moved

            stamp = datetime.now(timezone.utc)
            record = {
                "latitude": round(lat, 6),
                "longitude": round(lon, 6),
                # Six decimal places is about 10 cm -- far finer than
                # consumer GPS can actually manage, so this loses nothing.
                "altitude_m": round(float(msg.altitude), 1)
                if msg.altitude else None,
                "satellites": satellites,
                "moved_metres": round(moved, 1) if moved else 0,
                "trip_metres": round(total_metres, 1),
                "recorded_at": stamp.isoformat(),
            }

            try:
                api.send(APP, ENDPOINT, record)
                print(f"[{stamp.strftime('%H:%M:%S')}] "
                      f"{lat:.6f}, {lon:.6f}  "
                      f"({satellites} sats, trip {total_metres / 1000:.2f} km)")
                last_lat, last_lon = lat, lon
                last_sent = now
            except AuthError as e:
                print(f"API key rejected: {e}")
                if e.hint:
                    print(f"Hint: {e.hint}")
                sys.exit(1)
            except RateLimitError as e:
                print(f"Rate limited: {e}")
            except MeowError as e:
                print(f"Send failed: {e}")
                if e.hint:
                    print(f"Hint: {e.hint}")
    except KeyboardInterrupt:
        print(f"\nTrip total: {total_metres / 1000:.2f} km")
        print("Stopped. Goodbye!")
    finally:
        port.close()


if __name__ == "__main__":
    main()
