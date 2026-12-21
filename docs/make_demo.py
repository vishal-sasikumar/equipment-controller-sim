"""Records a real client session on this computer and saves it as docs/demo.gif.

Run from the project folder:
    python -m pip install pillow
    python docs/make_demo.py
"""

import itertools
import subprocess
import sys
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUTPUT = Path(__file__).with_name("demo.gif")

# Each command, and how long to watch before sending the next one.
SCRIPT = [
    ("home", 1.9),
    ("move 200 200 80", 1.9),
    ("pause", 1.9),
    ("resume", 2.8),
    ("inject collision", 1.4),
    ("move 0 0 0", 2.8),
    ("recover", 1.4),
    ("home", 2.6),
]
KEY_S = 0.05  # time per typed letter in the replay
END_PAUSE_S = 4.0

FONTS = [  # regular and bold
    ("C:/Windows/Fonts/consola.ttf", "C:/Windows/Fonts/consolab.ttf"),
    ("DejaVuSansMono.ttf", "DejaVuSansMono-Bold.ttf"),
]
LINE_H, BAR_H, MARGIN = 21, 36, 20
BACKGROUND, BAR, TAB = "#0c0c0c", "#1f1f1f", "#0c0c0c"
WHITE, GREY, YELLOW = "#f2f2f2", "#9a9a9a", "#e3b341"
COLOURS = {
    "started": "#79c0ff",
    "resumed": "#79c0ff",
    "completed": "#56d364",
    "paused": YELLOW,
    "failed": "#ff7b72",
}


def record():
    """Run the real server and client. Returns (time, kind, text) entries."""
    python = [sys.executable, "-u", "-m"]
    server = subprocess.Popen(
        [*python, "equipment_controller", "--port", "0", "--speed", "100"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    client = None
    try:
        port = server.stdout.readline().strip().rsplit(":", 1)[-1]
        client = subprocess.Popen(
            [*python, "equipment_controller.client", "--port", port],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        entries = [(0.0, "output", client.stdout.readline().rstrip())]
        while "quit" not in (line := client.stdout.readline()):  # skip the help text
            if not line:
                raise SystemExit("the client could not connect to the server")
        start = time.perf_counter()

        def read():
            for line in client.stdout:
                entries.append((time.perf_counter() - start, "output", line.rstrip()))

        threading.Thread(target=read, daemon=True).start()
        time.sleep(1.5)
        for command, watch_s in SCRIPT:
            entries.append((time.perf_counter() - start, "command", command))
            client.stdin.write(command + "\n")
            client.stdin.flush()
            time.sleep(watch_s)
        return sorted(entries, key=lambda entry: entry[0])
    finally:
        for process in (client, server):
            if process is not None:
                process.kill()
                process.wait()


def load_fonts():
    for regular, bold in FONTS:
        try:
            return ImageFont.truetype(regular, 16), ImageFont.truetype(bold, 16)
        except OSError:
            continue
    raise SystemExit("no suitable font found; add one to FONTS")


def colour_of(text):
    if text.startswith("#"):
        return COLOURS.get(text.split()[1], GREY)
    return YELLOW if text.startswith("fault armed") else GREY


def draw(size, fonts, lines, typed):
    regular, bold = fonts
    image = Image.new("RGB", size, BACKGROUND)
    pen = ImageDraw.Draw(image)

    title = "python -m equipment_controller.client  (simulation)"
    pen.rectangle((0, 0, size[0], BAR_H), fill=BAR)
    pen.rounded_rectangle(
        (8, 7, 40 + regular.getlength(title), BAR_H + 8), radius=7, fill=TAB
    )
    pen.text((24, BAR_H / 2 + 3), title, font=regular, fill=WHITE, anchor="lm")
    y, x = BAR_H // 2, size[0] - 118
    pen.line((x, y, x + 10, y), fill=WHITE)
    pen.rectangle((x + 44, y - 5, x + 54, y + 5), outline=WHITE)
    pen.line((x + 88, y - 5, x + 98, y + 5), fill=WHITE)
    pen.line((x + 88, y + 5, x + 98, y - 5), fill=WHITE)

    y = BAR_H + 14
    for kind, text in lines:
        is_command = kind == "command"
        fill = WHITE if is_command else colour_of(text)
        pen.text((MARGIN, y), text, font=bold if is_command else regular, fill=fill)
        y += LINE_H
    pen.text((MARGIN, y), typed, font=bold, fill=WHITE)
    x = MARGIN + bold.getlength(typed)
    pen.rectangle((x + 1, y + 1, x + 8, y + 17), fill=GREY)
    return image


def render(entries):
    fonts = load_fonts()
    longest = max(fonts[0].getlength(text) for _, _, text in entries)
    size = (int(longest) + 2 * MARGIN, BAR_H + 26 + LINE_H * (len(entries) + 1))

    steps = []  # (time, lines so far, text being typed)
    lines = []
    for when, kind, text in entries:
        if kind == "command":
            for n in range(1, len(text) + 1):
                steps.append((when - KEY_S * (len(text) - n + 1), list(lines), text[:n]))
        lines.append((kind, text))
        steps.append((when, list(lines), ""))

    frames, times = [], []
    for when, shown, typed in steps:
        if times and when - times[-1] < 0.02:  # too short for a GIF frame
            frames.pop()
        else:
            times.append(when)
        frames.append(draw(size, fonts, shown, typed))
    times.append(times[-1] + END_PAUSE_S)

    # GIF times are in hundredths of a second.
    marks = [round(t * 100) for t in times]
    durations = [(b - a) * 10 for a, b in itertools.pairwise(marks)]
    palette = frames[-1].quantize(64)
    first, *rest = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    first.save(OUTPUT, save_all=True, append_images=rest, duration=durations, loop=0)


if __name__ == "__main__":
    print("recording for about 20 seconds...")
    session = record()
    for _, _, line in session:
        print(line)
    render(session)
    print(f"saved {OUTPUT}")
