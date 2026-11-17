# Response to the Academic Integrity Audit (13 Nov 2026)

Revised paper: `Signal_Rover_IEEE_revised.docx` / `.pdf` (built by `build_paper.py` from the session files; figures by `make_figures.py`).
Original kept unchanged as `original_results.docx` / `.pdf`.

## Critical

| Audit finding | What we found | Change in the revision |
|---|---|---|
| Fig. 6 bars (≈ −57, −75, −72, −67 dBm) disagree with the text (mean −62 dBm, P04 −60.2 dBm, none below −73 dBm) | The session file `20261110-235022.jsonl` holds −49.2, −70.9, −67.1, −60.2 dBm (mean −61.85). The text and Table III were right. The dashboard chart drew its bars on a different scale from its axis labels (bars: 2.44 px/dB from −40 dBm; gridlines: 3 px/dB from −45 dBm), so the auditor's pixel reading of the screenshot was correct for a wrong chart. | Dashboard bug fixed (`dashboard/app.js`, `renderChart`). Fig. 5 (new) is drawn from the session file with the values printed on the bars. Table V lists all four records. Section VII-B states the correction openly. |
| Title, abstract, contributions and conclusion claim autonomy, odometry, UART decoding, adaptive re-scan and fault localization that were not shown | Agreed. | New title without "Autonomous" and "Fault Localization". Abstract and conclusion state what was tested. Table III marks every capability as implemented-and-tested, implemented-untested, designed, or not demonstrated. |
| Research gap claimed without prior art | Agreed. | Section II now cites Bahl & Padmanabhan (RADAR), Biswas & Veloso (ICRA 2010), Somosi & Pintér (2020), the ROS heatmap package, the Husarion tutorial, the UIUC ECE 445 project (as context, not peer-reviewed), Munir & Parasuraman (adaptive sampling), EDLA. Gap narrowed to "wired-bus capture tied to position", and the paper says it is not yet demonstrated. |
| PDF defects: Figs. 1 and 3 off the page, Table II over the text, "kfi" for kΩ | The source document had 12 sections with 3-, 4- and 5-column layouts and floating images. | Rebuilt as a clean two-column document (2 sections, all figures and tables inline). Exported by Microsoft Word with Times New Roman. No "kfi" or U+01C1 characters remain (checked in the PDF text). The divider (and its kΩ values) is gone because the echo now uses a 5 V-tolerant pin. |

## High

| Audit finding | Change |
|---|---|
| Sections III–IV describe two motors, TB6612FNG, three HC-SR04, 2S pack; prototype differs | Sections III–IV and Table I describe the prototype as built: four TT motors in two parallel pairs on an L298N, one front HC-SR04 (the rear one gave no echo and is not used), 2 × 3000 mAh in series, encoder and IMU not fitted. Table I has a status column. TB6612FNG reference replaced by the ST L298 datasheet. |
| buck50 reuse unclear | Section II states that the capture routine was written separately and uses no buck50 code; buck50 is cited as prior work only. |
| Dashboard described as Python/Matplotlib | Section III-E: the dashboard is a browser application served by a Python (aiohttp) bridge; Matplotlib is only used for the paper's figures. |
| GPIO byte access (RM0008) and the pacing timer | Our code already reads GPIOB_IDR as a 32-bit word and stores 16-bit samples, paced by TIM1 → DMA1 Channel 5 (`firmware/stm32_node/probe_capture.cpp`). Section V-C now says so and corrects the buffer arithmetic (2048 × 16-bit = 4 KB = 2.05 ms; 12 KB would be 6.1 ms). |
| No wired-signal result | No UART capture has been run, so UART decoding is listed as "designed" everywhere and is no longer claimed. |
| Ref. [2] version, ref. [10] incomplete | ESP32 TRM cited as v5.9 (Oct. 2026); ESP-IDF API guide added for RSSI and ping. Motor-driver reference replaced by the L298 datasheet with URL. |

## Medium and low

| Audit finding | Change |
|---|---|
| "One fixed test point" repeated | Kept once in the Introduction, once in the Discussion. |
| "That quality is far from constant" has no referent | Rewritten: "The quality of these links is not constant". |
| Table II targets unjustified | Table II has a "Basis" column for each target and its present status. |
| Eq. (10) called a complementary filter; Eqs. (10), (11) uncited | Eq. (10) is now a "weighted fusion of two relative increments" with a note that drift is unbounded; cited to Borenstein & Feng (gyrodometry). Speed of sound cited to Kinsler et al. |
| Heat map extrapolated over the whole room; "/03" label | Dashboard and remote page now mask the map to within 1.5 m of a sample (fading from 0.5 m); the inspector header shows the selected point. Fig. 4 is drawn with the same mask. |
| Only 11 references, mostly vendor documents | 24 references, including 7 peer-reviewed papers or books on RSSI mapping, odometry, acoustics, fading and interpolation. |
| Eq. (13) hat and norm characters | Written as ẑ(p) and ‖p − pᵢ‖ with the correct Unicode characters. |
| IEEE reference style | Uniform style: italics for titles of books, proceedings and journals; "[Online]. Available:" with access dates; DOIs where they exist. |
| Fig. 7 unreadable | New Fig. 6 captured at 2.5× pixel density from the stored session. |
| PC13 shared with the LED | The L298N has no standby pin, so PC13 drives only the LED (Section IV-A). |

## Added results

Dataset A (10 Nov 2026, hand-carried, 11 points) is now reported alongside the rover's Dataset B (4 points): Table IV and Fig. 4. Both datasets come straight from the stored session files; development sessions from 9 Nov are excluded, and the paper says why.

## Items for the authors to confirm

1. The Acknowledgment discloses AI assistance (IEEE asks for this). Edit or keep it as you see fit.
2. Dataset B's description (the rover driven from the remote page, positions tapped) follows your original Section VII text. Please confirm it matches what you did.
3. Dataset A's floor plan is drawn as 10 m × 6 m because the stored positions reach x = 9.39 m. Correct this if the plan you used was a different size.
4. The paper is 7 pages. If the venue's limit is 6, Fig. 2 can go first.
5. Still recommended: run the official iThenticate/Turnitin check.
