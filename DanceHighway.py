"""
Dance Highway  (v2)
===================
Turns any MP3 / MP4 song into a full-screen dance video for a big TV, in the style of the
"immersive dance mode" workout videos: neon red/blue corridor, black highway, 4 floor pads.

  FEET   cyan  = LEFT foot, magenta = RIGHT foot (the screen works like a mirror).
         A long glowing strip  = keep that foot planted on that pad.
         A gap in the strip    = lift that foot.  A footprint = put the foot down here.
         About 70% of the time both feet are on the ground, 25% one foot is lifted,
         5% are jumps. A jump is shown as a neon box sliding down the highway: jump over it.
  HANDS  cyan / magenta cubes with a fist fly towards you: punch them when they arrive.
         Hands only join after the feet-only warm-up.

FIRST RUN: just press Run (F5 in Thonny). Missing packages are installed automatically.
If a package cannot be installed, the program uses a built-in replacement where it can.
"""

import os
import sys
import json
import math
import time
import queue
import random
import bisect
import shutil
import tempfile
import threading
import traceback
import importlib
import subprocess

APP_NAME = "Dance Highway"
NOWIN = 0x08000000 if os.name == "nt" else 0          # hide console windows on Windows
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".wma", ".opus"}
SETUP_MARKER = os.path.join(os.path.expanduser("~"), ".dance_highway_setup.json")

try:
    import numpy as np                      # replaced after first-run setup if missing
except Exception:
    np = None

# ======================================================================================
# 1. FIRST-RUN SETUP: install packages with several fallbacks
# ======================================================================================
# (import name, pip names to try in order, required?)
PACKAGES = [
    ("numpy", ["numpy"], True),
    ("cv2", ["opencv-python", "opencv-python-headless"], True),
    ("imageio_ffmpeg", ["imageio-ffmpeg"], False),     # fallback: ffmpeg already on the PC
    ("librosa", ["librosa"], False),                   # fallback: built-in beat finder
]
TRUSTED = ["--trusted-host", "pypi.org", "--trusted-host", "files.pythonhosted.org"]


def _can_import(mod):
    """Check in a separate Python process so nothing gets locked in this one."""
    try:
        r = subprocess.run([sys.executable, "-c", f"import {mod}"], capture_output=True,
                           timeout=300, creationflags=NOWIN)
        return r.returncode == 0
    except Exception:
        return False


def _pip(args, log):
    cmd = [sys.executable, "-m", "pip"] + args + ["--disable-pip-version-check", "--no-input"]
    log("  > pip " + " ".join(args))
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="ignore",
                           timeout=1800, creationflags=NOWIN)
        out = (r.stdout + r.stderr).strip().splitlines()
        for line in out[-2:]:
            log("    " + line[:150])
        return r.returncode == 0
    except Exception as e:
        log(f"    {e}")
        return False


def _refresh_paths():
    try:
        import site
        us = site.getusersitepackages()
        if os.path.isdir(us) and us not in sys.path:
            sys.path.append(us)
    except Exception:
        pass
    importlib.invalidate_caches()


def _ensure_pip(log):
    if _pip(["--version"], log):
        return True
    log("pip is missing - trying to set it up with ensurepip ...")
    try:
        subprocess.run([sys.executable, "-m", "ensurepip", "--upgrade"], capture_output=True,
                       timeout=600, creationflags=NOWIN)
    except Exception as e:
        log(f"  {e}")
    return _pip(["--version"], log)


def _install(mod, names, log):
    if mod == "librosa":     # never compile from source (numba/llvmlite builds can take forever)
        ob = ["--only-binary=:all:"]
        tries = [ob, ob + ["--user"], ob + TRUSTED]
    else:
        tries = [["--prefer-binary"], ["--user", "--prefer-binary"], [], TRUSTED,
                 ["--user", "--prefer-binary"] + TRUSTED]
    for name in names:
        for extra in tries:
            if _pip(["install", name] + extra, log):
                _refresh_paths()
                if _can_import(mod):
                    log(f"  OK: {name}")
                    return True
        log(f"  {name} did not work, trying the next option ...")
    return False


def run_setup(log):
    """Returns dict with what is available. Safe to call every start (fast if all present)."""
    status = {}
    try:
        with open(SETUP_MARKER) as f:
            marker = json.load(f)
    except Exception:
        marker = {}
    if marker.get("python") != sys.executable:
        marker = {"python": sys.executable}

    missing = []
    for mod, names, req in PACKAGES:
        if mod == "librosa" and marker.get("librosa") == "fallback":
            status[mod] = False                     # tried before, keep using the built-in one
            continue
        ok = _can_import(mod)
        status[mod] = ok
        if not ok:
            missing.append((mod, names, req))

    if missing:
        log("First-time setup: installing " + ", ".join(m for m, _, _ in missing))
        log("(this can take 5-10 minutes once - please keep this window open)")
        if _ensure_pip(log):
            _pip(["install", "--upgrade", "pip"], log)
            for mod, names, req in missing:
                log(f"\nInstalling {mod} ...")
                status[mod] = _install(mod, names, log)
                if not status[mod]:
                    if mod == "librosa":
                        log("  librosa could not be installed - the built-in beat finder will be used.")
                        marker["librosa"] = "fallback"
                    elif mod == "imageio_ffmpeg":
                        log("  imageio-ffmpeg could not be installed - will look for ffmpeg on this PC.")
                    else:
                        log(f"  !! {mod} could not be installed.")
        else:
            log("!! pip is not available, so packages cannot be installed automatically.")
        _refresh_paths()

    marker["status"] = status
    try:
        with open(SETUP_MARKER, "w") as f:
            json.dump(marker, f)
    except Exception:
        pass
    return status


