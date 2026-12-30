# Signal Rover

A small remote-controlled rover that maps Wi-Fi and BLE signal quality across a room.
An STM32 Blue Pill drives the motors and handles timing. An ESP32 measures Wi-Fi RSSI,
ping loss and round-trip time to the access point, and the RSSI of a fixed BLE beacon.
A Python bridge on a laptop records every point and serves a browser dashboard that draws
the heat maps. A phone page drives the rover.

![The rover prototype](paper/figures/fig3_prototype.jpeg)

## How it fits together

```
STM32 (stm32_node) --UART 115200--> ESP32 (esp32_link) --Wi-Fi TCP/UDP--> laptop bridge --WebSocket--> browser
motors, ultrasonic, dead-man stop    Wi-Fi RSSI, loss/RTT, BLE RSSI       records sessions      dashboard + /rover
```

![Block diagram: solid boxes are fitted and tested, dashed boxes are not fitted or untested](paper/figures/fig1_block.png)

The message formats for every link are in [firmware/PROTOCOL.md](firmware/PROTOCOL.md).

## Repository layout

| Folder | What is in it |
| --- | --- |
| [firmware/stm32_node](firmware/stm32_node) | Blue Pill sketch: L298N motor PWM, front HC-SR04, 500 ms dead-man stop, UART link to the ESP32 |
| [firmware/esp32_link](firmware/esp32_link) | ESP32 sketch: Wi-Fi RSSI, ICMP loss/RTT to the gateway, BLE beacon scan, link to the bridge |
| [firmware/rover_hwtest](firmware/rover_hwtest) | Hardware test sketch, read back over SWD by [tools/hwtest.py](tools/hwtest.py) |
| [bridge](bridge) | Laptop bridge (`server.py`), hardware simulator, laptop BLE beacon (Windows) |
| [dashboard](dashboard) | Heat-map dashboard (`index.html`) and the phone remote-control page (`rover.html`) |
| [docs](docs) | Wiring guide and the Blue Pill flashing guide |
| [tools](tools) | Flash script, firewall rules, hardware test |
| [paper](paper) | IEEE conference paper and the scripts that rebuild it from recorded sessions |

## Try it without hardware

The bridge has a simulator that stands in for the ESP32 and STM32:

```
pip install aiohttp
python bridge/server.py --simulate --no-beacon
```

Then open <http://localhost:8000> for the dashboard and <http://localhost:8000/rover> for the
drive page. Simulated records are tagged `simulated`, so they never mix with real data.
Sessions are saved in `data/sessions/`, which git ignores.

## Running on the rover

1. **STM32.** Flash `firmware/stm32_node` over SWD with an ST-Link:
   `.\tools\flash_stm32.ps1 -Sketch firmware\stm32_node`. [docs/FLASHING.md](docs/FLASHING.md)
   covers the driver, the clone-chip quirks and the Arduino core settings.
2. **ESP32.** Copy `firmware/esp32_link/config.example.h` to `config.h` (git-ignored) and set a
   2.4 GHz network. Build and upload with the ESP32 Arduino core.
3. **Laptop.** Join the same network and run `pip install -r bridge/requirements.txt`, then
   `python bridge/server.py`. The ESP32 finds the laptop by UDP broadcast. On Windows, the laptop
   also acts as the BLE beacon. If the phone can't reach the laptop, run
   [tools/allow_firewall.ps1](tools/allow_firewall.ps1).
4. **Drive.** Open `http://<laptop-ip>:8000/rover` on a phone, drive to a spot, stop, tap the spot
   on the map and press **Measure**.

Wiring is in [docs/rover_wiring.html](docs/rover_wiring.html) (also
[as a PDF](docs/Rover_Wiring_Guide.pdf)).

## Status

This is an early prototype. The table follows Table III of the paper.

| Capability | Status |
| --- | --- |
| Wi-Fi RSSI, ICMP loss and RTT, BLE RSSI per point | implemented, tested |
| Position-tagged records, IDW heat map, flags | implemented, tested |
| Remote drive, both directions | implemented, tested on the bench |
| Dead-man stop | implemented; bench and simulation |
| Front obstacle stop | implemented, not tested |
| Probe capture (TIM1 + DMA on PB12–PB15) | implemented, compiles, not tested |
| Odometry and heading fusion | designed; encoder and IMU not fitted |
| Autonomous driving, fault localization | not demonstrated |

The wheel encoder and IMU aren't fitted yet. Until they are, you mark each point's position by
tapping the map, and auto-marking is off.

## Paper

[paper/Signal_Rover_IEEE_revised.pdf](paper/Signal_Rover_IEEE_revised.pdf) describes the design and
the first measurements: a hand-carried survey (Dataset A) and a short rover run (Dataset B).
`make_figures.py` and `build_paper.py` rebuild the figures and the Word file from the recorded
sessions. The session files themselves are not in this repository.
[paper/AUDIT_RESPONSE.md](paper/AUDIT_RESPONSE.md) lists the changes made after the integrity audit.

Authors: Shreevatsa Yeelarthi, Utkarsh Vaibhav and Syed Adil, Department of Electronics and
Communication Engineering, SRM Institute of Science and Technology, Chennai.
