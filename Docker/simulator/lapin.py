"""Fenêtre macOS de visualisation du banc PyNab local."""
import json
import math
import queue
import re
import socket
import subprocess
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

BENCH = Path(__file__).resolve().parent
DOCKER = "/Applications/Docker.app/Contents/Resources/bin/docker"
DARK = "#191b20"
COLORS = ["#c2c3c4", "#fc5859", "#61e48b", "#ffdb52",
          "#609aff", "#ef7ddc", "#62e0ec", "#ffffff"]
updates = queue.Queue()
marker = "\x1b[2J\x1b[H"
ansi = re.compile(r"\x1b\[4([0-7])m \x1b\[49m")


def read_frames():
    while True:
        try:
            with socket.create_connection(("127.0.0.1", 10544), 3) as sock:
                sock.settimeout(None)
                with sock.makefile("r", encoding="utf-8") as stream:
                    for line in stream:
                        if marker not in line:
                            continue
                        top = line.split(marker)[-1].strip()
                        ears = re.fullmatch(r"(\d+).*?(\d+)", top)
                        rows = [stream.readline().rstrip("\n") for _ in range(10)]
                        if not ears or not rows[-1]:
                            continue
                        def cells(row):
                            return ansi.sub(lambda m: m[1], row)
                        nose = cells(rows[5]).strip()[3]
                        belly = cells(rows[7]).strip()
                        foot = cells(rows[9]).strip()[3]
                        leds = [nose, belly[2], belly[4], belly[6], foot]
                        updates.put(("frame", [int(n) for n in ears.groups()],
                                     [int(c) if c.isdigit() else 0 for c in leds]))
        except (OSError, ValueError, IndexError):
            pass
        updates.put(("offline",))
        time.sleep(1)


def demo():
    try:
        cmd = [DOCKER, "--context", "desktop-linux", "compose", "-p",
               "pynab-ear-simulator", "exec", "-T", "pynab", "python"]
        check = ('import sys; sys.path.insert(0,"/lab"); import qualification as q; '
                 'assert q.native({"type":"gestalt","request_id":"vue"})["hardware"]["model"]=="Virtual nab"; '
                 'q.wait_idle("/lab/native_adapter.py")')
        subprocess.run(cmd + ["-c", check], cwd=BENCH, check=True, timeout=40)
        sequence = json.loads((BENCH / "calibration-enki.json").read_text())
        req = {"operation": "animate", **sequence}
        reply = subprocess.run(cmd + ["/lab/native_adapter.py"], cwd=BENCH,
                               input=json.dumps(req), capture_output=True, text=True,
                               check=True, timeout=45)
        status = json.loads(reply.stdout)["status"]
        print("Calibration:", status, flush=True)
        updates.put(("done", "Prêt" if status == "completed" else status))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        updates.put(("done", f"Essai interrompu · {err}"))


# Frontal video of three repetitions at 30 fps. Times are seconds.
# Drawing angles are anchored to the commanded end poses, not shaft angles.
CALIBRATED_PATHS = {
    ("right", 0, 45): ((0, 0), (.2, 6), (.4, 17), (.6, 32), (.85, 45)),
    ("left", 0, 90): ((0, 0), (.2, 0), (.4, 12), (.6, 16), (.85, 45),
                      (1.1, 69), (1.35, 83), (1.55, 90)),
    ("right", 45, 0): ((0, 45), (.15, 44), (.4, 59), (.8, 84),
                       (1.15, 89), (1.45, 87), (1.7, 77), (2, 57),
                       (2.25, 30), (2.55, 11), (2.85, 0)),
    ("left", 90, 0): ((0, 90), (.5, 96), (.8, 93), (1, 84),
                      (1.3, 64), (1.6, 36), (1.85, 18), (2.1, 5), (2.25, 0)),
}


class EarMotion:
    """Follow a measured path when both its anatomical side and endpoints match."""
    def __init__(self, side):
        self.side = side
        self.target = self.started = self.origin = self.duration = 0.0
        self.phase_start = self.phase_end = 0.0
        self.path = ()

    def angle(self, now):
        elapsed = max(0, now - self.started)
        if elapsed >= self.duration:
            return self.target
        if self.path:
            for (start, a), (end, b) in zip(self.path, self.path[1:]):
                if elapsed <= end:
                    return a + (b - a) * (elapsed - start) / (end - start)
        t = elapsed / self.duration
        return self.origin + (self.target - self.origin) * t * t * (3 - 2 * t)

    def phase(self, now):
        if not self.duration:
            return self.phase_end
        fraction = min(1.0, max(0.0, (now - self.started) / self.duration))
        return self.phase_start + (self.phase_end - self.phase_start) * fraction

    def move(self, target, now):
        if target != self.target:
            # The Enki sequence always commands FORWARD, including the return.
            self.phase_start = self.phase(now) % math.tau
            end = (target / 11.25) * math.tau / 17
            self.phase_end = self.phase_start + (end - self.phase_start) % math.tau
            self.origin = self.angle(now)
            self.path = CALIBRATED_PATHS.get((self.side, self.origin, target), ())
            self.target = target
            self.started = now
            self.duration = self.path[-1][0] if self.path else abs(target - self.origin) / 45.0


