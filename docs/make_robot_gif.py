"""Runs the simulated robot and draws its motion, saved as docs/robot.gif.

The positions and states come from the controller's telemetry. The gantry is only
a drawing: the simulation tracks a point, not a machine.

Run from the project folder:
    python -m pip install pillow
    python docs/make_robot_gif.py
"""

import itertools
import math
import queue
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from equipment_controller.commands import Command, CommandType, Event, EventKind
from equipment_controller.controller import Controller
from equipment_controller.driver import Position
from equipment_controller.faults import Fault, FaultInjector
from equipment_controller.simulated_robot import SimulatedRobot

OUTPUT = Path(__file__).with_name("robot.gif")
WIDTH, HEIGHT, PANEL_X = 900, 520, 610
SMOOTH = 2  # draw larger, then shrink, for smooth edges

BACKGROUND, PANEL, TEXT, DIM = "#0d1117", "#161b22", "#e6edf3", "#8b949e"
STATE_COLOURS = {
    "idle": "#56d364",
    "homing": "#79c0ff",
    "moving": "#79c0ff",
    "paused": "#e3b341",
    "error": "#ff7b72",
    "recovering": "#d2a8ff",
}
FONTS = [  # regular and bold
    ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf"),
    ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
]


def record():
    """Run a session. Returns (time, status, commands sent so far, target) entries."""
    faults = FaultInjector()
    robot = SimulatedRobot(speed_mm_s=130.0, faults=faults)
    entries = []
    log = []
    target = None
    start = time.time()

    def watch(until, command_id=None, extra_s=0.0):
        """Collect events until the given one, then for a little longer."""
        deadline = None
        while deadline is None or time.time() < deadline:
            try:
                event: Event = events.get(timeout=0.2)
            except queue.Empty:
                continue
            entries.append((event.timestamp - start, event.status, list(log), target))
            if event.kind is until and command_id in (None, event.command_id):
                deadline = deadline or time.time() + extra_s

    def move(x, y, z):
        nonlocal target
        target = Position(x, y, z)
        log.append(f"move {x} {y} {z}")
        return controller.submit(Command(CommandType.MOVE, target))

    def send(kind):
        nonlocal target
        target = Position(0, 0, 0) if kind is CommandType.HOME else None
        log.append(str(kind))
        return controller.submit(Command(kind))

    with Controller(robot, telemetry_period_s=0.06) as controller:
        events = controller.subscribe()
        watch(EventKind.TELEMETRY, extra_s=0.8)
        watch(EventKind.COMPLETED, send(CommandType.HOME), 0.5)
        watch(EventKind.COMPLETED, move(260, 60, 20), 0.5)
        moving = move(200, 250, 90)
        watch(EventKind.STARTED, moving, 0.7)
        log.append("pause")
        controller.pause()
        watch(EventKind.PAUSED, moving, 1.2)
        log.append("resume")
        controller.resume()
        watch(EventKind.COMPLETED, moving, 0.6)
        log.append("inject collision")
        faults.inject(Fault.COLLISION)
        watch(EventKind.TELEMETRY, extra_s=0.8)
        watch(EventKind.FAILED, move(40, 60, 10), 1.6)
        watch(EventKind.COMPLETED, send(CommandType.RECOVER), 0.9)
        watch(EventKind.COMPLETED, send(CommandType.HOME), 2.0)
    return entries


def project(x, y, z):
    """Turn millimetres into picture coordinates, seen from above one corner."""
    scale = 0.82 * SMOOTH
    return (
        305 * SMOOTH + (x - y) * math.cos(math.pi / 6) * scale,
        203 * SMOOTH + ((x + y) * 0.5 - z) * scale,
    )


def shade(colour, factor):
    rgb = (int(colour[i : i + 2], 16) for i in (1, 3, 5))
    return tuple(min(255, int(value * factor)) for value in rgb)


