"""Build the revised IEEE conference paper (Word) from the session data and figures.

    paper/.venv/Scripts/python.exe paper/make_figures.py
    paper/.venv/Scripts/python.exe paper/build_paper.py        -> paper/Signal_Rover_IEEE_revised.docx

All numbers in the results come from data/sessions/*.jsonl (computed below), not typed by hand.
Inline markup in the text: *italic*, **bold**, _{subscript}, ^{superscript}, [[refkey]] or [[a,b]] citations.
"""
import json
import re
import statistics as st
from datetime import datetime, timedelta, timezone
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / 'paper'
FIG = PAPER / 'figures'
SESS = ROOT / 'data' / 'sessions'
OUT = PAPER / 'Signal_Rover_IEEE_revised.docx'
IST = timezone(timedelta(hours=5, minutes=30))

# ------------------------------------------------------------------ data
A_FILES = ['20261110-150740', '20261110-151643', '20261110-151931']
B_FILES = ['20261110-235022']


def load(names):
    out = []
    for n in names:
        out += [json.loads(l) for l in (SESS / f'{n}.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
    return out


A, B = load(A_FILES), load(B_FILES)


def col(D, k):
    return [r[k] for r in D if r.get(k) is not None]


def m(x, d=1):
    s = f'{x:.{d}f}'
    return s.replace('-', '−')


def stats(D, k):
    v = col(D, k)
    return dict(n=len(v), mean=st.mean(v), sd=st.stdev(v) if len(v) > 1 else 0, min=min(v), max=max(v)) if v else None


SA = {k: stats(A, k) for k in ('wifi_rssi', 'wifi_rssi_sd', 'loss_pct', 'rtt_median', 'jitter_ms', 'ble_rssi', 'co_channel_aps')}
SB = {k: stats(B, k) for k in ('wifi_rssi', 'wifi_rssi_sd', 'loss_pct', 'rtt_median', 'jitter_ms', 'ble_rssi', 'co_channel_aps')}
A_WEAK = [i + 1 for i, r in enumerate(A) if r['wifi_rssi'] < -73]
B_WEAK = [i + 1 for i, r in enumerate(B) if r['wifi_rssi'] < -73]
A_T0 = datetime.fromtimestamp(A[0]['ts'], IST)
A_T1 = datetime.fromtimestamp(A[-1]['ts'], IST)
B_T0 = datetime.fromtimestamp(B[0]['ts'], IST)
B_T1 = datetime.fromtimestamp(B[-1]['ts'], IST)
B_SPREAD = max(col(B, 'wifi_rssi')) - min(col(B, 'wifi_rssi'))
B_P1P2_DIST = ((B[0]['x'] - B[1]['x']) ** 2 + (B[0]['y'] - B[1]['y']) ** 2) ** 0.5
A_BLE_SAMPLES = col(A, 'ble_samples')
B_BLE_DEVICES = col(B, 'ble_devices')
N_TOTAL = len(A) + len(B)
assert all(r['loss_pct'] == 0 for r in A + B)

# ------------------------------------------------------------------ references (numbered by first citation)
REFS = {
    'bahl': 'P. Bahl and V. N. Padmanabhan, “RADAR: An in-building RF-based user location and tracking system,” in *Proc. IEEE INFOCOM*, Tel Aviv, Israel, 2000, vol. 2, pp. 775–784, doi: 10.1109/INFCOM.2000.832252.',
    'biswas': 'J. Biswas and M. Veloso, “WiFi localization and navigation for autonomous indoor mobile robots,” in *Proc. IEEE Int. Conf. Robot. Autom. (ICRA)*, Anchorage, AK, USA, 2010, pp. 4379–4384, doi: 10.1109/ROBOT.2010.5509842.',
    'somosi': 'G. L. Somosi and J. Pintér, “Design of an indoors Wi-Fi signal strength measuring mobile robot,” *Multidiszciplináris Tudományok*, no. 2, 2020 (in Hungarian), doi: 10.35925/j.multi.2020.2.39.',
    'rosheat': 'A. Bauer, “heatmap: Wi-Fi heat map generation with a mobile robot,” ROS package. [Online]. Available: https://wiki.ros.org/heatmap (accessed Nov. 17, 2026).',
    'husarion': 'Husarion, “Wi-Fi RSSI heatmap generation using ROSbot 2 PRO,” tutorial. [Online]. Available: https://husarion.com/tutorials/ros-projects/wifi-rssi-heatmap-generation (accessed Nov. 17, 2026).',
    'uiuc': 'ECE 445 Senior Design Laboratory, “Autonomous Wi-Fi mapping car,” student project report, Univ. of Illinois Urbana-Champaign. [Online]. Available: https://courses.grainger.illinois.edu/ece445/project.asp?id=12244 (accessed Nov. 17, 2026).',
    'munir': 'A. Munir and R. Parasuraman, “Analysis of exploration vs. exploitation in adaptive information sampling,” arXiv:2111.11384, Nov. 2021.',
    'buck50': 'M. R. Rubin, “buck50: Test and measurement firmware for ‘Blue Pill’ STM32F103 development board,” open-source software, 2020. [Online]. Available: https://github.com/thanks4opensource/buck50 (accessed Nov. 17, 2026).',
    'edla': 'J. P. Bentham, “EDLA: Remote logic analyser using the ESP32,” iosoft.blog, Apr.–Jun. 2022. [Online]. Available: https://iosoft.blog/edla (accessed Nov. 17, 2026).',
    'rm0008': 'STMicroelectronics, “RM0008 Reference manual: STM32F101xx, STM32F102xx, STM32F103xx, STM32F105xx and STM32F107xx advanced Arm-based 32-bit MCUs,” Rev. 21, Feb. 2021.',
    'siegwart': 'R. Siegwart, I. R. Nourbakhsh, and D. Scaramuzza, *Introduction to Autonomous Mobile Robots*, 2nd ed. Cambridge, MA, USA: MIT Press, 2011.',
    'borenstein': 'J. Borenstein and L. Feng, “Gyrodometry: A new method for combining data from gyros and odometry in mobile robots,” in *Proc. IEEE Int. Conf. Robot. Autom. (ICRA)*, Minneapolis, MN, USA, 1996, vol. 1, pp. 423–428, doi: 10.1109/ROBOT.1996.503813.',
    'fraden': 'J. Fraden, *Handbook of Modern Sensors: Physics, Designs, and Applications*, 5th ed. Cham, Switzerland: Springer, 2016.',
    'ds5319': 'STMicroelectronics, “STM32F103x8, STM32F103xB: Medium-density performance line Arm-based 32-bit MCU with 64 or 128 KB Flash, USB, CAN, 7 timers, 2 ADCs, 9 com. interfaces,” Datasheet DS5319, Rev. 20. [Online]. Available: https://www.st.com/resource/en/datasheet/stm32f103c8.pdf (accessed Nov. 17, 2026).',
    'l298': 'STMicroelectronics, “L298: Dual full-bridge driver,” datasheet. [Online]. Available: https://www.st.com/resource/en/datasheet/l298.pdf (accessed Nov. 17, 2026).',
    'mpu': 'InvenSense Inc., “MPU-6000 and MPU-6050 product specification,” Doc. PS-MPU-6000A-00, Rev. 3.4, Aug. 2013.',
    'esp32trm': 'Espressif Systems, “ESP32 technical reference manual,” Version 5.9, Oct. 2026.',
    'espidf': 'Espressif Systems, “ESP-IDF programming guide: Wi-Fi driver and ICMP echo (ping) APIs.” [Online]. Available: https://docs.espressif.com/projects/esp-idf/en/stable/esp32/ (accessed Nov. 17, 2026).',
    'stm32duino': 'STMicroelectronics, “Arduino_Core_STM32 (STM32duino),” v3.0.0, open-source software. [Online]. Available: https://github.com/stm32duino/Arduino_Core_STM32 (accessed Nov. 17, 2026).',
    'ieee80211': '*IEEE Standard for Information Technology—Telecommunications and Information Exchange between Systems—Local and Metropolitan Area Networks—Specific Requirements—Part 11: Wireless LAN Medium Access Control (MAC) and Physical Layer (PHY) Specifications*, IEEE Std 802.11-2024, 2025.',
    'rappaport': 'T. S. Rappaport, *Wireless Communications: Principles and Practice*, 2nd ed. Upper Saddle River, NJ, USA: Prentice Hall, 2002.',
    'kinsler': 'L. E. Kinsler, A. R. Frey, A. B. Coppens, and J. V. Sanders, *Fundamentals of Acoustics*, 4th ed. New York, NY, USA: Wiley, 2000.',
    'shepard': 'D. Shepard, “A two-dimensional interpolation function for irregularly-spaced data,” in *Proc. 23rd ACM Nat. Conf.*, New York, NY, USA, 1968, pp. 517–524, doi: 10.1145/800186.810616.',
    'sigrok': 'sigrok project, “PulseView,” open-source logic analyzer software. [Online]. Available: https://sigrok.org/wiki/PulseView (accessed Nov. 17, 2026).',
}

# ------------------------------------------------------------------ content
# Each item: ('h1', text) | ('h2', text) | ('p', text) | ('eq', text, n) | ('fig', file, caption, width_in)
#            | ('table', caption_title, header, rows, col_widths_in) | ('bullets', [..])
TITLE = 'A Low-Cost STM32–ESP32 Rover for Position-Tagged Wireless Link Measurement: Design and Early Prototype'
AUTHORS = [('Shreevatsa Yeelarthi', 'Department of Electronics and Communication Engineering', 'SRM Institute of Science and Technology', 'Chennai, India'),
           ('Utkarsh Vaibhav', 'Department of Electronics and Communication Engineering', 'SRM Institute of Science and Technology', 'Chennai, India'),
           ('Syed Adil', 'Department of Electronics and Communication Engineering', 'SRM Institute of Science and Technology', 'Chennai, India')]

ABSTRACT = (
    'The quality of embedded wireless links changes with position, yet bench instruments such as logic analyzers observe a single '
    'fixed point. This paper describes the design and an early prototype of a low-cost mobile platform that tags each link measurement '
    'with the position where it was taken. An STM32F103C8T6 controller drives a four-wheel skid-steer chassis through an L298N bridge '
    'and coordinates measurement stops; an ESP32 measures the Wi-Fi received signal strength (RSSI), the packet loss and round-trip time '
    'of ICMP echoes to the access point, and the RSSI of a Bluetooth Low Energy (BLE) beacon; a laptop bridge stores the records and '
    'serves browser pages for driving the rover and for inverse-distance-weighted maps. Timer-paced DMA capture of four probe lines, '
    'wheel odometry and gyro heading are designed and partly implemented but not yet validated on the moving rover. In two short indoor '
    f'sessions we logged {N_TOTAL} complete records: {len(A)} points with the node carried by hand (mean RSSI {m(SA["wifi_rssi"]["mean"])} dBm; '
    f'{len(A_WEAK)} points below a −73 dBm weak-signal threshold) and {len(B)} points with the node on the rover (mean '
    f'{m(SB["wifi_rssi"]["mean"])} dBm), all with 0 % packet loss. Positions were entered by hand on a floor plan. The results show that '
    'the measurement chain works end to end; autonomous driving, odometry accuracy and wired-bus decoding remain to be demonstrated.')
INDEX_TERMS = 'STM32, ESP32, received signal strength, Wi-Fi mapping, mobile robot, logic analyzer, inverse distance weighting'

CONTENT = []
H1 = lambda t: CONTENT.append(('h1', t))
H2 = lambda t: CONTENT.append(('h2', t))
P = lambda t: CONTENT.append(('p', t))
EQ = lambda t, n: CONTENT.append(('eq', t, n))
FIGURE = lambda f, c, w=3.4: CONTENT.append(('fig', f, c, w))
TABLE = lambda cap, hdr, rows, widths: CONTENT.append(('table', cap, hdr, rows, widths))

# I. Introduction ------------------------------------------------------------
H1('Introduction')
P('Embedded and Internet-of-Things systems depend on links such as UART, SPI, I2C, Wi-Fi and Bluetooth. The quality of these links '
  'is not constant: distance, obstacles, interference and wiring all change it, so a link that works at one spot can fail a few metres away.')
P('Logic analyzers and protocol testers capture such links with good timing resolution, but at one fixed test point. Handheld Wi-Fi '
  'surveys, on the other hand, depend on the operator noting where each reading was taken. Robots that sample Wi-Fi signal strength '
  'over a floor plan already exist [[bahl,biswas,somosi,rosheat,husarion,uiuc]]; they build radio maps for localization or coverage '
  'and do not capture wired buses.')
P('We are building a low-cost platform that combines both on one STM32 controller and tags every record with its position. This '
  'paper reports its design and an early prototype. Our contributions, with their status in Table III, are: (i) a hardware architecture '
  'and pin allocation that places motor control, ranging, inertial and encoder interfaces, a wireless link monitor and four probe '
  'inputs on one STM32 board; (ii) a measurement chain from the STM32 and ESP32 to position-tagged records and browser maps, tested '
  f'on hardware with {N_TOTAL} records; (iii) a remote-control interface with a dead-man stop in the motor controller; and (iv) designs '
  'for timer-paced probe capture, odometry and adaptive re-scanning, which are not yet validated.')
P('Section II reviews related work. Sections III and IV describe the architecture and hardware, Section V the firmware and algorithms, '
  'Section VI the evaluation plan, and Section VII the prototype results and limitations. Section VIII concludes.')

# II. Related work -------------------------------------------------------------
H1('Related Work')
P('*Signal-strength mapping.* RADAR located users indoors from Wi-Fi signal strength recorded at known positions [[bahl]]. Biswas and '
  'Veloso had a mobile robot collect Wi-Fi signal strength over a mapped building and used it for localization and navigation [[biswas]]. '
  'Somosi and Pintér designed a mobile robot dedicated to indoor Wi-Fi signal-strength mapping [[somosi]]. The ROS *heatmap* package '
  'plans a coverage path, samples Wi-Fi strength along it and interpolates a heat map [[rosheat]], and similar ROS 2 workflows are '
  'published for commercial robots [[husarion]]. A student project at the University of Illinois built an ESP32-based car that maps '
  'Wi-Fi RSSI into a heat map [[uiuc]]; we cite it as context, not as peer-reviewed work. Munir and Parasuraman analyse how a robot should '
  'choose sampling points when mapping an unknown spatial field, which is directly relevant to adaptive re-scanning [[munir]].')
P('*Low-cost logic analyzers.* The open-source buck50 firmware turns the STM32 “Blue Pill” into a test and measurement '
  'instrument [[buck50]], and EDLA is an ESP32-based logic analyser that is controlled remotely over Wi-Fi [[edla]]. Both are stationary '
  'instruments. Our capture routine was written separately and uses no buck50 code; buck50 is cited as prior work only. The STM32F1 '
  'timers and DMA that make CPU-free sampling possible are described in [[rm0008]].')
P('*Position estimation.* Wheel odometry is covered in [[siegwart]], and combining gyroscope and odometry increments ("gyrodometry") in '
  '[[borenstein]]; inertial and ultrasonic sensors are treated in [[fraden]].')
P('*Gap.* Robots that map RSSI and low-cost analyzers that capture wired buses, including remotely, both exist. We found none that '
  'ties wired-bus capture results to the position of a mobile platform. Our prototype does not yet demonstrate this combination: so '
  'far only the wireless part has been tested on hardware.')

# III. Architecture -------------------------------------------------------------
H1('System Architecture')
H2('Overview')
P('Fig. 1 shows the system as built. The STM32F103C8T6 [[ds5319]] is the real-time controller: motor PWM and direction, ultrasonic '
  'timing, heading and measurement stops. The ESP32 [[esp32trm]] runs the Wi-Fi and BLE stacks, so radio activity does not disturb the '
  'STM32 timing. The two boards exchange checksummed ASCII lines over a 115 200 Bd UART. The ESP32 sends JSON records to a Python bridge '
  'on a laptop over TCP; the bridge stores them and serves two browser pages over WebSocket. A phone hotspot acts as the Wi-Fi access '
  'point (AP) under test, and the laptop advertises a BLE beacon.')
FIGURE('fig1_block.png', 'Fig. 1. System as built. Solid boxes are fitted and tested; dashed boxes are not fitted on the rover or '
       'not yet tested. Dashed arrows are Wi-Fi links.')
H2('Rover')
P('The prototype is a four-wheel skid-steer chassis with four TT gear motors. Both left motors are wired in parallel to channel A of an '
  'L298N dual full bridge [[l298]] and both right motors to channel B. TIM2 generates 1 kHz PWM on the two enable inputs; four GPIO '
  'lines set the direction. One HC-SR04 ultrasonic sensor faces forward. An LM393 slot encoder on one wheel and an MPU-6050-compatible '
  'IMU [[mpu]] are part of the design but are not yet fitted on the chassis.')
H2('Wireless monitoring')
P('At each stop the ESP32 takes 20 RSSI readings 50 ms apart, sends 50 ICMP echo requests 20 ms apart to the AP and computes loss and '
  'round-trip time (RTT) from the replies, runs 50 UDP echoes to the laptop for comparison, scans 3 s for the BLE beacon, and counts '
  'other APs on the same channel [[espidf]]. Echoes go to the AP rather than the laptop so that loss and RTT describe the link from the '
  'node to the AP, without the laptop’s own Wi-Fi hop. IEEE 802.11 [[ieee80211]] defines the physical and MAC layers; the RSSI '
  'value itself is reported by the ESP32 Wi-Fi driver and is implementation-specific.')
H2('Digital signal analysis (designed)')
P('Four probe inputs, CH0–CH3 on PB12–PB15, are reserved for capturing UART, GPIO and PWM signals at each stop. The capture '
  'routine is implemented (Section V-C) but has not been run on hardware, and no decoder is implemented yet.')
H2('Laptop bridge and browser pages')
P('The bridge (Python 3, aiohttp) appends every record to a session file in JSON Lines and CSV form. It serves a dashboard that shows '
  'the points on a floor plan, an inverse-distance-weighted (IDW) map, a per-point inspector and threshold flags, and a remote-control '
  'page with a joystick and a tap-to-place measurement button (Fig. 6). The dashboard is a browser application, not a Matplotlib '
  'program; the figures in this paper are drawn with Matplotlib directly from the stored session files.')

# IV. Hardware -------------------------------------------------------------------
H1('Hardware Implementation')
H2('Pin allocation')
P('Table I lists the pin allocation of the prototype and the state of each function. The IMU sits on I2C2 (PB10/PB11) to leave the '
  'TIM4 pins free. The echo input PB7 and the probe inputs PB12–PB15 are five-volt-tolerant (FT) pins according to the pin table in '
  '[[ds5319]], so the 5 V echo of the HC-SR04 connects directly; pins that are not FT, such as PA0–PA7, PB0 and PB1, must not see '
  '5 V. The L298N has no standby input, so PC13 drives only the on-board LED. Four GPIO lines are spare.')
TABLE('TABLE I\nSTM32 Pin Allocation of the Prototype',
      ['Function', 'Pin(s)', 'Peripheral', 'Status'],
      [['Motor speed ENA, ENB', 'PA0, PA1', 'TIM2 CH1/CH2, 1 kHz PWM', 'fitted, tested'],
       ['Motor direction IN1–IN4', 'PB0, PB1, PB8, PB9', 'GPIO out', 'fitted, tested'],
       ['Front ultrasonic Trig, Echo', 'PA2, PB7', 'GPIO out, EXTI7', 'fitted, bench readings'],
       ['Wheel encoder (one)', 'PA6', 'EXTI6', 'not fitted'],
       ['IMU SCL, SDA', 'PB10, PB11', 'I2C2', 'bench-tested, not fitted'],
       ['ESP32 link TX, RX', 'PA9, PA10', 'USART1, 115 200 Bd', 'fitted, tested'],
       ['Probe CH0–CH3', 'PB12–PB15', 'GPIO in, TIM1→DMA1 Ch5', 'built, not tested'],
       ['Status LED', 'PC13', 'GPIO out', '—'],
       ['Spare', 'PA4, PA5, PA7, PA8, PB5, PB6', '—', '—']],
      [1.05, 0.85, 0.95, 0.6])
H2('Power and signal levels')
P('Two 3000 mAh Li-ion cells in series (7.4 V nominal, 8.4 V full) feed, through a fuse and a switch, the motor supply terminal of the '
  'L298N and an LM2596 buck converter set to 5.0 V. The buck converter supplies the Blue Pill, the ESP32 and the HC-SR04. The Blue '
  'Pill’s 3.3 V regulator supplies the IMU and the encoder, whose outputs are therefore 3.3 V logic. The L298N loses roughly 2 V in '
  'its output stage [[l298]], so the 3–6 V motors receive at most about 6 V, and the firmware limits the PWM duty to 80 %. The '
  'UART between the STM32 and the ESP32 is 3.3 V on both sides. All grounds are joined.')
P('Bring-up exposed two practical points. The motors did not turn while the L298N motor terminal was fed from the 5 V rail, because the '
  'bridge drop left too little voltage; they turned once it was fed from the battery. On our L298N module the enable pin of each channel '
  'had to be identified with a multimeter, because the jumper header layout differs between modules.')

# V. Firmware -------------------------------------------------------------------
H1('Firmware and Algorithms')
P('Fig. 2 shows the measurement cycle as tested. The STM32 firmware uses the STM32duino core [[stm32duino]]; the ESP32 firmware uses '
  'the Arduino-ESP32 core 3.3.12, which is built on ESP-IDF [[espidf]].')
FIGURE('fig2_cycle.png', 'Fig. 2. Measurement cycle as tested. The dashed box lists the steps that are designed but not yet tested.')
H2('STM32–ESP32 protocol')
P('Every message is one ASCII line, $TYPE,fields\\*CS, where CS is the XOR of the characters between $ and \\*. A receiver discards lines '
  'with a wrong checksum and counts them. For a measurement stop the ESP32 sends MEAS with the position; the STM32 stops the motors, '
  'answers ACK, collects gyroscope samples for 1.5 s while standing still to re-estimate the gyro bias, and returns its heading record.')
H2('Remote control and safety')
P('While the operator holds the joystick, the browser sends a drive command every 100 ms. The ESP32 forwards it to the STM32 with a '
  '500 ms time-to-live, and a 1 kHz SysTick interrupt in the STM32 sets both PWM duties and all direction lines to zero when that time '
  'expires. The cut-off therefore does not depend on the main loop, the ESP32 or the network. In addition, the bridge sends a stop '
  'when the browser that was driving disconnects, the ESP32 sends a stop when its link to the bridge drops, and forward motion is '
  'refused while the front sensor reads less than 20 cm on two consecutive measurements. On the bench, timed motor runs ended on '
  'schedule with this kind of interrupt-driven cut-off; the complete chain from browser to motor was exercised in a software simulator, '
  'and its stopping time has not yet been measured on the floor.')
H2('Timer-paced probe capture (implemented, not tested)')
P('TIM1 runs at the sampling frequency')
EQ('f_{s} = f_{TIM} / ((PSC + 1)(ARR + 1))', 1)
P('and each update event triggers DMA1 Channel 5. With f_{TIM} = 72 MHz, PSC = 0 and ARR = 71, f_{s} = 1 MS/s. RM0008 requires the GPIO '
  'registers to be accessed as 32-bit words [[rm0008]], so the DMA reads GPIOB_IDR as a word and stores its lower half-word: each sample '
  'is 16 bits, and bits 12–15 hold CH0–CH3. For a signal with baud rate B the oversampling ratio is')
EQ('OSR = f_{s} / B', 2)
P('which is about 8.7 at 115 200 Bd. The present buffer of 2048 samples (4 KB) covers 2.05 ms, about 236 bit periods or 23 UART '
  'characters; a 12 KB buffer would cover 6.1 ms. These are design figures. The routine compiles (42 KB of flash with the rest of the '
  'firmware) but is disabled in the tested firmware and has not been run on hardware.')
H2('UART decoding and PWM measurement (designed)')
P('The planned decoder estimates the bit period T_{b} from the capture and the baud rate as')
EQ('B = 1 / T_{b}', 3)
P('Taking T_{b} as the shortest pulse assumes that the capture contains at least one isolated bit, so we will use the mode of a '
  'pulse-width histogram instead. Each bit is then sampled at mid-period and a framing error is counted when the stop bit is low. For a '
  'PWM signal, the high time t_{H} and low time t_{L} give the duty cycle')
EQ('D = t_{H} / (t_{H} + t_{L}) × 100 %', 4)
H2('Position and heading (designed; partly implemented)')
P('With N_{L} and N_{R} encoder counts in one update interval, N_{cpr} counts per wheel revolution, wheel radius r and track width b '
  '[[siegwart]], each wheel travels')
EQ('Δs_{L,R} = 2πr N_{L,R} / N_{cpr}', 5)
P('and the centre displacement and encoder heading change are')
EQ('Δs = (Δs_{R} + Δs_{L}) / 2', 6)
EQ('Δθ_{enc} = (Δs_{R} − Δs_{L}) / b', 7)
P('The pose is updated by')
EQ('x_{k+1} = x_{k} + Δs cos(θ_{k} + Δθ/2)', 8)
EQ('y_{k+1} = y_{k} + Δs sin(θ_{k} + Δθ/2)', 9)
P('where Δθ combines the gyroscope and encoder increments with a weight 0 ≤ α ≤ 1:')
EQ('Δθ = α ω_{z}Δt + (1 − α) Δθ_{enc}', 10)
P('This is a weighted fusion of two relative increments, in the spirit of gyrodometry [[borenstein]], not a complementary filter: '
  'neither term is an absolute heading reference, so heading drift stays unbounded over long runs. The prototype firmware supports one '
  'encoder, so it scales that wheel’s distance by the commanded wheel-speed ratio and takes the heading from the gyroscope alone. '
  'The IMU we fitted on the bench reports WHO_AM_I 0x70 (an MPU-6500-class part) and its Z-axis gyroscope gives no signal; the firmware '
  'therefore estimates the vertical from gravity and projects the gyroscope vector onto it, so the board can be mounted on its edge.')
H2('Ultrasonic ranging')
P('The HC-SR04 is triggered every 60 ms with a 12 µs pulse, and edge interrupts on the echo pin time the echo width t_{e}. '
  'The distance is')
EQ('d = v_{s} t_{e} / 2', 11)
P('with v_{s} ≈ 331.3 + 0.606 T_{C} m/s at air temperature T_{C} in °C [[kinsler]]; the firmware uses 343 m/s (20 °C). '
  'An echo longer than 25 ms is treated as "nothing within about 4 m". With a single sensor there is no cross-talk to manage.')
H2('Wireless link metrics')
P('The ESP32 averages the 20 RSSI readings because a single reading is affected by fast fading [[rappaport]]; a 1 s window removes '
  'only part of it. With N_{tx} = 50 echo requests and N_{rx} replies, the packet loss is')
EQ('L = (N_{tx} − N_{rx}) / N_{tx} × 100 %', 12)
P('We report the median RTT, because occasional slow replies skew the mean; the mean and the standard deviation (jitter) are logged too.')
H2('Spatial map and weak-zone flags')
P('The dashboard estimates a metric z at a location p from the measured points p_{i} by inverse-distance weighting [[shepard]]:')
EQ('ẑ(p) = Σ_{i} w_{i} z_{i} / Σ_{i} w_{i},   w_{i} = 1 / ‖p − p_{i}‖^{2}', 13)
P('The map is shown only near the data: at full strength within 0.5 m of the nearest sample, fading to nothing at 1.5 m, so it does not '
  'extrapolate across unsampled parts of the room. A point is flagged as weak when its RSSI is below γ_{R} = −73 dBm or its '
  'loss is above γ_{L} = 8 %. These are working thresholds chosen for this study, not values taken from a standard. Re-scanning '
  'flagged zones on a finer grid [[munir]] is designed but not implemented.')

# VI. Evaluation plan ----------------------------------------------------------------
H1('Evaluation Methodology')
P('Table II lists the targets for the full evaluation, the reason for each and its present status. For map quality we will compare the '
  'interpolated map with a dense reference grid of M points by')
EQ('RMSE = √((1/M) Σ_{j} (ẑ_{j} − z_{j})^{2})', 14)
P('and repeatability by scanning the same path twice. UART decoding will be checked against a PulseView/sigrok capture [[sigrok]] of a '
  'known transmitter, and the AP will stay in one place for all runs.')
TABLE('TABLE II\nEvaluation Targets, Their Basis and Present Status',
      ['Parameter', 'Target', 'Basis', 'Status'],
      [['UART decoding accuracy', '> 95 % of characters', 'decoder errors small next to the link errors to be detected', 'not implemented'],
       ['Position error', '< 20 cm over < 5 m', 'below half of the 0.5 m map grid', 'not tested (encoder, IMU not fitted)'],
       ['Valid points per run', '≥ 20', '5 m × 4 m room at 1 m spacing', f'{len(A)} (hand-carried), {len(B)} (rover)'],
       ['Operating time', '≥ 20 min', '20 points × about 45 s, driving included', 'not measured']],
      [0.85, 0.75, 1.15, 0.7])

# VII. Results -------------------------------------------------------------------------
H1('Prototype Results and Discussion')
H2('Prototype and bench tests')
P('Fig. 3 shows the prototype: the chassis with four motors, the STM32 and ESP32 boards, the battery pack with its protection board '
  'and two HC-SR04 sensors on 3D-printed brackets. Only the front sensor is used; the rear one gave no echo in bench tests. Table III '
  'summarises what has been tested. With the wheels lifted, each side was driven forward and in reverse at 65 % duty and both sides '
  'together at 70 %, and the operator confirmed the direction of every wheel; the controller did not reset under motor load. The front '
  'sensor returned plausible distances (22–35 cm) for nearby objects but has not been calibrated against a tape. On the bench the '
  'IMU completed 2940 consecutive reads without an I2C error. Motor current and battery voltage under load were not measured.')
FIGURE('fig3_prototype.jpeg', 'Fig. 3. Prototype during assembly: STM32 board, ESP32 node, battery pack with protection board and '
       'two HC-SR04 sensors on 3D-printed brackets (only the front sensor is used).')
TABLE('TABLE III\nStatus of Each Capability',
      ['Capability', 'Status', 'Evidence'],
      [['Wi-Fi RSSI, ICMP loss and RTT, BLE RSSI per point', 'implemented, tested', f'{N_TOTAL} records in two sessions'],
       ['Position-tagged records, IDW map, flags', 'implemented, tested', 'Figs. 4–6'],
       ['Remote drive, both directions', 'implemented, tested on bench', 'wheels lifted, observed'],
       ['Dead-man stop', 'implemented; bench and simulation', 'floor stopping time not measured'],
       ['Front obstacle stop', 'implemented, not tested', '—'],
       ['Probe capture (TIM1 + DMA)', 'implemented, not tested', 'compiles'],
       ['UART decoding, PWM duty', 'designed', '—'],
       ['Odometry, heading fusion', 'designed; firmware partly written', 'encoder, IMU not fitted'],
       ['Autonomous driving, adaptive re-scan', 'designed', '—'],
       ['Fault localization', 'not demonstrated', '—']],
      [1.45, 1.05, 0.95])
H2('Measurement sessions')
P(f'*Dataset A* was recorded on {A_T0:%d %B %Y} between {A_T0:%H:%M} and {A_T1:%H:%M} IST with the STM32 and ESP32 on a breadboard '
  f'carried by hand, a phone hotspot as the AP (2.4 GHz, channel {A[0]["channel"]}) and the laptop as the BLE beacon. The operator '
  f'logged {len(A)} points on a 10 m × 6 m floor plan. *Dataset B* was recorded on {B_T0:%d %B %Y} between {B_T0:%H:%M} and '
  f'{B_T1:%H:%M} IST with the node on the rover and a second phone hotspot as the AP (channel {B[0]["channel"]}); the operator drove '
  f'the rover from the remote-control page, stopped it, tapped its position on an 8 m × 6 m plan and requested a measurement, '
  f'{len(B)} times. In both sessions the positions were entered by hand and not checked with a tape. Development sessions from the '
  'preceding day were excluded because they used an earlier link test (UDP echoes to the laptop) and repeated positions while the '
  'firmware was being debugged. Table IV summarises both datasets, Table V lists the records of Dataset B, and Figs. 4 and 5 are drawn '
  'from the same session files.')


def rng(s, d=1):
    return f'{m(s["min"], d)} to {m(s["max"], d)}'


TABLE('TABLE IV\nSummary of the Two Measurement Sessions',
      ['Quantity', 'Dataset A (hand-carried)', 'Dataset B (rover)'],
      [['Points', f'{len(A)}', f'{len(B)}'],
       ['Wi-Fi RSSI, mean (SD) [dBm]', f'{m(SA["wifi_rssi"]["mean"])} ({SA["wifi_rssi"]["sd"]:.1f})', f'{m(SB["wifi_rssi"]["mean"])} ({SB["wifi_rssi"]["sd"]:.1f})'],
       ['Wi-Fi RSSI, range [dBm]', rng(SA['wifi_rssi']), rng(SB['wifi_rssi'])],
       ['Within-point RSSI SD [dB]', f'{SA["wifi_rssi_sd"]["min"]:.1f}–{SA["wifi_rssi_sd"]["max"]:.1f}', f'{SB["wifi_rssi_sd"]["min"]:.1f}–{SB["wifi_rssi_sd"]["max"]:.1f}'],
       ['Packet loss to AP (50 echoes)', '0 % at every point', '0 % at every point'],
       ['Median RTT to AP [ms]', f'{SA["rtt_median"]["min"]:g}–{SA["rtt_median"]["max"]:g}', f'{SB["rtt_median"]["min"]:g}–{SB["rtt_median"]["max"]:g}'],
       ['BLE beacon RSSI [dBm]', f'{rng(SA["ble_rssi"])} (mean {m(SA["ble_rssi"]["mean"])})', 'not detected'],
       ['Other APs on the channel', f'{SA["co_channel_aps"]["min"]:.0f}–{SA["co_channel_aps"]["max"]:.0f}', f'{SB["co_channel_aps"]["min"]:.0f}–{SB["co_channel_aps"]["max"]:.0f}'],
       ['Points flagged weak (< −73 dBm)', f'{len(A_WEAK)} of {len(A)}', f'{len(B_WEAK)} of {len(B)}']],
      [1.3, 1.1, 1.05])
FIGURE('fig4_heatmaps.png', 'Fig. 4. Wi-Fi RSSI maps drawn from the session files with the dashboard’s IDW and mask: (a) Dataset '
       'A, (b) Dataset B. Squares mark points below the −73 dBm threshold. Positions were entered by hand.')
P(f'In Dataset A the RSSI ranged from {m(SA["wifi_rssi"]["min"])} to {m(SA["wifi_rssi"]["max"])} dBm and {len(A_WEAK)} of the {len(A)} '
  'points fell below the weak-signal threshold, while no point lost a single echo. The BLE beacon was heard at every point, with 1 to '
  f'{max(A_BLE_SAMPLES)} advertisements per 3 s scan. In Dataset B the four points lie in a 3.4 m × 0.6 m strip near the '
  f'start, yet the RSSI spans {B_SPREAD:.1f} dB (Fig. 5); P01 and P02, {B_P1P2_DIST:.1f} m apart, '
  f'differ by {B[0]["wifi_rssi"] - B[1]["wifi_rssi"]:.1f} dB. The mean RSSI was {m(SB["wifi_rssi"]["mean"], 2)} dBm, no point was '
  f'flagged, and the median RTT was 5–7.5 ms except at P01 ({B[0]["rtt_median"]:g} ms). The BLE beacon was not detected at any '
  f'point of Dataset B, although {min(B_BLE_DEVICES)}–{max(B_BLE_DEVICES)} other BLE devices were heard; the beacon state was not '
  'logged, so the cause is not established.')
FIGURE('fig5_rssi_bars.png', 'Fig. 5. Wi-Fi RSSI at each stop of Dataset B; error bars are the standard deviation of the 20 readings '
       'at that stop. Values are the stored session values.')
TABLE('TABLE V\nRecords of Dataset B (Node on the Rover)',
      ['Point', 'x, y [m]', 'RSSI [dBm]', 'SD [dB]', 'Loss', 'Median RTT [ms]'],
      [[f'P{i + 1:02d}', f'{r["x"]:.2f}, {r["y"]:.2f}', m(r['wifi_rssi']), f'{r["wifi_rssi_sd"]:.2f}', f'{r["loss_pct"]:.0f} %',
        f'{r["rtt_median"]:g}'] for i, r in enumerate(B)],
      [0.42, 0.75, 0.6, 0.48, 0.42, 0.78])
P('A correction to our earlier draft: its RSSI bar chart was a dashboard screenshot whose bars used a different scale from the axis '
  'labels, so the bars could not be read correctly against the axis (for example, the −49.2 dBm bar lined up with about −57 '
  'dBm). The stored values were correct and are the ones reported here; the dashboard has been fixed, and Fig. 5 is drawn directly '
  'from the session file.')
FIGURE('fig6_rover_page.png', 'Fig. 6. Remote-control page with the four points of Dataset B, re-rendered after the session from the '
       'stored session file. The rover was switched off at that time, so the link indicators show it as offline.')
H2('Discussion and limitations')
P('The sessions show that the chain from the STM32 and ESP32 to stored, position-tagged records and maps works on hardware, and that '
  'RSSI changes markedly over a few metres, which a single fixed test point cannot reveal. They do not show more than that. Each dataset '
  'is one pass in one room with no repeated points, so measurement repeatability is not established. The AP position was not recorded, '
  'so the RSSI differences cannot be attributed to distance, obstacles or the operator’s body. Positions were entered by hand and '
  'not checked against a tape. Odometry, UART decoding, autonomous driving, adaptive re-scanning and fault localization were not tested. '
  'Odometry will drift with wheel slip and encoder resolution, so the position target applies only to short paths; ultrasonic sensors '
  'can miss soft or angled surfaces; and the probe capture is limited by the 1 MS/s rate and the buffer length. The platform is meant for '
  'short indoor tests, and each map describes the conditions at the time of the scan only.')

# VIII. Conclusion --------------------------------------------------------------------
H1('Conclusion')
P('We have presented the design and an early prototype of a low-cost STM32 and ESP32 platform that tags wireless link measurements '
  f'with position. The tested part, the measurement chain from the radios to stored records and masked maps, produced {N_TOTAL} '
  'complete records in two sessions, and a weak-signal threshold flagged '
  f'{len(A_WEAK)} of {len(A)} points in the hand-carried survey. The remaining parts are designed, and some are implemented: '
  'probe capture, odometry and heading fusion, and autonomous and adaptive scanning. Next we will fit the encoder and IMU and measure '
  'position error against a tape, measure the stopping distance of the dead-man stop on the floor, repeat scans to quantify '
  'repeatability, run the probe capture on a known UART transmitter and compare it with PulseView, and compare fixed-grid and adaptive '
  'scanning against the targets in Table II.')

ACK = ('Parts of the firmware, the dashboard and the text of this revision were drafted with the help of an AI assistant (Claude, '
       'Anthropic). The authors reviewed the material, ran every hardware test reported here and are responsible for the content.')
DATA = ('The session files of Datasets A and B (JSON Lines and CSV) and the scripts that produce Figs. 1, 2, 4 and 5 and the numbers '
        'in Tables IV and V are available from the authors on request.')

# ------------------------------------------------------------------ citation numbering
order = []


def _collect(text):
    for grp in re.findall(r'\[\[([^\]]+)\]\]', text):
        for k in grp.split(','):
            k = k.strip()
            if k not in REFS:
                raise KeyError(f'unknown reference {k}')
            if k not in order:
                order.append(k)


for item in CONTENT:
    for part in item[1:]:
        if isinstance(part, str):
            _collect(part)
        elif isinstance(part, list):
            for row in part:
                for cell in (row if isinstance(row, list) else [row]):
                    if isinstance(cell, str):
                        _collect(cell)
unused = [k for k in REFS if k not in order]
if unused:
    raise SystemExit(f'references never cited: {unused}')
NUM = {k: i + 1 for i, k in enumerate(order)}


def cite(text):
    def sub(mo):
        nums = sorted(NUM[k.strip()] for k in mo.group(1).split(','))
        # compress runs: [1]-[3]
        out, i = [], 0
        while i < len(nums):
            j = i
            while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
                j += 1
            out.append(f'[{nums[i]}]–[{nums[j]}]' if j - i >= 2 else ', '.join(f'[{n}]' for n in nums[i:j + 1]))
            i = j + 1
        return ', '.join(out)
    return re.sub(r'\[\[([^\]]+)\]\]', sub, text)


# ------------------------------------------------------------------ docx helpers
FONT = 'Times New Roman'
TOKEN = re.compile(r'(\*\*.+?\*\*|\*.+?\*|_\{.+?\}|\^\{.+?\})')


def add_runs(par, text, size=10, bold=False, italic=False):
    text = cite(text).replace('\\*', '\x00')   # \* = a literal asterisk, not italic markup
    for tok in TOKEN.split(text):
        if not tok:
            continue
        b, i, sub, sup = bold, italic, False, False
        if tok.startswith('**'):
            tok, b = tok[2:-2], True
        elif tok.startswith('*'):
            tok, i = tok[1:-1], True
        elif tok.startswith('_{'):
            tok, sub = tok[2:-1], True
        elif tok.startswith('^{'):
            tok, sup = tok[2:-1], True
        r = par.add_run(tok.replace('\x00', '*'))
        r.font.name = FONT
        r._element.rPr.rFonts.set(qn('w:eastAsia'), FONT)
        r.font.size = Pt(size)
        r.bold, r.italic = b, i
        if sub:
            r.font.subscript = True
        if sup:
            r.font.superscript = True
    return par


def fmt(par, align=WD_ALIGN_PARAGRAPH.JUSTIFY, before=0, after=0, indent=None, keep=False, line=None):
    pf = par.paragraph_format
    par.alignment = align
    pf.space_before, pf.space_after = Pt(before), Pt(after)
    if indent is not None:
        pf.first_line_indent = Inches(indent)
    if keep:
        pf.keep_with_next = True
    pf.widow_control = True
    if line:
        pf.line_spacing = line
    return par


ROMAN = ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X']
sec_no, sub_no = 0, 0


def heading1(doc, text):
    global sec_no, sub_no
    p = doc.add_paragraph()
    r = add_runs(p, f'{ROMAN[sec_no]}. ' + text.upper(), size=10)
    for run in p.runs:
        run.font.small_caps = False
    sec_no += 1
    sub_no = 0
    return fmt(p, WD_ALIGN_PARAGRAPH.CENTER, before=8, after=4, keep=True)


def heading2(doc, text):
    global sub_no
    p = doc.add_paragraph()
    add_runs(p, f'{chr(65 + sub_no)}. {text}', size=10, italic=True)
    sub_no += 1
    return fmt(p, WD_ALIGN_PARAGRAPH.LEFT, before=4, after=2, keep=True)


def body(doc, text):
    p = doc.add_paragraph()
    add_runs(p, text)
    return fmt(p, indent=0.18)


def equation(doc, text, n, col_w):
    p = doc.add_paragraph()
    ts = p.paragraph_format.tab_stops
    ts.add_tab_stop(Inches(col_w / 2), WD_TAB_ALIGNMENT.CENTER)
    ts.add_tab_stop(Inches(col_w), WD_TAB_ALIGNMENT.RIGHT)
    add_runs(p, '\t' + text + f'\t({n})', italic=False)
    return fmt(p, WD_ALIGN_PARAGRAPH.LEFT, before=3, after=3)


def figure(doc, path, caption, width):
    p = doc.add_paragraph()
    p.add_run().add_picture(str(path), width=Inches(width))
    fmt(p, WD_ALIGN_PARAGRAPH.CENTER, before=4, after=2, keep=True)
    c = doc.add_paragraph()
    add_runs(c, caption, size=8)
    fmt(c, WD_ALIGN_PARAGRAPH.JUSTIFY, after=6)


def set_cell_border(cell, **edges):
    tcPr = cell._tc.get_or_add_tcPr()
    borders = tcPr.find(qn('w:tcBorders'))
    if borders is None:
        borders = OxmlElement('w:tcBorders')
        tcPr.append(borders)
    for edge, val in edges.items():
        el = OxmlElement(f'w:{edge}')
        el.set(qn('w:val'), val)
        el.set(qn('w:sz'), '6')
        el.set(qn('w:space'), '0')
        el.set(qn('w:color'), '000000')
        borders.append(el)


def table(doc, caption, header, rows, widths):
    cap_no, cap_title = caption.split('\n')
    for txt, sz, after in ((cap_no, 8, 0), (cap_title, 8, 3)):
        c = doc.add_paragraph()
        add_runs(c, txt, size=sz)
        for run in c.runs:
            run.font.small_caps = True
        fmt(c, WD_ALIGN_PARAGRAPH.CENTER, before=6 if txt == cap_no else 0, after=after, keep=True)
    t = doc.add_table(rows=1 + len(rows), cols=len(header))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for ri, row in enumerate([header] + rows):
        for ci, val in enumerate(row):
            cell = t.cell(ri, ci)
            cell.width = Inches(widths[ci])
            cell.paragraphs[0].text = ''
            add_runs(cell.paragraphs[0], val, size=7.5, bold=(ri == 0))
            fmt(cell.paragraphs[0], WD_ALIGN_PARAGRAPH.LEFT, line=1.0)
            if ri == 0:
                set_cell_border(cell, top='single', bottom='single')
            elif ri == len(rows):
                set_cell_border(cell, bottom='single')
    # keep the table rows together where possible
    for row in t.rows:
        trPr = row._tr.get_or_add_trPr()
        cant = OxmlElement('w:cantSplit')
        trPr.append(cant)
    spacer = doc.add_paragraph()
    fmt(spacer, after=2)
    spacer.paragraph_format.line_spacing = Pt(4)


def set_columns(section, num, space_in=0.25):
    sectPr = section._sectPr
    cols = sectPr.xpath('./w:cols')
    cols = cols[0] if cols else OxmlElement('w:cols')
    if cols.getparent() is None:
        sectPr.append(cols)
    cols.set(qn('w:num'), str(num))
    cols.set(qn('w:space'), str(int(space_in * 1440)))


# ------------------------------------------------------------------ build
def build():
    doc = Document()
    st_ = doc.styles['Normal']
    st_.font.name = FONT
    st_.element.rPr.rFonts.set(qn('w:eastAsia'), FONT)
    st_.font.size = Pt(10)
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.5), Inches(11)
    sec.top_margin, sec.bottom_margin = Inches(0.75), Inches(1.0)
    sec.left_margin = sec.right_margin = Inches(0.625)
    set_columns(sec, 1)

    p = doc.add_paragraph()
    add_runs(p, TITLE, size=22)
    fmt(p, WD_ALIGN_PARAGRAPH.CENTER, after=10, line=1.0)

    t = doc.add_table(rows=1, cols=3)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, (name, dept, inst, city) in enumerate(AUTHORS):
        cell = t.cell(0, i)
        cell.width = Inches(2.4)
        cp = cell.paragraphs[0]
        add_runs(cp, name, size=11)
        fmt(cp, WD_ALIGN_PARAGRAPH.CENTER)
        for line in (dept, inst, city):
            q = cell.add_paragraph()
            add_runs(q, line, size=9, italic=True)
            fmt(q, WD_ALIGN_PARAGRAPH.CENTER)
    gap = doc.add_paragraph()
    fmt(gap, after=6)

    # two-column body starts with a continuous section break
    body_sec = doc.add_section(WD_SECTION.CONTINUOUS)
    set_columns(body_sec, 2, 0.25)
    col_w = (8.5 - 1.25 - 0.25) / 2

    p = doc.add_paragraph()
    add_runs(p, '*Abstract*—', size=9, bold=True)
    add_runs(p, ABSTRACT, size=9, bold=True)
    fmt(p, after=6)
    p = doc.add_paragraph()
    add_runs(p, '*Index Terms*—', size=9, bold=True)
    add_runs(p, INDEX_TERMS, size=9, bold=True)
    fmt(p, after=4)

    for item in CONTENT:
        kind = item[0]
        if kind == 'h1':
            heading1(doc, item[1])
        elif kind == 'h2':
            heading2(doc, item[1])
        elif kind == 'p':
            body(doc, item[1])
        elif kind == 'eq':
            equation(doc, item[1], item[2], col_w)
        elif kind == 'fig':
            figure(doc, FIG / item[1], item[2], min(item[3], col_w))
        elif kind == 'table':
            table(doc, *item[1:])

    for head, text in (('Data Availability', DATA), ('Acknowledgment', ACK)):
        p = doc.add_paragraph()
        add_runs(p, head.upper(), size=10)
        fmt(p, WD_ALIGN_PARAGRAPH.CENTER, before=8, after=4, keep=True)
        body(doc, text)

    p = doc.add_paragraph()
    add_runs(p, 'REFERENCES', size=10)
    fmt(p, WD_ALIGN_PARAGRAPH.CENTER, before=8, after=4, keep=True)
    for k in order:
        q = doc.add_paragraph()
        add_runs(q, f'[{NUM[k]}]\t' + REFS[k], size=8)
        pf = q.paragraph_format
        pf.left_indent = Inches(0.3)
        pf.first_line_indent = Inches(-0.3)
        pf.tab_stops.add_tab_stop(Inches(0.3))
        fmt(q, WD_ALIGN_PARAGRAPH.LEFT, after=1)

    props = doc.core_properties
    props.title = TITLE
    props.author = 'S. Yeelarthi, U. Vaibhav, S. Adil'
    doc.save(OUT)
    print('wrote', OUT, '| references:', len(order))


if __name__ == '__main__':
    build()