def find_ffmpeg(log=print, allow_winget_prompt=None):
    try:
        import imageio_ffmpeg
        p = imageio_ffmpeg.get_ffmpeg_exe()
        if p and os.path.exists(p):
            return p
    except Exception:
        pass
    p = shutil.which("ffmpeg")
    if p:
        return p
    cands = [r"C:\ffmpeg\bin\ffmpeg.exe", r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
             os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links", "ffmpeg.exe")]
    for c in cands:
        if c and os.path.exists(c):
            return c
    if os.name == "nt" and shutil.which("winget") and allow_winget_prompt and allow_winget_prompt():
        log("Installing FFmpeg with winget ...")
        subprocess.run(["winget", "install", "--id", "Gyan.FFmpeg", "-e", "--accept-source-agreements",
                        "--accept-package-agreements"], creationflags=NOWIN)
        for c in cands:
            if c and os.path.exists(c):
                return c
        p = shutil.which("ffmpeg")
        if p:
            return p
    return None


# ======================================================================================
# 2. AUDIO + BEATS
# ======================================================================================
def has_real_video(ff, path):
    if os.path.splitext(path)[1].lower() in AUDIO_EXT:
        return False
    r = subprocess.run([ff, "-hide_banner", "-i", path], capture_output=True, text=True,
                       errors="ignore", creationflags=NOWIN)
    for line in r.stderr.splitlines():
        if "Stream #" in line and "Video:" in line and "attached pic" not in line:
            return True
    return False


def extract_audio(ff, src, wav, sr=22050):
    r = subprocess.run([ff, "-y", "-hide_banner", "-loglevel", "error", "-i", src, "-vn",
                        "-ac", "1", "-ar", str(sr), "-acodec", "pcm_s16le", "-f", "wav", wav],
                       capture_output=True, text=True, errors="ignore", creationflags=NOWIN)
    if r.returncode != 0 or not os.path.exists(wav):
        raise RuntimeError("Could not read audio from file:\n" + r.stderr[-800:])


def read_wav(path):
    import wave
    with wave.open(path, "rb") as w:
        sr, n, ch = w.getframerate(), w.getnframes(), w.getnchannels()
        y = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        y = y.reshape(-1, ch).mean(1)
    return y, sr


def builtin_beats(y, sr, hop=512, n_fft=2048):
    """Numpy-only beat tracker (spectral flux + autocorrelation tempo + dynamic programming)."""
    y = np.concatenate([np.zeros(n_fft // 2, np.float32), y, np.zeros(n_fft // 2, np.float32)])
    nfr = 1 + (len(y) - n_fft) // hop
    win = np.hanning(n_fft).astype(np.float32)
    flux = np.zeros(nfr, np.float32)
    rms = np.zeros(nfr, np.float32)
    prev = None
    for a in range(0, nfr, 1500):
        b = min(nfr, a + 1500)
        idx = (np.arange(a, b) * hop)[:, None] + np.arange(n_fft)[None, :]
        fr = y[idx]
        rms[a:b] = np.sqrt((fr ** 2).mean(1))
        mag = np.log1p(100 * np.abs(np.fft.rfft(fr * win, axis=1))[:, :700])
        if prev is not None:
            mag_full = np.vstack([prev, mag])
        else:
            mag_full = np.vstack([mag[:1], mag])
        d = np.maximum(0, np.diff(mag_full, axis=0))
        nlow = max(4, int(250 / (sr / n_fft)))          # bass band (kick / dhol) counts extra
        flux[a:b] = d.mean(1) + 2.0 * d[:, :nlow].mean(1)
        prev = mag[-1:]
    onset = flux - np.convolve(flux, np.ones(16) / 16, mode="same")
    onset = np.maximum(onset, 0)
    onset /= onset.std() + 1e-9
    fps = sr / hop
    # tempo from autocorrelation with a preference around 120 BPM
    o = onset - onset.mean()
    F = np.fft.rfft(o, 2 * len(o))
    ac = np.fft.irfft(F * np.conj(F))[:len(o)]
    best, bpm_best = -1e9, 120.0
    for bpm in np.arange(60, 200, 0.5):
        lag = 60 * fps / bpm
        l0 = int(lag)
        if l0 + 1 >= len(ac):
            continue
        v = ac[l0] * (1 - (lag - l0)) + ac[l0 + 1] * (lag - l0)
        v *= math.exp(-0.5 * (math.log2(bpm / 120) / 0.9) ** 2)
        if v > best:
            best, bpm_best = v, bpm
    period = 60 * fps / bpm_best
    n = len(onset)
    score = np.zeros(n)
    back = -np.ones(n, int)
    for t in range(n):
        lo, hi = int(t - 2 * period), int(t - period / 2)
        if hi < 0:
            score[t] = onset[t]
            continue
        lo = max(lo, 0)
        prv = np.arange(lo, hi + 1)
        cand = score[prv] - 100 * np.log((t - prv) / period) ** 2
        k = int(np.argmax(cand))
        score[t] = onset[t] + cand[k]
        back[t] = prv[k]
    t = n - int(period) + int(np.argmax(score[n - int(period):]))
    frames = []
    while t >= 0:
        frames.append(t)
        t = back[t]
    frames = np.array(frames[::-1])
    times = frames * hop / sr          # frames are centred thanks to the padding above
    return bpm_best, times, onset, rms, fps


def analyse(wav, log=print):
    y, sr = read_wav(wav)
    duration = len(y) / sr
    used = "built-in"
    try:
        import librosa
        hop = 512
        o_full = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
        o_low = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop, fmax=250, n_mels=24)
        n_o = min(len(o_full), len(o_low))
        onset = (o_full[:n_o] / (o_full.std() + 1e-9) + 1.5 * o_low[:n_o] / (o_low.std() + 1e-9))
        tempo, bf = librosa.beat.beat_track(onset_envelope=onset, sr=sr, hop_length=hop, tightness=100)
        tempo = float(np.atleast_1d(tempo)[0])
        times = librosa.frames_to_time(bf, sr=sr, hop_length=hop)
        rms = librosa.feature.rms(y=y, hop_length=hop)[0]
        fps = sr / hop
        used = "librosa"
        if len(times) < 8:
            raise ValueError("too few beats")
    except Exception:
        tempo, times, onset, rms, fps = builtin_beats(y, sr)
        used = "built-in"
    log(f"  beat finder: {used}")
    times = np.asarray(times, float)

    # fill the beat grid (quiet intro / breaks / outro)
    if len(times) > 4:
        ib = float(np.median(np.diff(times)))
    else:
        ib = 60.0 / (tempo or 110)
        times = np.arange(0.5, duration, ib)
    filled = [times[0]]
    for b in times[1:]:
        gap = b - filled[-1]
        if gap > 1.6 * ib:
            m = int(round(gap / ib))
            filled += [filled[-1] + gap * j / m for j in range(1, m)]
        filled.append(b)
    head, b = [], filled[0] - ib
    while b > 0.2:
        head.append(b)
        b -= ib
    tail, b = [], filled[-1] + ib
    while b < duration - 0.3:
        tail.append(b)
        b += ib
    beats = np.array(head[::-1] + filled + tail)

    fr = np.clip((beats * fps).astype(int), 0, len(rms) - 1)
    n = len(beats)
    energy, strength = np.zeros(n), np.zeros(n)
    for i in range(n):
        f2 = fr[i + 1] if i + 1 < n else fr[i] + 20
        seg = rms[fr[i]:max(fr[i] + 1, min(f2, len(rms)))]
        energy[i] = seg.mean() if len(seg) else 0
        strength[i] = onset[max(0, fr[i] - 2):fr[i] + 3].max() if fr[i] < len(onset) else 0
    if n > 8:
        energy = np.convolve(energy, np.ones(8) / 8, mode="same")
    lo, hi = np.percentile(energy, 8), np.percentile(energy, 92)
    energy = np.clip((energy - lo) / max(hi - lo, 1e-9), 0, 1)
    strength = np.clip(strength / max(np.percentile(strength, 95), 1e-9), 0, 1.5)
    return dict(duration=duration, tempo=float(tempo), beats=beats.tolist(),
                energy=energy.tolist(), strength=strength.tolist(), beat_finder=used)


# ======================================================================================
# 3. CHOREOGRAPHY
# ======================================================================================
DIFFICULTY = {
    "Easy":   dict(warm=0.30, full=0.65, dens=1.45, max_hand_every=2),
    "Medium": dict(warm=0.22, full=0.50, dens=1.00, max_hand_every=2),
    "Hard":   dict(warm=0.15, full=0.38, dens=0.75, max_hand_every=1),
}
STATE_SHARE = {"both": 0.70, "one": 0.25, "jump": 0.05}
BOTH_HANDS = [(0, 3), (1, 2), (0, 2), (1, 3)]
PHASE_LABEL = {1: "WARM-UP  -  FEET ONLY", 2: "HANDS JOIN IN", 3: "FULL BODY!", 4: "COOL DOWN"}


def build_chart(an, difficulty="Medium", lookahead=2.0, seed=7):
    cfg = DIFFICULTY[difficulty]
    rng = random.Random(seed)
    beats, energy, strength = an["beats"], an["energy"], an["strength"]
    duration = an["duration"]
    ib = float(np.median(np.diff(beats))) if len(beats) > 1 else 0.5
    start = lookahead + 3 * max(ib, 0.45) + 1.5
    end = duration - 1.5
    idxs = [i for i, b in enumerate(beats) if start <= b <= end]
    empty = dict(strips=[], jumps=[], hands=[], phases=[], first=None, tempo=an["tempo"], ib=ib,
                 difficulty=difficulty, lookahead=lookahead, stats={})
    if len(idxs) < 8:
        return empty
    t0, t1 = beats[idxs[0]], beats[idxs[-1]]
    span = max(t1 - t0, 1e-3)
    down = max(range(4), key=lambda o: sum(strength[i] for i in idxs if (i - o) % 4 == 0))

    strips, jumps, hands, phases = [], [], [], []
    feet = {"L": dict(lane=1, t0=None), "R": dict(lane=2, t0=None)}

    def close(f, t):
        s = feet[f]
        if s["t0"] is not None and t - s["t0"] > 0.05:
            strips.append(dict(side=f, lane=s["lane"], t0=s["t0"], t1=t))
        s["t0"] = None

    def plant(f, t, lane):
        feet[f]["lane"], feet[f]["t0"] = lane, t

    plant("L", t0, 1)
    plant("R", t0, 2)
    counts = {"both": 0, "one": 0, "jump": 0}
    n_units, last_state, lift_foot, step_foot, hand_side = 0, None, "R", "L", "L"
    last_phase = None

    def phase_of(p):
        if p < cfg["warm"]:
            return 1
        if p < cfg["full"]:
            return 2
        if p > 0.93:
            return 4
        return 3

    pos = 0
    while pos < len(idxs) - 1:
        i = idxs[pos]
        ta, e = beats[i], energy[i]
        p = (ta - t0) / span
        phase = phase_of(p)
        if phase != last_phase:
            phases.append(dict(t=ta, phase=phase, label=PHASE_LABEL[phase]))
            last_phase = phase

        # unit length (in beats) from song energy: fast/loud = short units, soft = long units
        target = 0.95 if e < 0.3 else (0.55 if e < 0.65 else 0.32)
        target *= cfg["dens"]
        if phase == 1:
            target *= 1.0 + 0.9 * (1 - p / cfg["warm"])     # very gentle start, builds up
        if phase == 4:
            target = max(target, 0.9)
        k = 4
        for c in (1, 2, 4):
            if c * ib >= target * 0.8:
                k = c
                break
        off = (i - down) % k
        if off:
            k -= off                                        # re-align with the bar
        nxt = min(pos + k, len(idxs) - 1)
        tb = beats[idxs[nxt]]
        u = tb - ta

        # choose the foot state so the totals stay close to 70 / 25 / 5 %
        allowed = {
            "both": True,
            "one": u >= 0.3 and phase != 4,
            "jump": (u >= 0.45 and last_state != "jump" and n_units >= 6 and phase != 4
                     and (phase > 1 or p > 0.5 * cfg["warm"])),
        }
        best, state = -1e9, "both"
        for s, share in STATE_SHARE.items():
            if not allowed[s]:
                continue
            sc = share * (n_units + 1) - counts[s] + rng.uniform(0, 0.35)
            if s == "jump" and share * (n_units + 1) - counts[s] < 0.5:
                sc -= 5
            if sc > best:
                best, state = sc, s
        if state == "one":
            cand = [f for f in (lift_foot, "L" if lift_foot == "R" else "R")
                    if feet[f]["t0"] is not None and feet[f]["t0"] < ta - 0.05]
            if not cand:
                state = "both"
        if state == "jump":
            if not all(feet[f]["t0"] is not None and feet[f]["t0"] < ta - 0.05 for f in "LR"):
                state = "both"

        if state == "both":
            # keep both feet down; often re-plant or move one foot on the beat (a step)
            if rng.random() < 0.35 + 0.45 * e:
                g = min(0.14, 0.3 * u)
                for f in (step_foot, "L" if step_foot == "R" else "R"):
                    s = feet[f]
                    if s["t0"] is not None and ta - g - s["t0"] > 0.12:
                        pair = (0, 1) if f == "L" else (2, 3)
                        lane = [l for l in pair if l != s["lane"]][0] if rng.random() < 0.6 else s["lane"]
                        close(f, ta - g)
                        plant(f, ta, lane)
                        step_foot = "L" if f == "R" else "R"
                        break
        elif state == "one":
            f = cand[0]
            close(f, ta + 0.12 * u)                          # planted on the beat, then lift
            pair = (0, 1) if f == "L" else (2, 3)
            plant(f, tb, rng.choice(pair))                   # land on the next beat
            lift_foot = "L" if f == "R" else "R"
        else:  # jump
            close("L", ta + 0.1 * u)
            close("R", ta + 0.1 * u)
            wide = feet["L"]["lane"] == 1 and feet["R"]["lane"] == 2
            a, b = (0, 3) if wide else (1, 2)
            jumps.append(dict(t=(ta + tb) / 2 + 0.05 * u, ta=ta, tb=tb))
            plant("L", tb, a)
            plant("R", tb, b)
        counts[state] += 1
        n_units += 1
        last_state = state

        # hands (after the warm-up), one decision per beat inside this unit
        if phase in (2, 3) and state != "jump":
            for q in range(pos, nxt):
                j = idxs[q]
                ej, sj, rel = energy[j], strength[j], j - down
                if phase == 2:
                    hk, prob_both = (4 if ej < 0.6 else 2), 0.0
                else:
                    hk = 4 if ej < 0.3 else (2 if ej < 0.7 else 1)
                    prob_both = 0.15 + 0.45 * ej
                    if ej < 0.22:
                        hk = 0
                if hk:
                    hk = max(hk, cfg["max_hand_every"])
                if hk and rel % hk == 0 and (hk > 1 or sj > 0.5):
                    tj = beats[j]
                    if rng.random() < prob_both:
                        a, b = rng.choice(BOTH_HANDS)
                        hands.append(dict(t=tj, side="L", lane=a))
                        hands.append(dict(t=tj, side="R", lane=b))
                    else:
                        lane = rng.choice((0, 1)) if hand_side == "L" else rng.choice((2, 3))
                        hands.append(dict(t=tj, side=hand_side, lane=lane))
                        hand_side = "R" if hand_side == "L" else "L"
        pos = nxt

    close("L", beats[idxs[-1]])
    close("R", beats[idxs[-1]])
    tot = max(1, n_units)
    stats = {k2: round(100 * v / tot, 1) for k2, v in counts.items()}
    strips.sort(key=lambda s: s["t0"])
    hands.sort(key=lambda h: h["t"])
    return dict(strips=strips, jumps=jumps, hands=hands, phases=phases, first=t0,
                tempo=an["tempo"], ib=ib, difficulty=difficulty, lookahead=lookahead, stats=stats)


# ======================================================================================
# 4. RENDERING
# ======================================================================================
C_L = (255, 245, 20)      # cyan   (BGR) - left
C_R = (255, 40, 255)      # magenta(BGR) - right


def make_fist_masks(size=256, mirror=False):
    import cv2
    fill = np.zeros((size, size), np.uint8)
    line = np.zeros_like(fill)
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))

    def rrect(m, x0, y0, x1, y1, r):
        cv2.rectangle(m, (x0 + r, y0), (x1 - r, y1), 255, -1)
        cv2.rectangle(m, (x0, y0 + r), (x1, y1 - r), 255, -1)
        for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r), (x0 + r, y1 - r), (x1 - r, y1 - r)):
            cv2.circle(m, (cx, cy), r, 255, -1)

    def part(draw):
        m = np.zeros_like(fill)
        draw(m)
        edge = cv2.morphologyEx(m, cv2.MORPH_GRADIENT, ker)
        line[m > 0] = 0
        fill[m > 0] = 255
        line[edge > 0] = 255

    part(lambda m: cv2.ellipse(m, (128, 134), (106, 92), 0, 0, 360, 255, -1))
    tops = [86, 64, 60, 74]
    for i in range(4):
        part(lambda m, i=i: rrect(m, 36 + i * 46, tops[i], 36 + i * 46 + 46, 176, 22))
    part(lambda m: rrect(m, 58, 146, 204, 202, 26))      # thumb across the fingers
    part(lambda m: rrect(m, 162, 156, 196, 192, 13))     # thumb nail
    if mirror:
        fill, line = fill[:, ::-1].copy(), line[:, ::-1].copy()
    fill = cv2.GaussianBlur(fill, (5, 5), 0).astype(np.float32) / 255
    line = cv2.GaussianBlur(line, (5, 5), 0).astype(np.float32) / 255
    return fill, line