def box(pen, low, high, colour):
    """Draw the three faces of a box that can be seen."""
    (x0, y0, z0), (x1, y1, z1) = low, high
    left = [(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)]
    right = [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)]
    top = [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    for face, factor in ((left, 0.62), (right, 0.8), (top, 1.0)):
        pen.polygon([project(*corner) for corner in face], fill=shade(colour, factor))


def ring(pen, x, y, z, radius, colour, width=2):
    """Draw a flat circle at a height."""
    points = []
    for i in range(33):
        angle = math.tau * i / 32
        point = (x + radius * math.cos(angle), y + radius * math.sin(angle), z)
        points.append(project(*point))
    pen.line(points, fill=colour, width=width * SMOOTH, joint="curve")


def draw_scene(pen, status, trail, target, colour):
    p = status.position
    box(pen, (-45, -20, -16), (345, 320, 0), "#30363d")
    for i in range(0, 301, 50):
        pen.line([project(i, 0, 0), project(i, 300, 0)], fill="#484f58", width=SMOOTH)
        pen.line([project(0, i, 0), project(300, i, 0)], fill="#484f58", width=SMOOTH)
    for x in (-36, 324):
        box(pen, (x, -20, 0), (x + 12, 320, 8), "#6e7681")

    if target is not None:
        ring(pen, target.x, target.y, 0, 13, "#e6edf3")
        foot, tip = project(target.x, target.y, 0), project(target.x, target.y, target.z)
        pen.line([foot, tip], fill="#6e7681", width=SMOOTH)
        r = 4 * SMOOTH
        pen.ellipse((tip[0] - r, tip[1] - r, tip[0] + r, tip[1] + r), fill="#e6edf3")
    ring(pen, p.x, p.y, 0, 7, colour)

    # The frame, back to front. The arm hangs in front of the beam.
    back, front = p.y - 34, p.y - 16
    box(pen, (-38, back, 8), (-22, front, 155), "#8b949e")
    box(pen, (-38, back, 148), (338, front, 170), "#b1bac4")
    if len(trail) > 1:
        pen.line([project(*point) for point in trail], fill="#388bfd", width=2 * SMOOTH)
    box(pen, (p.x - 9, p.y - 9, p.z + 14), (p.x + 9, p.y + 9, 145), "#d0d7de")
    box(pen, (p.x - 20, p.y - 16, 140), (p.x + 20, p.y + 14, 180), "#388bfd")
    if p.z > 0:  # the top of the arm rises out of the carriage
        box(pen, (p.x - 9, p.y - 9, 180), (p.x + 9, p.y + 9, 180 + p.z), "#d0d7de")
    box(pen, (p.x - 13, p.y - 13, p.z), (p.x + 13, p.y + 13, p.z + 14), colour)
    box(pen, (322, back, 8), (338, front, 155), "#8b949e")

    if status.state == "error":
        x, y = project(p.x, p.y, p.z + 7)
        for i in range(12):
            angle = math.tau * i / 12
            near, far = 26 * SMOOTH, (44 if i % 2 else 36) * SMOOTH
            c, s = math.cos(angle), math.sin(angle)
            ends = (x + near * c, y + near * s, x + far * c, y + far * s)
            pen.line(ends, fill="#ff7b72", width=3 * SMOOTH)


def draw_panel(pen, fonts, status, log, colour):
    regular, bold, big = fonts

    def text(x, y, words, font, fill):
        pen.text((x * SMOOTH, y * SMOOTH), words, font=font, fill=fill)

    pen.rectangle((PANEL_X * SMOOTH, 0, WIDTH * SMOOTH, HEIGHT * SMOOTH), fill=PANEL)
    x = PANEL_X + 28
    text(x, 26, "STATE", regular, DIM)
    text(x, 44, status.state.upper(), big, colour)
    text(x, 94, "homed" if status.homed else "not homed", regular, DIM)
    text(x, 136, "POSITION (mm)", regular, DIM)
    p = status.position
    for i, (axis, value) in enumerate((("X", p.x), ("Y", p.y), ("Z", p.z))):
        text(x, 158 + i * 26, axis, bold, DIM)
        text(x + 28, 158 + i * 26, f"{value:.1f}", bold, TEXT)
    text(x, 262, "COMMANDS", regular, DIM)
    for i, line in enumerate(log[-7:]):
        latest = i == len(log[-7:]) - 1
        text(x, 284 + i * 25, line, bold if latest else regular, TEXT if latest else DIM)
    text(24, 20, "Simulated 3-axis robot", bold, TEXT)
    text(24, 43, "Live telemetry", regular, DIM)


def load_fonts():
    for regular, bold in FONTS:
        try:
            return (
                ImageFont.truetype(regular, 14 * SMOOTH),
                ImageFont.truetype(bold, 16 * SMOOTH),
                ImageFont.truetype(bold, 32 * SMOOTH),
            )
        except OSError:
            continue
    raise SystemExit("no suitable font found; add one to FONTS")


def make_palette():
    """Every colour used, in each shade and blended with the background."""
    solid = [*STATE_COLOURS.values(), "#388bfd", "#b1bac4", "#d0d7de", "#8b949e"]
    solid += ["#6e7681", "#30363d", TEXT]
    colours = [shade(BACKGROUND, 1.0), shade(PANEL, 1.0), shade("#484f58", 1.0)]
    for colour in solid:
        faces = [shade(colour, factor) for factor in (1.0, 0.8, 0.62)]
        back = shade(PANEL, 1.0)
        edges = [
            tuple(int(b + (f - b) * part) for f, b in zip(faces[0], back, strict=True))
            for part in (0.2, 0.4, 0.55, 0.75, 0.9)
        ]
        colours += faces + edges
    image = Image.new("P", (1, 1))
    image.putpalette([value for colour in colours for value in colour])
    return image


def render(entries):
    fonts = load_fonts()
    frames, marks, trail, last = [], [], [], None
    for when, status, log, target in entries:
        p = status.position
        look = (p, status.state, status.homed, log, target)
        if look == last:
            continue  # nothing changed, so the previous frame just lasts longer
        last = look
        trail = [*trail, (p.x, p.y, p.z)][-45:]
        colour = STATE_COLOURS[status.state]
        image = Image.new("RGB", (WIDTH * SMOOTH, HEIGHT * SMOOTH), BACKGROUND)
        pen = ImageDraw.Draw(image)
        draw_scene(pen, status, trail, target, colour)
        draw_panel(pen, fonts, status, log, colour)
        mark = round(when * 100)  # GIF times are in hundredths of a second
        if marks and mark - marks[-1] < 3:  # too short for a GIF frame
            frames.pop()
        else:
            marks.append(mark)
        frames.append(image.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS))
    marks.append(round(entries[-1][0] * 100))
    durations = [(b - a) * 10 for a, b in itertools.pairwise(marks)]
    palette = make_palette()
    first, *rest = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    first.save(OUTPUT, save_all=True, append_images=rest, duration=durations, loop=0)


if __name__ == "__main__":
    print("running the simulated robot for about 20 seconds...")
    session = record()
    print("drawing...")
    render(session)
    print(f"saved {OUTPUT}")
