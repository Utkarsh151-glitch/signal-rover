"""Figures for the revised paper, drawn from the stored session files (data/sessions/*.jsonl).

    paper/.venv/Scripts/python.exe paper/make_figures.py

Every plotted value comes from the session files, so each figure can be checked against the CSV.
The heat maps use the same inverse-distance weighting (p = 2) and the same mask (full colour within
0.5 m of a sample, fading to nothing at 1.5 m) as the dashboard.
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import FancyBboxPatch
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SESS = ROOT / 'data' / 'sessions'
OUT = ROOT / 'paper' / 'figures'
OUT.mkdir(exist_ok=True)

plt.rcParams.update({'font.family': 'serif', 'font.serif': ['Times New Roman', 'Times', 'DejaVu Serif'],
                     'font.size': 8, 'axes.titlesize': 8, 'axes.labelsize': 8, 'legend.fontsize': 7,
                     'xtick.labelsize': 7, 'ytick.labelsize': 7, 'savefig.dpi': 600, 'pdf.fonttype': 42})
COL_W = 3.45   # IEEE column width, inches
# dashboard ramp, weak -> strong
CMAP = LinearSegmentedColormap.from_list('ramp', ['#fd766f', '#efb35e', '#addd77', '#47d6d5'])
WEAK_DBM = -73.0

DATASET_A = ['20261110-150740', '20261110-151643', '20261110-151931']   # hand-carried, 11 points
DATASET_B = ['20261110-235022']                                        # rover-mounted, 4 points


def load(names):
    recs = []
    for n in names:
        recs += [json.loads(l) for l in (SESS / f'{n}.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
    return recs


def idw_masked(px, py, v, xs, ys):
    X, Y = np.meshgrid(xs, ys)
    d2 = (X[..., None] - px) ** 2 + (Y[..., None] - py) ** 2
    d2 = np.maximum(d2, 1e-6)
    w = 1 / d2
    z = (w * v).sum(-1) / w.sum(-1)
    near = np.sqrt(d2.min(-1))
    alpha = np.clip(1 - (near - 0.5) / 1.0, 0, 1)
    return z, alpha


def heat_panel(ax, recs, room, title, vmin, vmax, offsets=None, ylim=None):
    offsets = offsets or {}
    px = np.array([r['x'] for r in recs], float)
    py = np.array([r['y'] for r in recs], float)
    v = np.array([r['wifi_rssi'] for r in recs], float)
    xs = np.linspace(0, room[0], 241)
    ys = np.linspace(0, room[1], 181)
    z, a = idw_masked(px, py, v, xs, ys)
    rgba = CMAP(np.clip((z - vmin) / (vmax - vmin), 0, 1))
    rgba[..., 3] = a * 0.85
    ax.imshow(rgba, origin='lower', extent=(0, room[0], 0, room[1]), interpolation='bilinear', zorder=1)
    ax.add_patch(plt.Rectangle((0, 0), room[0], room[1], fill=False, lw=0.8, ec='0.3', zorder=2))
    weak = v < WEAK_DBM
    ax.scatter(px[~weak], py[~weak], s=18, c=v[~weak], cmap=CMAP, vmin=vmin, vmax=vmax, ec='k', lw=0.5, zorder=3)
    ax.scatter(px[weak], py[weak], s=22, c=v[weak], cmap=CMAP, vmin=vmin, vmax=vmax, ec='k', lw=0.5, marker='s', zorder=3)
    for i, r in enumerate(recs):
        dx, dy, ha = offsets.get(i + 1, (4, 3, 'left'))
        ax.annotate(f"P{i + 1:02d}\n{r['wifi_rssi']:.1f}".replace('-', '\u2212'), (r['x'], r['y']), xytext=(dx, dy),
                    textcoords='offset points', fontsize=5.5, linespacing=0.9, ha=ha, zorder=4)
    ax.set_xlim(-0.2, room[0] + 0.2)
    ax.set_ylim(*(ylim or (-0.2, room[1] + 0.5)))
    ax.set_aspect('equal')
    ax.set_xlabel('x (m)')
    ax.set_ylabel('y (m)')
    ax.set_title(title, pad=3)
    ax.grid(lw=0.3, color='0.85', zorder=0)


def fig_heatmaps():
    A, B = load(DATASET_A), load(DATASET_B)
    allv = [r['wifi_rssi'] for r in A + B]
    vmin, vmax = min(allv), max(allv)
    fig, axes = plt.subplots(2, 1, figsize=(COL_W, 4.3), gridspec_kw={'height_ratios': [6.7, 2.9], 'hspace': 0.45})
    heat_panel(axes[0], A, (10.0, 6.0), '(a) Dataset A: hand-carried node, 11 points (10 m \u00d7 6 m plan)', vmin, vmax,
               offsets={1: (-4, 4, 'right'), 2: (-4, 3, 'right'), 10: (4, -12, 'left'), 9: (4, 2, 'left')})
    heat_panel(axes[1], B, (8.0, 6.0), '(b) Dataset B: node on the rover, 4 points (lower part of 8 m \u00d7 6 m plan)',
               vmin, vmax, offsets={1: (7, -3, 'left'), 4: (5, 1, 'left')}, ylim=(-0.25, 2.1))
    sm = plt.cm.ScalarMappable(cmap=CMAP, norm=plt.Normalize(vmin, vmax))
    cb = fig.colorbar(sm, ax=axes, orientation='horizontal', fraction=0.035, pad=0.13, aspect=40)
    cb.set_label('Wi-Fi RSSI (dBm); squares: below the \u221273 dBm weak-signal threshold')
    fig.savefig(OUT / 'fig4_heatmaps.png', bbox_inches='tight')
    plt.close(fig)


def fig_bars():
    B = load(DATASET_B)
    v = [r['wifi_rssi'] for r in B]
    sd = [r['wifi_rssi_sd'] for r in B]
    labels = [f'P{i + 1:02d}' for i in range(len(B))]
    fig, ax = plt.subplots(figsize=(COL_W, 1.8))
    bars = ax.bar(labels, [x + 95 for x in v], bottom=-95, width=0.55, yerr=sd, capsize=2,
                  color=[CMAP((x - min(v)) / (max(v) - min(v))) for x in v], ec='k', lw=0.5,
                  error_kw={'lw': 0.6})
    for b, x, e in zip(bars, v, sd):
        ax.text(b.get_x() + b.get_width() / 2, x + e + 1.2, f'{x:.1f}'.replace('-', '\u2212'), ha='center', va='bottom',
                fontsize=7)
    ax.axhline(WEAK_DBM, color='0.25', lw=0.7, ls='--', zorder=3,
               label='weak-signal threshold \u03b3$_R$ = \u221273 dBm')
    ax.legend(loc='upper right', frameon=False, handlelength=2.2)
    ax.set_xlim(-0.55, 3.55)
    ax.set_ylim(-95, -40)
    ax.set_ylabel('RSSI (dBm)')
    ax.set_xlabel('Measurement stop (order of acquisition)')
    ax.grid(axis='y', lw=0.3, color='0.85')
    ax.set_axisbelow(True)
    fig.savefig(OUT / 'fig5_rssi_bars.png', bbox_inches='tight')
    plt.close(fig)


def box(ax, x, y, w, h, text, dashed=False, fill='white', fs=5.6, bold=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle='round,pad=0.01,rounding_size=0.06', fc=fill, ec='black',
                                lw=0.8, ls=(0, (3, 2)) if dashed else '-'))
    ax.text(x + w / 2, y + h / 2, text, ha='center', va='center', fontsize=fs, linespacing=1.05,
            fontweight='bold' if bold else 'normal')


def arrow(ax, p, q, dashed=False, both=False, label=None, lx=0, ly=0, ha='left'):
    ax.annotate('', xy=q, xytext=p, arrowprops=dict(arrowstyle='<|-|>' if both else '-|>', lw=0.7, color='black',
                                                     ls=(0, (3, 2)) if dashed else '-', shrinkA=0, shrinkB=0,
                                                     mutation_scale=6))
    if label:
        ax.text((p[0] + q[0]) / 2 + lx, (p[1] + q[1]) / 2 + ly, label, fontsize=5.8, style='italic', ha=ha,
                va='center')


def fig_block():
    fig, ax = plt.subplots(figsize=(COL_W, 3.9))
    ax.set_xlim(0, 10)
    ax.set_ylim(-1.3, 10.3)
    ax.axis('off')
    box(ax, 2.55, 9.05, 4.9, 1.0, 'Probe inputs CH0\u2013CH3 (PB12\u2013PB15)\nTIM1\u2192DMA1 capture: built, untested', dashed=True)
    box(ax, 0.0, 7.3, 2.3, 1.05, 'IMU on I2C2\n(not fitted;\nbench-tested)', dashed=True)
    box(ax, 0.0, 5.8, 2.3, 1.05, 'LM393 slot\nencoder, PA6\n(not fitted)', dashed=True)
    box(ax, 0.0, 4.3, 2.3, 1.05, 'HC-SR04, front\nPA2 / PB7\n(fitted)')
    box(ax, 3.0, 4.5, 4.0, 3.85, 'STM32F103C8T6\n(Blue Pill)\n\nmotor PWM / direction\nultrasonic timing\nheading (gyro)\nmeasurement stops\ndead-man stop (SysTick)',
        fill='0.90', fs=5.8)
    box(ax, 7.7, 7.0, 2.3, 1.0, 'L298N\ndual H-bridge')
    box(ax, 7.7, 4.8, 2.3, 1.35, '4 TT gear motors\nleft pair: ch. A\nright pair: ch. B')
    box(ax, 2.55, 2.3, 4.9, 1.25, 'ESP32\nWi-Fi RSSI, ICMP loss/RTT to AP,\nBLE beacon RSSI', fill='0.95')
    box(ax, 0.0, 0.15, 3.2, 1.25, 'Laptop: Python bridge\n(JSONL/CSV), browser\ndashboard, BLE beacon', fill='0.95')
    box(ax, 3.65, 0.15, 2.7, 1.25, 'Phone browser:\nremote-control\npage')
    box(ax, 6.8, 0.15, 3.2, 1.25, 'Wi-Fi access point\n(phone hotspot,\n2.4 GHz)')
    arrow(ax, (5.0, 9.05), (5.0, 8.35))
    arrow(ax, (2.3, 7.82), (3.0, 7.5), dashed=True, both=True)
    arrow(ax, (2.3, 6.33), (3.0, 6.33), dashed=True)
    arrow(ax, (2.3, 4.82), (3.0, 5.0), both=True)
    arrow(ax, (7.0, 7.5), (7.7, 7.5))
    ax.text(7.35, 7.85, 'PWM/DIR', fontsize=5.2, style='italic', ha='center')
    arrow(ax, (8.85, 7.0), (8.85, 6.15))
    arrow(ax, (5.0, 4.5), (5.0, 3.55), both=True, label='UART 115 200 Bd', lx=0.12)
    arrow(ax, (3.6, 2.3), (1.6, 1.4), dashed=True, both=True, label='TCP/UDP', lx=-0.1, ly=0.3, ha='right')
    arrow(ax, (3.65, 0.78), (3.2, 0.78), dashed=True, both=True)
    arrow(ax, (6.4, 2.3), (8.4, 1.4), dashed=True, both=True, label='RSSI, ping', lx=0.1, ly=0.3)
    ax.text(0.0, -0.65, 'Power: 2S Li-ion (2 \u00d7 3000 mAh) \u2192 fuse, switch \u2192 L298N motor supply and LM2596 buck (5 V)\n'
                        '\u2192 Blue Pill, ESP32, HC-SR04; Blue Pill 3.3 V regulator \u2192 IMU, encoder.   '
                        'Solid: fitted; dashed: not fitted/untested.',
            fontsize=5.0, va='center', linespacing=1.1)
    fig.savefig(OUT / 'fig1_block.png', bbox_inches='tight')
    plt.close(fig)


def fig_cycle():
    fig, ax = plt.subplots(figsize=(COL_W, 3.3))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 10.6)
    ax.axis('off')
    x, w, h = 0.0, 8.9, 1.0
    kw = dict(arrowstyle='-|>', lw=0.7, mutation_scale=6)
    box(ax, x, 9.35, w, h, 'Operator drives the rover from the remote-control page\n(hold-to-drive; motors stop 0.5 s after the last command)', fs=5.5)
    box(ax, x, 7.85, w, h, 'Rover stops; operator taps its position on the floor plan\nand presses Measure (position entered by hand)', fs=5.5)
    box(ax, 0.0, 5.05, 4.3, 1.75, 'STM32: stop motors, ACK;\n1.5 s dwell: re-estimate gyro bias;\nreturn heading record', fill='0.92', fs=5.3)
    box(ax, 4.6, 5.05, 4.3, 1.75, 'ESP32: 20 RSSI readings; 50 ICMP\nechoes to the AP; 50 UDP echoes to\nthe laptop; 3 s BLE scan; AP scan', fill='0.92', fs=5.3)
    box(ax, x, 3.55, w, h, 'ESP32 builds one record (position, RSSI, loss, RTT, BLE,\nheading) and sends it to the laptop bridge', fs=5.5)
    box(ax, x, 2.05, w, h, 'Bridge appends the record to the session file (JSONL, CSV);\ndashboard updates the points, masked IDW map and flags', fs=5.5)
    box(ax, x, 0.0, w, 1.4, 'Not yet tested: odometry (encoder + IMU) replaces the tapped\nposition; autonomous waypoints; adaptive re-scan of flagged\nzones; probe capture and UART decoding at each stop', dashed=True, fs=5.3)
    ax.annotate('', xy=(4.45, 8.85), xytext=(4.45, 9.35), arrowprops=kw)
    ax.annotate('', xy=(2.15, 6.8), xytext=(3.4, 7.85), arrowprops=kw)
    ax.annotate('', xy=(6.75, 6.8), xytext=(5.5, 7.85), arrowprops=kw)
    ax.annotate('', xy=(3.4, 4.55), xytext=(2.15, 5.05), arrowprops=kw)
    ax.annotate('', xy=(5.5, 4.55), xytext=(6.75, 5.05), arrowprops=kw)
    ax.annotate('', xy=(4.45, 3.05), xytext=(4.45, 3.55), arrowprops=kw)
    ax.annotate('', xy=(4.45, 1.4), xytext=(4.45, 2.05), arrowprops=dict(kw, ls=(0, (3, 2))))
    ax.plot([8.9, 9.55, 9.55], [2.55, 2.55, 9.85], color='black', lw=0.7)
    ax.annotate('', xy=(8.9, 9.85), xytext=(9.55, 9.85), arrowprops=kw)
    ax.text(9.65, 6.2, 'next point', fontsize=5.3, rotation=90, va='center', ha='left', style='italic')
    fig.savefig(OUT / 'fig2_cycle.png', bbox_inches='tight')
    plt.close(fig)


if __name__ == '__main__':
    fig_block()
    fig_cycle()
    fig_heatmaps()
    fig_bars()
    print('figures written to', OUT)
