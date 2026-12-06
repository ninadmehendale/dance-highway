# Dance Highway 🕺💃

**Turn any MP3 / MP4 song into a full-screen dance-along video for your TV.**

Dance Highway listens to a song, finds its beats and energy, and builds a choreography of
**foot steps, hand punches and jumps**. It then renders a neon "note highway" video, timed to the
music, that you can play on a big TV and dance along to. Inspired by immersive
dance-workout videos, and designed mainly for Bollywood dance numbers.

| Feet on the highway | Jump over the box | Punch the cubes |
|---|---|---|
| ![Feet](docs/feet.jpg) | ![Jump](docs/jump.jpg) | ![Punch](docs/punch.jpg) |

---

## How to read the screen

The screen works like a **mirror**: stand facing the TV, and your left is on the left.

| What you see | What to do |
|---|---|
| **Cyan strip** | Your **left foot** stays on that pad |
| **Magenta strip** | Your **right foot** stays on that pad |
| Gap in a strip | Lift that foot |
| Footprint on a strip | Put the foot down here |
| Neon box with **JUMP** | Jump over it with both feet |
| Cyan / magenta **fist cube** | Punch it with your left / right hand when it reaches the brackets |
| 4 white pads at the bottom | The 4 floor positions (2 for the left foot, 2 for the right) |

## How the routine is built

* **Warm-up: feet only.** Hands are added later. After that comes a **full body** part, then a **cool down**.
* **Feet rule:** both feet on the ground **~70%** of the time, one foot lifted **~25%**, jumps **~5%**.
* **Follows the music:** loud, fast parts get busier and soft parts get calmer. In very soft parts the hands rest.
* **Choose your moves (checkboxes):** steps with both feet down, one foot at a time, jumps (few / some / lots), one-hand punches, both-hand punches. Untick **"Hands and feet at the same time"** and they take turns every 2 bars, with a "HANDS ONLY" / "FEET!" cue on screen.
* **Speed:** *Auto* follows the song's energy. **0.5x** = a move every 2 beats, **1x** = a move on every beat, **2x** = two moves per beat. Every move lands exactly on the beat grid.
* **Difficulty:** Easy, Medium or Hard. This changes how fast the routine builds up and how busy it gets.
* **Timing:** every move lands on a detected beat. Bass (kick / dhol) is weighted more heavily so steps fall on the strong beats.

## Features

* Works with MP3, MP4, M4A, WAV, MKV, MOV, WEBM and FLAC.
* For MP4s, the original video plays picture-in-picture. For MP3s, the screen shows the highway with the audio.
* The output MP4 uses the song's own audio, timed frame by frame.
* 1080p or 720p, at 30 or 60 fps.
* Adjustable warning time: how long a move is visible before you need to do it.
* 30-second preview renders, to check a song quickly.
* Queue several songs and render them one after another.
* Saves a `_chart.json` file with every step, punch and jump.
* **Send to TV**: plays the video on your smart TV over Wi-Fi with one click (see below).

## Installation (Windows, beginner friendly)

1. Install **[Thonny](https://thonny.org)**. It comes with Python.
2. Download `DanceHighway.py` from this repository.
3. Open it in Thonny and press **Run (F5)**.

On the first run the app **installs everything it needs by itself**. This can take 5–10 minutes, once.

* It uses `numpy`, `opencv-python`, `imageio-ffmpeg` and `librosa`.
* If a package fails, it retries several ways: user install, ready-made packages only, and a setting for strict college/office networks.
* If **librosa** can't be installed (common on very new Python versions), it uses a **built-in numpy beat finder** instead.
* If **imageio-ffmpeg** can't be installed, it uses an FFmpeg already on the PC. If there isn't one, it offers to install it with `winget`.

Manual install, if you prefer:

```bash
pip install -r requirements.txt
python DanceHighway.py
```

## Usage

### Window

1. **Add songs...** and pick one or more songs.
2. Choose the difficulty, resolution, frame rate and warning time.
3. Optionally pick **Preview 30 s** to check a song quickly.
4. Click **Generate dance video**.
5. Copy the MP4 to a pen drive, or cast it to the TV.

### Command line

```bash
python DanceHighway.py song.mp3 --difficulty Hard --height 1080 --fps 30
python DanceHighway.py clip.mp4 --mode preview_full_body
python DanceHighway.py song.mp3 --speed 1x --moves steps,jumps,hand_both --jumps Lots
python DanceHighway.py --help
```

## Send to TV 📺

Click **Send to TV...** in the main window.

1. **Find my TV**: searches your Wi-Fi for smart TVs (DLNA / UPnP media renderers). This starts automatically when the window opens.
2. **Play on TV** (Method 1, Wi-Fi cast, no setup on the TV): the PC shares the video on your home network and tells the TV to play it. Many TVs are fussy about how a video is described, so it tries several formats until the TV accepts one. **Pause / Resume / Stop** control the TV from the PC. Keep the window open while the TV plays.
3. **Copy to TV & play** (Method 2, for Android TVs): if the TV refuses the cast, turn on **Developer options → USB/ADB debugging** on the TV and enter its IP address. The app copies the video to the TV over Wi-Fi (ADB) and opens it there. The video is also kept on the TV in `Movies/DanceHighway.mp4`.

The first time, if Windows Firewall asks about Python, allow it on **Private networks**, and make sure your Wi-Fi is set to *Private* in Windows.

Tested on a Sansui (Skyworth) 4K TV: Method 1 worked first time.

## How it works

1. **Audio**: FFmpeg extracts mono 22 kHz audio from the song.
2. **Beats and energy**: librosa (or the built-in tracker: spectral flux, autocorrelation tempo, dynamic-programming beat tracking) finds the beats. Gaps in quiet intros and breaks are filled in, and the loudness of each beat is measured.
3. **Choreography**: the song is split into units of 1, 2 or 4 beats, depending on its energy. Each unit is given a foot state (both feet down / one foot / jump) so the overall split stays at 70/25/5. Hand punches are added after the warm-up.
4. **Rendering**: a pinhole-camera 3D scene (corridor, highway, strips, cubes, jump boxes, particle bursts, glow) is drawn with OpenCV, frame by frame. Frames are streamed into FFmpeg, which encodes the video with the original audio (and the picture-in-picture video for MP4s).

5. **Send to TV**: SSDP discovery, a small HTTP server with Range and DLNA headers, and UPnP AVTransport SOAP commands (SetAVTransportURI / Play / Pause / Stop), with fallback descriptions of the file. The optional ADB method uses `adb-shell`, installed on demand.

## Project structure

```
DanceHighway.py     single-file app (setup, analysis, choreography, renderer, Send to TV, GUI, CLI)
requirements.txt    Python packages
docs/               screenshots
```

## Author

**Dr. Ninad Mehendale**, K. J. Somaiya School of Engineering, Somaiya Vidyavihar University, Mumbai.

## License

MIT. See [LICENSE](LICENSE).
