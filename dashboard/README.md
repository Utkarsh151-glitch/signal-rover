# Signal Atlas — STM32 Rover Dashboard

An interactive dashboard concept for mapping where wireless and digital communication faults occur as an STM32-based rover scans a room.

![Full dashboard preview](assets/dashboard-preview.png)

## What it shows

- A marked 2D floor plan with meter axes, north direction, entrance, windows, fixtures, Wi-Fi access point, rover route, and measurement points.
- Heatmap layers for RSSI, packet loss, latency, and UART errors.
- A point inspector with signal strength, packet loss, latency, UART errors, and decoded UART output.
- Scan replay, room scale inputs, a route profile, flagged locations, and CSV export.

## Run locally

The dashboard has two modes:

- **Demo mode.** Open [`index.html`](index.html) in a modern browser. It is plain HTML, CSS, and JavaScript, so there is nothing to install or build.
- **Live mode.** Run the bridge from the repository root with `python bridge/server.py` (add `--simulate` if there is no hardware), then open <http://localhost:8000>. Records arrive over the bridge's WebSocket. Click the map to take a measurement at that spot.

[`rover.html`](rover.html) is the phone page for driving the rover, served by the bridge at `/rover`. It has a joystick, a STOP button, and a live map: tap the spot, then press **Measure**. See the [project README](../README.md) for the hardware.

## Project images

| Lab concept visual | 3D rover concept |
| --- | --- |
| ![Rover in a lab concept](assets/rover-lab-concept.png) | ![3D rover component layout concept](assets/rover-3d-concept.png) |

[View the supplied dashboard reference image](assets/dashboard-reference.jpeg). The rover images are concept visuals from the project presentation; they are not verified photographs of a finished rover.

## Data and floor plan

In **demo mode**, the dashboard shows **illustrative data**, not rover measurements. Point 13 reproduces the presentation's example: `X = 2.40 m`, `Y = 1.80 m`, `RSSI = -72 dBm`, `packet loss = 11.5%`, `UART errors = 3`, and `HELLO PROFESSOR`. The other 23 readings are synthetic. Exports identify every row as `illustrative_demo`.

The 8 × 6 m room layout is also illustrative. The room inputs update axis and coordinate labels; fixtures and the path still represent the example room. The lower-left corner is `(0, 0)`. When the real room survey is available, update the floor-plan SVG in [`index.html`](index.html) and the points in [`app.js`](app.js).
