# Pi GPS Tracker

Log where you've been. This kit reads a GPS module, works out how far you've travelled, and sends
each position to your dashboard — a bike trip logger, a walk recorder, or a way to see where the dog
actually goes.

The technology behind it is quietly astonishing: your position comes from comparing how long radio
signals took to arrive from satellites carrying atomic clocks.

## What you'll learn
- How GPS works — triangulation using time, not distance
- Reading **NMEA**, the plain-text language GPS modules speak
- The **haversine formula**, for distance across a curved Earth
- Why "how far have I moved?" is the right question for a tracker

## What you'll need

### Hardware
- **Raspberry Pi** (any model with GPIO pins)
- **u-blox NEO-6M GPS module** (or similar) — usually comes with a small ceramic antenna
- **4 × jumper wires**
- **A window, or outdoors.** This is not optional — see below.

### Software
- Python 3 (comes pre-installed on your Pi)
- A free meow meow scratch account — sign up at [meowmeowscratch.com](https://meowmeowscratch.com)

## Before you start: GPS needs sky

GPS signals arrive from satellites 20,000 km up, at roughly the power of a car headlight seen from
that distance. They do not pass through buildings.

- **Indoors, away from a window:** no fix, ever. The module will blink hopefully for hours.
- **On a windowsill:** usually works, slowly.
- **Outdoors with a clear view:** works properly.

**The first fix takes several minutes** — sometimes 15 on a cold start. The receiver has to download
each satellite's orbital data at a painfully slow 50 bits per second before it can use it. Later
fixes take seconds because that data is cached.

If nothing happens for ten minutes on a windowsill, that's normal. Go outside.

## Wiring diagram

```
   NEO-6M                        Raspberry Pi
  ┌─────────┐
  │  VCC    ├──────────────────── Pin 1  (3.3V)
  │  GND    ├──────────────────── Pin 6  (Ground)
  │  TX     ├──────────────────── Pin 10 (GPIO15 / RXD)
  │  RX     ├──────────────────── Pin 8  (GPIO14 / TXD)
  └─────────┘
```

| NEO-6M pin | Raspberry Pi pin | What it does |
|---|---|---|
| VCC | Pin 1 (3.3V) | Power — check your board; some want 5 V |
| GND | Pin 6 (Ground) | Return path |
| TX | Pin 10 (**RXD**) | Module transmits, Pi receives |
| RX | Pin 8 (**TXD**) | Module receives, Pi transmits |

> **TX goes to RX, RX goes to TX.** Same crossover as
> [pi-presence-radar](https://github.com/meowmeowscratch/pi-presence-radar) and
> [pi-fingerprint-lock](https://github.com/meowmeowscratch/pi-fingerprint-lock).

Keep the antenna flat with its face pointing at the sky, away from the Pi — the Pi's processor and
HDMI output produce radio noise that can swamp a weak GPS signal.

## Step-by-step setup

### 1. Free up the serial port

```bash
sudo raspi-config
```

**Interface Options** → **Serial Port**:
- *"login shell accessible over serial?"* → **No**
- *"serial port hardware enabled?"* → **Yes**

Then `sudo reboot`.

### 2. Wire it up

With the Pi powered off. Mind the crossover.

### 3. Check data is arriving

```bash
cat /dev/serial0
```

You should see a flood of lines starting with `$GP` or `$GN`. That means the module is talking, even
before it has a fix. Press **Ctrl+C** to stop. If nothing appears, check the TX/RX crossover.

### 4. Install the required libraries

```bash
pip install -r requirements.txt
```

**pip** is Python's installer. This fetches **`meow-sdk`**, **`pyserial`** and **`pynmea2`**.

### 5. Get your API key

Sign up at [meowmeowscratch.com](https://meowmeowscratch.com), open account settings, copy your key.

> **Which kind of key should you use?** A **platform token** works across every app you own; an **app
> API key** works for one app only. For a Pi left running, use an **app API key**.

### 6. Set your API key

```bash
export MEOW_API_KEY="your-key-here"
```

### 7. Create your app

See [API setup](#api-setup): an app called `pi-gps-tracker` with a collection endpoint called
`positions`.

### 8. Run it

```bash
python gps_tracker.py
```

```
GPS tracker running
A first fix outdoors can take several minutes. Be patient.

  waiting for a fix...
Got a fix on 7 satellites!

[14:22:03] 51.507351, -0.127758  (7 sats, trip 0.00 km)
[14:24:11] 51.507892, -0.128441  (8 sats, trip 0.08 km)
```

> **A note on privacy:** location data is personal. These repos are public, but the *data* goes to
> your own meow meow scratch account. Think about who can see that app before sharing it, and be
> especially careful about tracking anyone else.

## Configuration

| Setting | Default | What it does |
|---|---|---|
| `MIN_MOVE_METRES` | `15` | Distance before logging a new position |
| `MIN_INTERVAL_S` | `10` | Minimum seconds between logs |
| `MIN_SATELLITES` | `4` | Fixes with fewer are ignored |
| `BAUD_RATE` | `9600` | Module's serial speed |

## How the code works

1. **Read a line** of NMEA text.
2. **Keep only GGA sentences** — the ones carrying position and satellite count.
3. **Parse** with `pynmea2`, skipping corrupted lines.
4. **Check the fix quality** and satellite count.
5. **Measure how far** you've moved with haversine.
6. **Log** if you've moved far enough and enough time has passed.

### How GPS actually works

Each satellite carries an atomic clock and continuously broadcasts "I am satellite 12, and the time
is exactly *now*."

Your receiver compares that against its own clock to work out how long the signal took. Radio travels
at the speed of light, so travel time gives **distance to that satellite**.

One distance puts you on a sphere. Two narrows it to a circle. Three gives two points, one of which is
absurd (in space). Four fixes it precisely — and corrects your receiver's own cheap clock at the same
time.

That's why satellite count matters. Three or four gives a position that might be hundreds of metres
out; seven or eight gives a good one. The script ignores fixes below `MIN_SATELLITES` for exactly
this reason.

### NMEA: the language GPS speaks

The module sends plain text, several lines a second:

```
$GPGGA,142203.00,5130.4410,N,00007.6655,W,1,07,1.2,35.0,M,47.0,M,,*47
```

Comma-separated fields: time, latitude, N/S, longitude, E/W, fix quality, satellite count, accuracy,
altitude. Different sentence types carry different facts — GGA has position, RMC has speed, GSV
describes the satellites in view.

`pynmea2` parses these into objects with named fields, so you write `msg.latitude` instead of
counting commas. Worth reading one raw line first, though, to see there's no magic in it.

Corrupted lines are normal — serial data isn't perfect — so a parse failure just skips that line.

### Haversine: distance on a curved Earth

You cannot use Pythagoras on latitude and longitude, for two reasons:

1. **The Earth is curved.** Straight-line distance through the planet isn't the distance you walk.
2. **Longitude degrees shrink.** One degree of longitude is ~111 km at the equator and nearly zero at
   the poles. One degree of latitude is always ~111 km.

The **haversine formula** handles both, working out the great-circle distance across the sphere.
It's the standard tool for "how far apart are these two coordinates?" and worth keeping.

### Why log by distance, not by time

The obvious design is to log every 30 seconds. It's wrong in both directions:

- **Parked:** you'd upload hundreds of identical positions overnight. Worse, GPS readings *wander*
  by several metres even when stationary, so your map fills with a fuzzy blob.
- **Moving fast:** 30 seconds at 60 km/h is half a kilometre between points — your route becomes a
  series of straight lines cutting corners.

Logging by **movement** fixes both. Stand still and nothing is recorded; move quickly and points come
often enough to trace the route. The 15 m threshold is comfortably larger than GPS wander, so a
parked tracker stays quiet.

## Troubleshooting

| What you see | What it means | How to fix it |
|---|---|---|
| `Could not open /dev/serial0` | Serial port still used by the console | raspi-config: hardware **on**, login shell **off** |
| Nothing from `cat /dev/serial0` | TX/RX not crossed | TX→RXD (pin 10), RX→TXD (pin 8) |
| Data arrives but never a fix | Indoors | Windowsill at minimum; outdoors is much better |
| First fix taking forever | Cold start | Normal — up to 15 minutes. Later fixes are quick |
| Fix keeps dropping | Weak signal or interference | Move the antenna away from the Pi; face it skyward |
| Position jumps around | Too few satellites | Raise `MIN_SATELLITES` |
| Garbled lines | Wrong baud rate | Most modules are 9600 |
| Logs while parked | GPS wander exceeding the threshold | Increase `MIN_MOVE_METRES` |

## API setup

1. **Sign up** at [meowmeowscratch.com](https://meowmeowscratch.com) and log in.
2. **Create an app** named exactly `pi-gps-tracker`.
3. **Add a collection endpoint** named exactly `positions`.
4. **Add these fields:**

   | Field name | Type | What it holds |
   |---|---|---|
   | `latitude` / `longitude` | number | Where you are |
   | `altitude_m` | number | Height above sea level |
   | `satellites` | number | How many were used |
   | `moved_metres` | number | Distance since the last fix |
   | `trip_metres` | number | Running total |
   | `recorded_at` | text | When recorded |

## Where to next

- **[pi-compass](https://github.com/meowmeowscratch/pi-compass)** — direction to go with your
  position.
- **[pi-presence-radar](https://github.com/meowmeowscratch/pi-presence-radar)** — another serial
  sensor, with the same TX/RX crossover.
- **[pi-step-counter](https://github.com/meowmeowscratch/pi-step-counter)** — measures distance
  travelled without needing sky.
- [meow meow scratch docs](https://meowmeowscratch.com/docs)
- [meow-sdk on GitHub](https://github.com/meowmeowscratch/meow-sdk)