class Renderer:
    def __init__(self, W, H, an, chart, title, pip_box=None):
        import cv2
        self.cv2 = cv2
        self.W, self.H, self.S = W, H, H / 1080.0
        self.title, self.chart, self.pip_box = title, chart, pip_box
        self.duration, self.look = an["duration"], chart["lookahead"]
        # camera
        self.f, self.cx, self.cy, self.h = 1.0667 * H, W / 2, 0.42 * H, 1.29
        self.Z0, self.Zfar = 3.0, 43.0
        self.Zmin = 0.97 * self.h * self.f / (H - self.cy)
        self.speed = (self.Zfar - self.Z0) / self.look
        self.wallX = 3.2
        self.hand_X = [-1.45, -0.5, 0.5, 1.45]
        self.hand_Y, self.hand_half = 0.56, 0.275
        # quarter-beat grid for the moving wall chevrons
        b = an["beats"]
        q = []
        for k in range(len(b) - 1):
            for j in range(4):
                q.append((b[k] + (b[k + 1] - b[k]) * j / 4, j == 0))
        q.append((b[-1], True))
        self.qt = [x[0] for x in q]
        self.qbeat = [x[1] for x in q]
        self.strips = chart["strips"]
        self.st0 = [s["t0"] for s in self.strips]
        self.max_strip = max([s["t1"] - s["t0"] for s in self.strips] + [1.0])
        self.hands, self.ht = chart["hands"], [h["t"] for h in chart["hands"]]
        self.jumps, self.jt = chart["jumps"], [j["t"] for j in chart["jumps"]]
        self.fist = {"L": make_fist_masks(), "R": make_fist_masks(mirror=True)}
        self.bg = self.make_bg()

    # ---------- helpers
    def P(self, X, Y, Z):
        return (self.cx + X * self.f / Z, self.cy - Y * self.f / Z)

    def F(self, X, Z):
        return self.P(X, -self.h, Z)

    def Zt(self, dt):
        return self.Z0 + dt * self.speed

    @staticmethod
    def ip(pts, s=1.0):
        return np.array([[int(round(x * s)), int(round(y * s))] for x, y in pts], np.int32)

    @staticmethod
    def shade(col, k):
        return tuple(int(max(0, min(255, c * k))) for c in col)

    @staticmethod
    def mix(a, b, k):
        return tuple(int(a[i] * (1 - k) + b[i] * k) for i in range(3))

    def text(self, img, s, org, scale, col, thick=2, center=True):
        cv2 = self.cv2
        font = cv2.FONT_HERSHEY_DUPLEX
        scale *= self.S
        thick = max(1, int(thick * self.S))
        (tw, th), _ = cv2.getTextSize(s, font, scale, thick)
        x, y = org
        if center:
            x, y = x - tw / 2, y + th / 2
        cv2.putText(img, s, (int(x), int(y)), font, scale, (0, 0, 0), thick + max(2, int(3 * self.S)), cv2.LINE_AA)
        cv2.putText(img, s, (int(x), int(y)), font, scale, col, thick, cv2.LINE_AA)

    def poly(self, img, glow, pts, col, glow_col=None, edge=None, edge_t=2):
        cv2 = self.cv2
        cv2.fillConvexPoly(img, self.ip(pts), col, cv2.LINE_AA)
        if edge is not None:
            cv2.polylines(img, [self.ip(pts)], True, edge, max(1, int(edge_t * self.S)), cv2.LINE_AA)
        if glow_col is not None and glow is not None:
            cv2.fillConvexPoly(glow, self.ip(pts, 0.5), glow_col, cv2.LINE_AA)

    def add_glow(self, img, glow, strength=1.0):
        cv2 = self.cv2
        g = cv2.GaussianBlur(glow, (0, 0), 9 * self.S)
        g = cv2.resize(g, (self.W, self.H), interpolation=cv2.INTER_LINEAR)
        if strength != 1.0:
            g = cv2.convertScaleAbs(g, alpha=strength)
        return cv2.add(img, g)

    def pad_pts(self, lane, grow=0.0):
        x0, x1 = -2 + lane + 0.05 - grow, -2 + lane + 0.95 + grow
        za, zb = self.Z0 - 0.42, self.Z0 + 0.42
        return [self.F(x0, za), self.F(x1, za), self.F(x1, zb), self.F(x0, zb)]

    # ---------- static background
    def make_bg(self):
        cv2, W, H, S = self.cv2, self.W, self.H, self.S
        yy = np.linspace(0, 1, H)[:, None, None]
        img = (np.array([22, 6, 18.]) * (1 - yy) + np.array([12, 6, 10.]) * yy).repeat(W, axis=1)
        img = np.clip(img, 0, 255).astype(np.uint8)
        glow = np.zeros((H // 2, W // 2, 3), np.uint8)
        zs = [self.Zmin, 4, 6, 9, 14, 22, 32, self.Zfar]
        X, Zf, h = self.wallX, self.Zfar, self.h
        for side, base in ((-1, (45, 15, 110)), (1, (120, 35, 30))):
            for a, b in zip(zs[:-1], zs[1:]):                       # wall, darker in the distance
                k = 1.0 - 0.75 * (a - self.Zmin) / (Zf - self.Zmin)
                pts = [self.P(side * X, -h, a), self.P(side * X, 6, a), self.P(side * X, 6, b), self.P(side * X, -h, b)]
                cv2.fillConvexPoly(img, self.ip(pts), self.shade(base, k), cv2.LINE_AA)
            for Y in np.arange(-h + 0.15, 6, 0.3):                  # horizontal slats
                a, b = self.P(side * X, Y, self.Zmin), self.P(side * X, Y, Zf)
                cv2.line(img, self.ip([a])[0], self.ip([b])[0], self.shade(base, 1.6), max(1, int(2 * S)), cv2.LINE_AA)
            sh = [self.F(side * 2, self.Zmin), self.F(side * X, self.Zmin), self.F(side * X, Zf), self.F(side * 2, Zf)]
            cv2.fillConvexPoly(img, self.ip(sh), self.shade(base, 0.35), cv2.LINE_AA)
        road = [self.F(-2, self.Zmin), self.F(2, self.Zmin), self.F(2, Zf), self.F(-2, Zf)]
        cv2.fillConvexPoly(img, self.ip(road), (20, 20, 22), cv2.LINE_AA)
        for Xs in np.arange(-2, 2.01, 0.2):                         # thin streaks on the road
            a, b = self.F(Xs, self.Zmin), self.F(Xs, Zf)
            cv2.line(img, self.ip([a])[0], self.ip([b])[0], (32, 30, 34), 1, cv2.LINE_AA)
        far = [self.P(-X, -h, Zf), self.P(X, -h, Zf), self.P(X, 6, Zf), self.P(-X, 6, Zf)]
        cv2.fillConvexPoly(img, self.ip(far), (14, 6, 12), cv2.LINE_AA)
        for lane in range(4):                                        # floor pads: double outline
            cv2.fillConvexPoly(img, self.ip(self.pad_pts(lane)), (24, 24, 26), cv2.LINE_AA)
            for d in (0, 7):
                pts = [(x, y + d * S) for x, y in self.pad_pts(lane, 0.0 if d == 0 else 0.02)]
                cv2.polylines(img, [self.ip(pts)], True, (235, 235, 235), max(1, int(2 * S)), cv2.LINE_AA)
        if self.pip_box:
            x, y, w, hh = self.pip_box
            cv2.rectangle(img, (x - 8, y - 8), (x + w + 7, y + hh + 7), (255, 60, 255), -1)
            cv2.rectangle(glow, ((x - 8) // 2, (y - 8) // 2), ((x + w + 7) // 2, (y + hh + 7) // 2), (255, 60, 255), -1)
        return self.add_glow(img, glow, 0.8)

    # ---------- moving corridor
    def draw_corridor(self, img, glow, t):
        cv2, S, X, h = self.cv2, self.S, self.wallX, self.h
        lo = bisect.bisect_left(self.qt, t + (self.Zmin - self.Z0) / self.speed)
        hi = bisect.bisect_right(self.qt, t + (self.Zfar - 1.5 - self.Z0) / self.speed)
        for j in range(hi - 1, lo - 1, -1):
            Z = self.Zt(self.qt[j] - t)
            beat = self.qbeat[j]
            k = min(1.0, (self.Zfar - Z) / 8)
            th = max(1, int((12 if beat else 6) * S * self.Z0 / Z))
            for side, core, gl, dim in ((-1, (190, 160, 255), (60, 40, 255), (70, 40, 190)),
                                        (1, (255, 190, 150), (255, 90, 40), (190, 70, 50))):
                pts = [self.P(side * X, 3.4, Z), self.P(side * X, 0.6, Z + 1.3), self.P(side * X, -h + 0.05, Z)]
                c = self.shade(core if beat else dim, k)
                a = self.ip(pts)
                cv2.polylines(img, [a], False, c, th, cv2.LINE_AA)
                cv2.polylines(glow, [self.ip(pts, 0.5)], False, self.shade(gl, k * (1.0 if beat else 0.5)),
                              max(1, th), cv2.LINE_AA)
                s0, s1 = self.F(side * 2.03, Z), self.F(side * X, Z)        # shoulder floor stripe
                cv2.line(img, self.ip([s0])[0], self.ip([s1])[0], self.shade(dim, 0.6 * k), max(1, th // 2), cv2.LINE_AA)

    # ---------- effects
    def shatter(self, img, glow, cx, cy, age, seed, col, n=22, scale=1.0, radial=False):
        cv2, S = self.cv2, self.S
        rng = random.Random(seed)
        k = max(0.0, 1 - age / 0.45)
        for _ in range(n):
            ang = rng.uniform(0, 2 * math.pi) if radial else rng.uniform(-math.pi * 0.95, -math.pi * 0.05)
            spd = rng.uniform(200, 750) * S * scale
            x = cx + math.cos(ang) * spd * age
            y = cy + math.sin(ang) * spd * age + (0 if radial else 1100 * S * age * age)
            sz = rng.uniform(8, 22) * S * scale * (0.5 + 0.5 * k)
            rot = rng.uniform(0, 6.28) + age * rng.uniform(-9, 9)
            pts = [(x + math.cos(rot + a) * sz * r, y + math.sin(rot + a) * sz * r)
                   for a, r in ((0, 1), (1.7, 0.7), (3.2, 1), (4.6, 0.8))]
            c = self.shade(self.mix(col, (255, 255, 255), rng.uniform(0.35, 0.85)), k)
            cv2.fillConvexPoly(img, self.ip(pts), c, cv2.LINE_AA)
            cv2.fillConvexPoly(glow, self.ip(pts, 0.5), self.shade(col, k), cv2.LINE_AA)
        for _ in range(8):
            ang = rng.uniform(0, 2 * math.pi)
            spd = rng.uniform(100, 400) * S * scale
            x, y = cx + math.cos(ang) * spd * age, cy + math.sin(ang) * spd * age
            cv2.circle(img, (int(x), int(y)), max(1, int(3 * S * k)), self.shade((60, 230, 255), k), -1, cv2.LINE_AA)

    def footprint(self, img, X0, X1, Za, L, side, col):
        """Footprint lying on the floor, toes pointing away from the dancer."""
        cv2 = self.cv2
        cxm, w = (X0 + X1) / 2, (X1 - X0)
        flip = 1 if side == "L" else -1           # big toe on the inner side

        def pt(u, v):
            return self.F(cxm + u * w * flip, Za + v * L)

        sole = []
        for a in np.linspace(0, 2 * math.pi, 18, endpoint=False):
            u = 0.2 * math.cos(a) * (0.8 + 0.2 * math.sin(a))
            v = 0.4 + 0.32 * math.sin(a)
            sole.append(pt(u, v))
        cv2.fillPoly(img, [self.ip(sole)], col, cv2.LINE_AA)
        for du, dv, r in ((0.15, 0.84, 0.075), (0.04, 0.88, 0.055), (-0.05, 0.87, 0.05),
                          (-0.13, 0.84, 0.045), (-0.2, 0.79, 0.04)):
            ring = [pt(du + r * math.cos(a), dv + r * 0.45 * math.sin(a)) for a in np.linspace(0, 6.28, 10, endpoint=False)]
            cv2.fillConvexPoly(img, self.ip(ring), col, cv2.LINE_AA)

    # ---------- feet
    def draw_strip(self, img, glow, s, t):
        X0, X1 = -2 + s["lane"] + 0.07, -2 + s["lane"] + 0.93
        za_raw, zb_raw = self.Zt(s["t0"] - t), self.Zt(s["t1"] - t)
        za, zb = max(self.Zmin, za_raw), min(self.Zfar, zb_raw)
        if zb <= za:
            return
        col = C_L if s["side"] == "L" else C_R
        fade = min(1.0, (self.Zfar - za) / 6)
        pts = [self.F(X0, za), self.F(X1, za), self.F(X1, zb), self.F(X0, zb)]
        self.poly(img, glow, pts, self.shade(col, 0.85 * fade), self.shade(col, 0.9 * fade),
                  edge=self.shade(self.mix(col, (255, 255, 255), 0.6), fade), edge_t=2)
        if za_raw >= self.Zmin - 2.6 and za_raw < self.Zfar - 1:
            L = min(2.6, zb_raw - za_raw - 0.2)
            if L > 0.8:      # drawn after the glow pass so it stays crisp
                self._post.append((X0, X1, za_raw + 0.08, L, s["side"], self.shade(col, 0.45 * fade)))

    def draw_feet(self, img, glow, t):
        cv2 = self.cv2
        lo = bisect.bisect_left(self.st0, t - self.max_strip - 0.5)
        hi = bisect.bisect_right(self.st0, t + self.look + 0.2)
        vis = self.strips[lo:hi]
        lit = {}
        for s in vis:
            if s["t0"] <= t <= s["t1"]:
                lit[s["lane"]] = C_L if s["side"] == "L" else C_R
        for lane, col in lit.items():                 # planted feet light up their pad
            self.poly(img, glow, self.pad_pts(lane), self.shade(col, 0.35), self.shade(col, 0.7))
        for s in sorted(vis, key=lambda s: -s["t0"]):
            self.draw_strip(img, glow, s, t)
        for lane in range(4):                         # redraw pad outlines on top
            cv2.polylines(img, [self.ip(self.pad_pts(lane))], True, (235, 235, 235), max(1, int(2 * self.S)), cv2.LINE_AA)
        for s in vis:                                 # landing burst
            age = t - s["t0"]
            if 0 <= age < 0.45:
                cx, cy = self.F(-2 + s["lane"] + 0.5, self.Z0)
                self.shatter(img, glow, cx, cy, age, hash((round(s["t0"], 3), s["lane"])),
                             C_L if s["side"] == "L" else C_R)

    # ---------- jumps
    def draw_jumps(self, img, glow, t):
        cv2, S, h = self.cv2, self.S, self.h
        lo = bisect.bisect_left(self.jt, t - 0.5)
        hi = bisect.bisect_right(self.jt, t + self.look + 0.2)
        for jmp in self.jumps[lo:hi][::-1]:
            Zc = self.Zt(jmp["t"] - t)
            zn, zf = max(self.Zmin + 0.05, Zc - 0.8), Zc + 0.8
            if zf <= self.Zmin + 0.1 or Zc > self.Zfar:
                pass
            else:
                fade = min(1.0, (self.Zfar - Zc) / 6)
                xl, xr, yb, yt = -2.1, 2.1, -h, -h + 1.0
                fr = [self.P(xl, yb, zn), self.P(xr, yb, zn), self.P(xr, yt, zn), self.P(xl, yt, zn)]
                bk = [self.P(xl, yb, zf), self.P(xr, yb, zf), self.P(xr, yt, zf), self.P(xl, yt, zf)]
                top = [fr[3], fr[2], bk[2], bk[3]]
                cv2.fillConvexPoly(glow, self.ip(top, 0.5), self.shade((150, 40, 160), 0.6 * fade), cv2.LINE_AA)
                cv2.fillConvexPoly(glow, self.ip(fr, 0.5), self.shade((200, 60, 220), 0.5 * fade), cv2.LINE_AA)
                th = max(2, int(5 * S * self.Z0 / max(zn, 1)))
                cb, cf = self.shade(C_L, fade), self.shade(C_R, fade)
                cv2.polylines(img, [self.ip(bk)], True, cb, max(1, th // 2), cv2.LINE_AA)
                for a, b in zip(fr, bk):
                    cv2.line(img, self.ip([a])[0], self.ip([b])[0], self.mix(cb, cf, 0.5), max(1, th // 2), cv2.LINE_AA)
                cv2.polylines(img, [self.ip(fr)], True, cf, th, cv2.LINE_AA)
                cv2.polylines(glow, [self.ip(fr, 0.5)], True, cf, th, cv2.LINE_AA)
                if Zc < 25 and Zc > self.Z0:
                    x, y = self.P(0, yt + 0.35, zn)
                    self.text(img, "JUMP", (x, y), 2.4 * self.Z0 / zn + 0.3, self.shade((255, 255, 255), fade), 3)
            dt = t - jmp["t"]
            if -0.25 < dt < 0.4:
                k = 1 - abs(dt) / 0.4
                self.text(img, "JUMP!", (self.cx, 0.6 * self.H), 3.2, self.shade((255, 120, 255), k), 6)
            if 0 <= dt < 0.45:
                for lane in (0, 3):
                    cx, cy = self.F(-2 + lane + 0.5, self.Z0)
                    self.shatter(img, glow, cx, cy, dt, hash((round(jmp["t"], 3), lane)), C_R if lane else C_L, n=14)

    # ---------- hands
    def blend_icon(self, img, x0, y0, w, h, fill, line, col_fill):
        cv2 = self.cv2
        if w < 10 or h < 10:
            return
        fm = cv2.resize(fill, (w, h), interpolation=cv2.INTER_AREA)
        lm = cv2.resize(line, (w, h), interpolation=cv2.INTER_AREA)
        ax0, ay0, ax1, ay1 = max(0, x0), max(0, y0), min(self.W, x0 + w), min(self.H, y0 + h)
        if ax1 <= ax0 or ay1 <= ay0:
            return
        fm = fm[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0, None]
        lm = lm[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0, None]
        roi = img[ay0:ay1, ax0:ax1].astype(np.float32)
        roi = roi * (1 - 0.6 * fm) + np.array(col_fill, np.float32) * 0.6 * fm
        roi = roi * (1 - lm) + 12 * lm
        img[ay0:ay1, ax0:ax1] = roi.astype(np.uint8)

    def draw_cube(self, img, glow, Xc, Zc, side, bright):
        cv2, S = self.cv2, self.S
        hh, Yc = self.hand_half, self.hand_Y
        zf, zb = Zc - hh, Zc + hh
        if zf <= 0.5:
            return
        xl, xr, yb, yt = Xc - hh, Xc + hh, Yc - hh, Yc + hh
        col = C_L if side == "L" else C_R
        if yb > 0:
            self.poly(img, None, [self.P(xl, yb, zf), self.P(xr, yb, zf), self.P(xr, yb, zb), self.P(xl, yb, zb)],
                      self.shade(col, 0.45 * bright))
        if xl > 0:
            self.poly(img, None, [self.P(xl, yb, zf), self.P(xl, yt, zf), self.P(xl, yt, zb), self.P(xl, yb, zb)],
                      self.shade(col, 0.6 * bright))
        if xr < 0:
            self.poly(img, None, [self.P(xr, yb, zf), self.P(xr, yt, zf), self.P(xr, yt, zb), self.P(xr, yb, zb)],
                      self.shade(col, 0.6 * bright))
        (x0, y0), (x1, y1) = self.P(xl, yt, zf), self.P(xr, yb, zf)
        x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
        cv2.rectangle(img, (x0, y0), (x1, y1), self.shade(col, bright), -1)
        cv2.rectangle(glow, (x0 // 2, y0 // 2), (x1 // 2, y1 // 2), self.shade(col, 0.9 * bright), -1)
        m = int(0.1 * (x1 - x0))
        fill, line = self.fist[side]
        self.blend_icon(img, x0 + m, y0 + m, x1 - x0 - 2 * m, y1 - y0 - 2 * m, fill, line,
                        self.shade(self.mix(col, (255, 255, 255), 0.35), bright))
        cv2.rectangle(img, (x0, y0), (x1, y1), self.shade((255, 255, 255), 0.8 * bright), max(1, int(2 * S)), cv2.LINE_AA)

    def draw_hands(self, img, glow, t):
        cv2, S = self.cv2, self.S
        lo = bisect.bisect_left(self.ht, t - 0.5)
        hi = bisect.bisect_right(self.ht, t + self.look + 0.2)
        vis = self.hands[lo:hi]
        for hnd in vis:                                    # target brackets for incoming punches
            dt = hnd["t"] - t
            if 0 <= dt < 0.8:
                k = 1 - dt / 0.8
                Xc = self.hand_X[hnd["lane"]]
                hh = self.hand_half
                (x0, y0), (x1, y1) = self.P(Xc - hh, self.hand_Y + hh, self.Z0 - hh), self.P(Xc + hh, self.hand_Y - hh, self.Z0 - hh)
                L = int(0.25 * (x1 - x0))
                c = self.shade((255, 255, 255), 0.7 * k)
                tth = max(1, int(3 * S))
                for (px, py, dx, dy) in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
                    px, py = int(px), int(py)
                    cv2.line(img, (px, py), (px + dx * L, py), c, tth, cv2.LINE_AA)
                    cv2.line(img, (px, py), (px, py + dy * L), c, tth, cv2.LINE_AA)
        for hnd in sorted(vis, key=lambda x: -x["t"]):
            dt = hnd["t"] - t
            Xc = self.hand_X[hnd["lane"]]
            if dt >= 0:
                Zc = self.Zt(dt)
                if Zc > self.Zfar:
                    continue
                self.draw_cube(img, glow, Xc, Zc, hnd["side"], min(1.0, (self.Zfar - Zc) / 6))
            elif dt > -0.45:
                age = -dt
                cx, cy = self.P(Xc, self.hand_Y, self.Z0 - self.hand_half)
                self.shatter(img, glow, cx, cy, age, hash((round(hnd["t"], 3), hnd["lane"], "h")),
                             C_L if hnd["side"] == "L" else C_R, n=26, scale=1.4, radial=True)

    # ---------- HUD
    def draw_hud(self, img, t):
        cv2, S, W, H = self.cv2, self.S, self.W, self.H
        frac = min(1.0, t / max(self.duration, 1e-3))
        cv2.rectangle(img, (0, 0), (W, int(7 * S)), (40, 20, 40), -1)
        cv2.rectangle(img, (0, 0), (int(W * frac), int(7 * S)), (255, 60, 255), -1)
        self.text(img, self.title[:48], (28 * S, 48 * S), 0.85, (255, 255, 255), 2, center=False)
        self.text(img, f"{self.chart['difficulty']}  |  {self.chart['tempo']:.0f} BPM", (28 * S, 84 * S), 0.55,
                  (230, 210, 255), 1, center=False)
        rem = max(0, self.duration - t)
        self.text(img, f"{int(rem // 60)}:{int(rem % 60):02d}", (W - 120 * S, 48 * S), 0.85, (255, 255, 255), 2, center=False)
        first, ib = self.chart.get("first"), max(self.chart.get("ib", 0.5), 0.45)
        if first is not None:
            for k, s in ((3, "3"), (2, "2"), (1, "1")):
                ts = first - k * ib
                if ts <= t < ts + ib:
                    f = (t - ts) / ib
                    self.text(img, s, (self.cx, 0.55 * H), 5 - 1.5 * f, self.shade((255, 255, 255), 1 - 0.5 * f), 7)
            if first - self.look - 4 < t < first - 3 * ib:
                self.text(img, "GET READY!", (self.cx, 0.5 * H), 1.8, (255, 230, 255), 3)
                self.text(img, "Stand on the two middle pads", (self.cx, 0.58 * H), 1.0, (255, 255, 160), 2)
        for ph in self.chart["phases"]:
            dt = t - (ph["t"] - 2.5)
            if 0 <= dt < 3.5:
                a = min(1, dt / 0.3, (3.5 - dt) / 0.5)
                self.text(img, ph["label"], (self.cx, 0.33 * H), 1.5, self.shade((120, 255, 255), a), 3)

    def frame(self, t):
        img = self.bg.copy()
        glow = np.zeros((self.H // 2, self.W // 2, 3), np.uint8)
        self._post = []
        self.draw_corridor(img, glow, t)
        self.draw_feet(img, glow, t)
        self.draw_jumps(img, glow, t)
        self.draw_hands(img, glow, t)
        img = self.add_glow(img, glow)
        for args in self._post:
            self.footprint(img, *args)
        self.draw_hud(img, t)
        return img


# ======================================================================================
# 5. JOB
# ======================================================================================
def make_video(src, out_dir, difficulty="Medium", height=1080, fps=30, lookahead=2.0,
               pip=True, mode="full", progress=None, log=print, stop_flag=None, ffmpeg=None):
    """mode: 'full' | 'preview_start' | 'preview_full_body'  (previews are 30 s)"""
    progress = progress or (lambda f, s: None)
    ff = ffmpeg or find_ffmpeg(log)
    if not ff:
        raise RuntimeError("FFmpeg was not found. Install it (e.g. 'winget install Gyan.FFmpeg') and try again.")
    base = os.path.splitext(os.path.basename(src))[0]
    H = int(height)
    W = int(round(H * 16 / 9 / 2) * 2)
    os.makedirs(out_dir, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="dancehw_")
    wav = os.path.join(tmp, "a.wav")

    log(f"Reading audio: {os.path.basename(src)}")
    progress(0.01, "Reading audio")
    extract_audio(ff, src, wav)
    progress(0.03, "Finding the beats")
    an = analyse(wav, log)
    log(f"  duration {an['duration']:.1f} s, tempo {an['tempo']:.0f} BPM, {len(an['beats'])} beats")
    chart = build_chart(an, difficulty, lookahead)
    st = chart["stats"]
    log(f"  feet: both down {st.get('both', 0)}%, one foot {st.get('one', 0)}%, jumps {st.get('jump', 0)}%"
        f"  |  {len(chart['hands'])} punches")

    pip_box = None
    if pip and has_real_video(ff, src):
        pw = int(0.22 * W) // 2 * 2
        ph = int(pw * 9 / 16) // 2 * 2
        pip_box = (W - pw - int(0.02 * W), int(0.40 * H), pw, ph)
        log("  original video shown picture-in-picture")

    t_start, t_end, suffix = 0.0, an["duration"], ""
    if mode != "full":
        if mode == "preview_full_body":
            ph3 = [p["t"] for p in chart["phases"] if p["phase"] == 3]
            t_start = max(0.0, (ph3[0] if ph3 else an["duration"] / 2) - 4.0)
        t_end = min(an["duration"], t_start + 30.0)
        suffix = "_preview"
    n_frames = int(math.floor((t_end - t_start) * fps + 1e-6))

    out = os.path.join(out_dir, f"{base}_dance_{difficulty.lower()}{suffix}.mp4")
    try:
        with open(os.path.join(out_dir, f"{base}_dance_{difficulty.lower()}_chart.json"), "w") as fj:
            json.dump(dict(source=os.path.basename(src), duration=an["duration"], chart=chart), fj, indent=1)
    except Exception:
        pass

    rend = Renderer(W, H, an, chart, base, pip_box)
    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-"]
    if t_start > 0:
        cmd += ["-ss", f"{t_start:.3f}"]
    cmd += ["-i", src]
    if pip_box:
        x, y, pw, ph = pip_box
        cmd += ["-filter_complex",
                f"[1:v]scale={pw}:{ph}:force_original_aspect_ratio=decrease,"
                f"pad={pw}:{ph}:(ow-iw)/2:(oh-ih)/2,setpts=PTS-STARTPTS[p];"
                f"[0:v][p]overlay={x}:{y}:eof_action=pass[v]", "-map", "[v]"]
    else:
        cmd += ["-map", "0:v"]
    cmd += ["-map", "1:a:0", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-r", str(fps), "-c:a", "aac", "-b:a", "192k",
            "-t", f"{n_frames / fps:.3f}", "-movflags", "+faststart", out]

    errlog = open(os.path.join(tmp, "ffmpeg.log"), "w+")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=errlog, creationflags=NOWIN)
    log(f"Rendering {n_frames} frames at {W}x{H}, {fps} fps ...")
    t0 = time.time()
    try:
        for i in range(n_frames):
            if stop_flag is not None and stop_flag.is_set():
                raise RuntimeError("Stopped by user")
            proc.stdin.write(rend.frame(t_start + i / fps).tobytes())
            if i % 15 == 0:
                el = time.time() - t0
                eta = el / max(i, 1) * (n_frames - i)
                progress(0.05 + 0.93 * i / n_frames,
                         f"Rendering {i}/{n_frames}  -  about {int(eta // 60)}m {int(eta % 60)}s left")
        proc.stdin.close()
        proc.wait()
    except (BrokenPipeError, OSError):
        proc.wait()
    except Exception:
        proc.kill()
        raise
    errlog.seek(0)
    msg = errlog.read()
    errlog.close()
    if proc.returncode != 0:
        raise RuntimeError("ffmpeg failed:\n" + msg[-1500:])
    progress(1.0, "Done")
    log(f"Saved: {out}  ({time.time() - t0:.0f} s)")
    return out


# ======================================================================================
# 6. WINDOWS
# ======================================================================================
def run_gui():
    """ONE Tk window for the whole program (setup screen first, then the main screen).
    Creating a second Tk() crashes Python 3.14 with 'Tcl_AsyncDelete'."""
    import tkinter as tk
    from tkinter import ttk, messagebox
    root = tk.Tk()
    root.title(APP_NAME + " - checking packages")
    root.geometry("780x620")
    setup_frm = ttk.Frame(root, padding=12)
    setup_frm.pack(fill="both", expand=True)
    ttk.Label(setup_frm, text="Checking / installing the packages Dance Highway needs ...",
              font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=6)
    box = tk.Text(setup_frm, bg="#14101c", fg="#e6dcff")
    box.pack(fill="both", expand=True)
    q = queue.Queue()
    result = {}

    def work():                      # background thread: never touches Tk objects
        try:
            result["status"] = run_setup(q.put)
        except Exception as e:
            q.put("Setup error: " + str(e))
            result["status"] = {}
        q.put(None)

    def poll_setup():
        try:
            while True:
                msg = q.get_nowait()
                if msg is None:
                    finish_setup()
                    return
                box.insert("end", msg + "\n")
                box.see("end")
        except queue.Empty:
            pass
        root.after(100, poll_setup)

    def finish_setup():
        try:
            _refresh_paths()
            global np
            import numpy as np        # noqa: F811
            import cv2                # noqa: F401
        except Exception as e:
            box.insert("end", f"\n!! {e}\n")
            messagebox.showerror(APP_NAME, "Required packages could not be installed automatically.\n\n"
                                 f"{e}\n\nOpen Thonny > Tools > Manage packages and install:\n"
                                 "numpy, opencv-python\n\nThen run this program again.")
            return
        setup_frm.destroy()
        build_main(root, result.get("status", {}))

    threading.Thread(target=work, daemon=True).start()
    root.after(100, poll_setup)
    root.mainloop()


def build_main(root, status):
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    root.title(APP_NAME)
    ff_holder = {"ff": find_ffmpeg(allow_winget_prompt=lambda: messagebox.askyesno(
        APP_NAME, "FFmpeg (needed to read songs and write videos) was not found.\n\n"
                  "Install it now with Windows 'winget'?"))}
    if not ff_holder["ff"]:
        messagebox.showwarning(APP_NAME, "FFmpeg is not available yet. Install it, then restart the program.\n"
                                         "Command prompt:  winget install Gyan.FFmpeg")

    files = []
    out_var = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "Videos", "DanceHighway"))
    diff_var, res_var, fps_var = tk.StringVar(value="Medium"), tk.StringVar(value="1080p"), tk.StringVar(value="30")
    look_var, pip_var, mode_var = tk.DoubleVar(value=2.0), tk.BooleanVar(value=True), tk.StringVar(value="Full song")
    st_var = tk.StringVar(value="Add one or more songs (MP3 / MP4) to start.")
    msgq, stop_flag, last_out = queue.Queue(), threading.Event(), {"path": None}

    pad = dict(padx=8, pady=4)
    frm = ttk.Frame(root, padding=10)
    frm.pack(fill="both", expand=True)
    ttk.Label(frm, text="Songs:").grid(row=0, column=0, sticky="nw", **pad)
    lst = tk.Listbox(frm, height=5)
    lst.grid(row=0, column=1, columnspan=3, sticky="ew", **pad)
    bfr = ttk.Frame(frm)
    bfr.grid(row=0, column=4, sticky="n", **pad)

    def add_files():
        for p in filedialog.askopenfilenames(title="Choose songs", filetypes=[
                ("Songs", "*.mp3 *.mp4 *.m4a *.wav *.mkv *.mov *.webm *.flac"), ("All files", "*.*")]):
            if p not in files:
                files.append(p)
                lst.insert("end", os.path.basename(p))

    def clear_files():
        files.clear()
        lst.delete(0, "end")

    ttk.Button(bfr, text="Add songs...", command=add_files).pack(fill="x", pady=2)
    ttk.Button(bfr, text="Clear", command=clear_files).pack(fill="x", pady=2)
    ttk.Label(frm, text="Save to:").grid(row=1, column=0, sticky="w", **pad)
    ttk.Entry(frm, textvariable=out_var).grid(row=1, column=1, columnspan=3, sticky="ew", **pad)
    ttk.Button(frm, text="Browse...", command=lambda: out_var.set(filedialog.askdirectory() or out_var.get())
               ).grid(row=1, column=4, **pad)
    ttk.Label(frm, text="Difficulty:").grid(row=2, column=0, sticky="w", **pad)
    ttk.Combobox(frm, textvariable=diff_var, values=list(DIFFICULTY), state="readonly", width=10).grid(row=2, column=1, sticky="w", **pad)
    ttk.Label(frm, text="Resolution:").grid(row=2, column=2, sticky="e", **pad)
    ttk.Combobox(frm, textvariable=res_var, values=["1080p", "720p"], state="readonly", width=8).grid(row=2, column=3, sticky="w", **pad)
    ttk.Label(frm, text="Frame rate:").grid(row=3, column=0, sticky="w", **pad)
    ttk.Combobox(frm, textvariable=fps_var, values=["30", "60"], state="readonly", width=10).grid(row=3, column=1, sticky="w", **pad)
    ttk.Label(frm, text="Render:").grid(row=3, column=2, sticky="e", **pad)
    ttk.Combobox(frm, textvariable=mode_var, state="readonly", width=26,
                 values=["Full song", "Preview 30 s (start)", "Preview 30 s (full-body part)"]).grid(row=3, column=3, sticky="w", **pad)
    ttk.Label(frm, text="Warning time (s):").grid(row=4, column=0, sticky="w", **pad)
    look_lbl = ttk.Label(frm, text="2.0 s  (bigger = slower, more time to react)")
    ttk.Scale(frm, from_=1.2, to=3.5, variable=look_var, orient="horizontal",
              command=lambda v: look_lbl.config(text=f"{float(v):.1f} s  (bigger = slower, more time to react)")
              ).grid(row=4, column=1, sticky="ew", **pad)
    look_lbl.grid(row=4, column=2, columnspan=2, sticky="w", **pad)
    ttk.Checkbutton(frm, text="Show original video picture-in-picture (MP4 input)", variable=pip_var
                    ).grid(row=5, column=1, columnspan=3, sticky="w", **pad)
    pbar = ttk.Progressbar(frm, maximum=1000)
    pbar.grid(row=6, column=0, columnspan=5, sticky="ew", **pad)
    ttk.Label(frm, textvariable=st_var).grid(row=7, column=0, columnspan=5, sticky="w", **pad)
    logbox = tk.Text(frm, height=12, bg="#14101c", fg="#e6dcff")
    logbox.grid(row=8, column=0, columnspan=5, sticky="nsew", **pad)
    bf = "librosa" if status.get("librosa") else "built-in"
    logbox.insert("end", f"Ready. Beat finder: {bf}.  FFmpeg: {'found' if ff_holder['ff'] else 'MISSING'}\n")

    btns = ttk.Frame(frm)
    btns.grid(row=9, column=0, columnspan=5, sticky="e", **pad)
    gen_btn = ttk.Button(btns, text="Generate dance video")
    stop_btn = ttk.Button(btns, text="Stop", state="disabled", command=stop_flag.set)

    def open_path(p):
        if p and os.path.exists(p):
            if os.name == "nt":
                os.startfile(p)
            else:
                subprocess.Popen(["xdg-open", p])

    ttk.Button(btns, text="Play last video", command=lambda: open_path(last_out["path"])).pack(side="left", padx=4)
    ttk.Button(btns, text="Open output folder", command=lambda: open_path(out_var.get())).pack(side="left", padx=4)
    stop_btn.pack(side="left", padx=4)
    gen_btn.pack(side="left", padx=4)
    frm.columnconfigure(1, weight=1)
    frm.columnconfigure(3, weight=1)
    frm.rowconfigure(8, weight=1)

    def worker(job_files, opts):
        for k, f in enumerate(job_files):
            try:
                msgq.put(("log", f"\n=== Song {k + 1}/{len(job_files)} ==="))
                out = make_video(f, **opts,
                                 progress=lambda fr, s, k=k: msgq.put(("prog", (k + fr) / len(job_files), s)),
                                 log=lambda s: msgq.put(("log", s)), stop_flag=stop_flag)
                msgq.put(("out", out))
            except Exception as e:
                msgq.put(("log", "ERROR: " + str(e)))
                msgq.put(("log", traceback.format_exc()))
                if stop_flag.is_set():
                    break
        msgq.put(("end", None))

    def start():
        if not files:
            messagebox.showinfo(APP_NAME, "Add at least one song first.")
            return
        if not ff_holder["ff"]:
            ff_holder["ff"] = find_ffmpeg()
            if not ff_holder["ff"]:
                messagebox.showerror(APP_NAME, "FFmpeg is still missing.\nCommand prompt:  winget install Gyan.FFmpeg")
                return
        mode = {"Full song": "full", "Preview 30 s (start)": "preview_start",
                "Preview 30 s (full-body part)": "preview_full_body"}[mode_var.get()]
        opts = dict(out_dir=out_var.get(), difficulty=diff_var.get(),
                    height=1080 if res_var.get() == "1080p" else 720, fps=int(fps_var.get()),
                    lookahead=round(look_var.get(), 2), pip=pip_var.get(), mode=mode, ffmpeg=ff_holder["ff"])
        stop_flag.clear()
        gen_btn.config(state="disabled")
        stop_btn.config(state="normal")
        threading.Thread(target=worker, args=(list(files), opts), daemon=True).start()

    gen_btn.config(command=start)

    def poll():
        try:
            while True:
                kind, *rest = msgq.get_nowait()
                if kind == "log":
                    logbox.insert("end", rest[0] + "\n")
                    logbox.see("end")
                elif kind == "prog":
                    pbar["value"] = rest[0] * 1000
                    st_var.set(rest[1])
                elif kind == "out":
                    last_out["path"] = rest[0]
                elif kind == "end":
                    gen_btn.config(state="normal")
                    stop_btn.config(state="disabled")
                    st_var.set("Finished. Copy the MP4 to a pen drive or cast it to the TV.")
        except queue.Empty:
            pass
        root.after(100, poll)

    poll()


def run_cli(argv):
    import argparse
    ap = argparse.ArgumentParser(description="Make a dance video from a song.")
    ap.add_argument("songs", nargs="+")
    ap.add_argument("--out", default=os.path.join(os.path.expanduser("~"), "Videos", "DanceHighway"))
    ap.add_argument("--difficulty", default="Medium", choices=list(DIFFICULTY))
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--look", type=float, default=2.0)
    ap.add_argument("--no-pip", action="store_true")
    ap.add_argument("--mode", default="full", choices=["full", "preview_start", "preview_full_body"])
    a = ap.parse_args(argv)
    run_setup(print)
    _refresh_paths()
    global np
    import numpy as np            # noqa: F811
    for s in a.songs:
        make_video(s, a.out, a.difficulty, a.height, a.fps, a.look, not a.no_pip, a.mode,
                   progress=lambda f, m: print(f"\r{f * 100:5.1f}%  {m:60s}", end="", flush=True))
        print()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        run_cli(sys.argv[1:])
    else:
        run_gui()