DEPTH_RANGE = 0.68


def ear_tint(depth):
    rear = (88, 101, 121)
    front = (255, 249, 231)
    weight = max(0.0, min(1.0, (depth / DEPTH_RANGE + 1) / 2))
    rgb = [round(a + (b - a) * weight) for a, b in zip(rear, front)]
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def projections(angle, phase):
    # Approximate depth from the forward motor cycle. The video anchors the
    # frontal angle; a side recording is needed to measure depth amplitude.
    depth = DEPTH_RANGE * math.sin(phase)
    length = math.sqrt(1 - depth * depth)
    a = math.radians(angle)
    return length * math.sin(a), length * math.cos(a), depth


def draw(angles, phases, lights):
    c.delete("all")
    def oval(box, fill):
        c.create_oval(*box, fill=fill, outline="")
    oval((197,462,443,485), "#101115")
    c.create_polygon(320,196, 379,206, 416,263, 439,368, 445,431,
                     433,455, 396,471, 320,477, 244,471, 207,455,
                     195,431, 201,368, 224,263, 261,206,
                     smooth=True, splinesteps=36,
                     fill="#efeeeb", outline="#c4c4c4", width=2)
    for x in (290, 350):
        oval((x-5,267,x+5,279), "#393b3e")
        oval((x-2,269,x,271), "#dadbdd")
    c.create_line(307,308,320,315,333,308, smooth=True, splinesteps=24,
                  width=2, fill="#66676a", capstyle=tk.ROUND)
    for x,side,angle,phase in zip((264,376),(-1,1),angles,phases):
        outward, up, depth = projections(angle, phase)
        y = 219
        tip = (x + side*110*outward, y - 110*up)
        c.create_line(x,y-138,x,y,fill="#70757c",dash=(4,6))
        for width,color in ((42,"#b6b7b9"),(38,ear_tint(depth))):
            c.create_line(x,y,*tip,fill=color,width=width,capstyle=tk.ROUND)
        if angle:
            c.create_arc(x-52,y-52,x+52,y+52,start=90,
                         extent=-side*angle,style=tk.ARC,outline="#8cb3ee",width=2)
        c.create_text(x+side*84,82,text=f"{angle:.0f}°",fill="#e8ecf1",font=("Helvetica",18))
    for (x,y,r),v in zip(((320,291,6),(269,385,8),(320,385,8),(371,385,8),(320,455,5)),lights):
        oval((x-r,y-r,x+r,y+r),COLORS[v])
    c.create_text(105,306,text="Moteur 0\nDroite d’Enki",fill="#c6cbd3",justify="center",font=("Helvetica",13))
    c.create_text(535,306,text="Moteur 1\nGauche d’Enki",fill="#c6cbd3",justify="center",font=("Helvetica",13))

    for x, depth, label in ((245, -DEPTH_RANGE, "Arrière"), (343, DEPTH_RANGE, "Avant")):
        oval((x-5,23,x+5,33), ear_tint(depth))
        c.create_text(x+12,28,text=label,anchor="w",fill="#d0d5dd",font=("Helvetica",12))


def start():
    button.configure(state="disabled")
    message.set("Démonstration en cours")
    threading.Thread(target=demo, daemon=True).start()


def refresh():
    global lights, previous_view
    now = time.monotonic()
    while not updates.empty():
        event = updates.get()
        if event[0] == "frame":
            for ear, position in zip(ear_motion, event[1]):
                ear.move(position * 11.25, now)
            lights = tuple(event[2])
            connection.set("Connecté au simulateur")
        elif event[0] == "offline":
            connection.set("En attente du simulateur")
        else:
            message.set(event[1])
            button.configure(state="normal")
    view = (tuple(ear.angle(now) for ear in ear_motion), tuple(ear.phase(now) for ear in ear_motion), lights)
    if view != previous_view:
        draw(*view)
        previous_view = view
    root.after(16, refresh)


if __name__ == "__main__":
    ear_motion = [EarMotion("right"), EarMotion("left")]
    lights = (0,) * 5
    previous_view = None
    root = tk.Tk()
    root.title("Enki · Lapin virtuel")
    root.configure(bg=DARK)
    root.resizable(False,False)
    connection = tk.StringVar(value="Connexion…")
    message = tk.StringVar(value="")
    tk.Label(root,textvariable=connection,bg=DARK,fg="#adc6b5",font=("Helvetica",13)).pack(pady=(15,0))
    c = tk.Canvas(root,width=640,height=490,bg=DARK,highlightthickness=0)
    c.pack()
    button = ttk.Button(root,text="Rejouer les trois répétitions",command=start)
    button.pack()
    tk.Label(root,textvariable=message,bg=DARK,fg="#bcc0c9").pack(pady=(3,10))
    threading.Thread(target=read_frames, daemon=True).start()
    refresh()
    root.lift()
    root.after(750,start)
    root.mainloop()
