import asyncio, ctypes, datetime, io, json, os, queue, sys, threading, time, urllib.parse, urllib.request, webbrowser
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, simpledialog
from ctypes import wintypes
try:
    from PIL import Image, ImageDraw, ImageOps, ImageSequence, ImageTk
except ImportError:
    Image = None
try:
    from pycaw.pycaw import AudioUtilities
except ImportError:
    AudioUtilities = None
try:
    import psutil
except ImportError:
    psutil = None

try:
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Media
    import winrt.windows.foundation, winrt.windows.foundation.collections
except ImportError:
    Media = None

try:
    import sounddevice, vosk
except (ImportError, OSError):
    vosk = None
if sys.stderr is None:  # .pyw / EXE have no console, the model download needs one
    sys.stdout = sys.stderr = open(os.devnull, "w")

FROZEN = getattr(sys, "frozen", False)
APP = sys.executable if FROZEN else os.path.abspath(__file__)
DATA = os.path.join(os.path.dirname(APP), "settings.json")
W, KEY = 300, "#ff00fe"
DEFAULT_BG = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "default.gif")
THEMES = {  # top, bottom, text, button, border
    "Windows 7 Aero": ("#cfe6fb", "#4f86bd", "#0b2540", "#e8f4ff", "#ffffff"),
    "Dark": ("#2b2f36", "#14161a", "#f2f2f2", "#3a404a", "#555b66"),
    "Light": ("#ffffff", "#e6e9ee", "#1d1d1f", "#ffffff", "#b8bec8"),
    "Green": ("#d8f3dc", "#40916c", "#081c15", "#effaf1", "#ffffff"),
}
FEATURES = {"spotify": "Spotify controls", "cover": "Album cover", "timer": "Timer / Pomodoro / Alarm",
            "notes": "Quick notes", "shortcuts": "App shortcuts", "monitor": "CPU / RAM",
            "weather": "Weather", "prayer": "Prayer times", "games": "Free games",
            "compact": "Compact mode (expand on hover)"}

try:
    with open(DATA, encoding="utf-8") as f:
        cfg = json.load(f)
except (OSError, ValueError):
    cfg = {}
S = 1.0  # current scale
song, player, message, mouse, dropdown = "", None, "", (-1, -1), None
pills = {}
on = cfg.setdefault("sections", {k: k in ("spotify", "cover", "monitor", "games") for k in FEATURES})

results = queue.Queue()
games, new_ids, hits, bg_cache = [], set(), [], {}
track, weather, prayers, cover = "", "", {}, None
timer_end, pomodoro, alarm, vol_open, hover = None, None, None, False, False
frame, height, last_fetch, alerted = 0, 260, 0, set()

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except (AttributeError, OSError):
    pass
root = tk.Tk()
DPI = root.winfo_fpixels("1i") / 96
FONTS = ["Segoe UI", "Segoe UI Semibold", "Bahnschrift", "Calibri", "Tahoma",
         "Verdana", "Trebuchet MS", "Consolas"]
root.overrideredirect(True)
for opt, val in (("-alpha", 0.94), ("-transparentcolor", KEY)):
    try:
        root.attributes(opt, val)
    except tk.TclError:
        pass
canvas = tk.Canvas(root, width=W, height=height, bg=KEY, highlightthickness=0)
canvas.pack()


def save():
    with open(DATA, "w", encoding="utf-8") as f:
        json.dump(cfg, f)


def background_path():
    """The chosen picture, the default GIF, or "" after "Remove background"."""
    return cfg.get("background", DEFAULT_BG if os.path.isfile(DEFAULT_BG) else "")


def theme():
    return THEMES.get(cfg.get("theme"), THEMES["Windows 7 Aero"])


# ---------- internet ----------
def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def run(kind, job):
    def work():
        try:
            results.put((kind, job()))
        except Exception:
            results.put((kind, None))
    threading.Thread(target=work, daemon=True).start()


def fetch_city():
    q = urllib.parse.quote(cfg.get("city", "Algiers"))
    place = json.loads(get(f"https://geocoding-api.open-meteo.com/v1/search?count=1&name={q}"))["results"][0]
    pos = f"latitude={place['latitude']}&longitude={place['longitude']}"
    if on["weather"]:
        run("weather", lambda: f"{place['name']}: " + str(round(json.loads(get(
            f"https://api.open-meteo.com/v1/forecast?{pos}&current=temperature_2m"
        ))["current"]["temperature_2m"])) + "°C")
    if on["prayer"]:
        run("prayer", lambda: json.loads(get(
            f"https://api.aladhan.com/v1/timings?{pos}&method=19"))["data"]["timings"])


def fetch_all():
    global last_fetch
    last_fetch = time.time()
    if on["games"]:
        run("games", lambda: json.loads(get("https://www.gamerpower.com/api/giveaways?type=game&platform=pc")))
    if on["weather"] or on["prayer"]:
        run("city", fetch_city)


def fetch_cover(name):
    q = urllib.parse.quote(name)
    info = json.loads(get(f"https://itunes.apple.com/search?limit=1&entity=song&term={q}"))["results"][0]
    return name, get(info["artworkUrl100"])


# ---------- Spotify ----------
def spotify_windows():
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def check(hwnd, _):
        if user32.GetWindowTextLengthW(hwnd):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            handle = kernel32.OpenProcess(0x1000, False, pid.value)
            if handle:
                path, size = ctypes.create_unicode_buffer(520), wintypes.DWORD(520)
                kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size))
                kernel32.CloseHandle(handle)
                if path.value.lower().endswith("spotify.exe"):
                    title, cls = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(64)
                    user32.GetWindowTextW(hwnd, title, 256)
                    user32.GetClassNameW(hwnd, cls, 64)
                    if cls.value.startswith("Chrome_WidgetWin"):
                        found.append((hwnd, title.value))
        return True

    user32.EnumWindows(check, 0)
    return found


async def session(action=None, ticks=0):
    for x in (await Media.request_async()).get_sessions():
        if "spotify" in x.source_app_user_model_id.lower():
            if action == "seek":
                await x.try_change_playback_position_async(ticks)
            elif action:
                await getattr(x, action)()
            else:
                info, line = await x.try_get_media_properties_async(), x.get_timeline_properties()
                playing = int(x.get_playback_info().playback_status) == 4
                pos = line.position.total_seconds()
                if playing:
                    age = datetime.datetime.now(datetime.timezone.utc) - line.last_updated_time
                    pos += age.total_seconds()
                return f"{info.artist} - {info.title}", pos, line.end_time.total_seconds()


def media(command):
    if Media:
        name = {12: "try_skip_previous_async", 14: "try_toggle_play_pause_async",
                11: "try_skip_next_async"}[command]
        run("done", lambda: asyncio.run(session(name)))
        return
    windows = spotify_windows()
    if windows:
        ctypes.windll.user32.PostMessageW(windows[0][0], 0x0319, windows[0][0], command << 16)
    else:
        start("spotify:")


def volumes():
    if AudioUtilities:
        for s in AudioUtilities.GetAllSessions():
            if s.Process and s.Process.name().lower() == "spotify.exe":
                yield s.SimpleAudioVolume


def set_volume(level):
    for v in volumes():
        v.SetMasterVolume(min(max(level, 0), 1), None)
    draw()


def get_volume():
    return next((v.GetMasterVolume() for v in volumes()), None)


# ---------- actions ----------
def start(path):
    try:
        os.startfile(path)
    except OSError:
        messagebox.showerror("Open", f"Cannot open {path}")


def set_timer(minutes, mode=None):
    global timer_end, pomodoro
    timer_end = time.time() + minutes * 60 if minutes else None
    pomodoro = mode


def set_alarm():
    global alarm
    value = simpledialog.askstring("Alarm", "Time (HH:MM), empty to cancel:", parent=root)
    if value is None:
        return
    try:
        alarm = datetime.datetime.strptime(value, "%H:%M").strftime("%H:%M") if value else None
    except ValueError:
        messagebox.showerror("Alarm", "Write it like 07:30")


def notify(value):
    global message
    message = value
    root.bell()


def dismiss():
    global message
    message = ""


def edit_notes():
    win = tk.Toplevel(root)
    win.title("Notes")
    box = tk.Text(win, width=40, height=12, font=("Segoe UI", 11))
    box.pack(fill="both", expand=True)
    box.insert("1.0", cfg.get("notes", ""))

    def close():
        cfg["notes"] = box.get("1.0", "end-1c")
        save()
        win.destroy()

    win.protocol("WM_DELETE_WINDOW", close)


def close_list():
    global dropdown
    if dropdown:
        dropdown.destroy()
        dropdown = None


def show_games():
    global dropdown
    if dropdown:
        close_list()
        return
    dropdown = win = tk.Toplevel(root)
    win.overrideredirect(True)
    win.configure(bg=theme()[4], padx=2, pady=2)
    box = tk.Listbox(win, height=8, font=("Segoe UI", 9), bg=theme()[3], fg=theme()[2], bd=0)
    box.pack(fill="both", expand=True)
    tk.Label(win, text="Source: GamerPower.com", font=("Segoe UI", 7),
             bg=theme()[3], fg=theme()[2]).pack(fill="x")
    shown = list(games)
    for g in shown:
        box.insert("end", ("★ " if g["id"] in new_ids else "") + g["title"])

    def pick(e):
        if box.curselection():
            webbrowser.open(shown[box.curselection()[0]]["open_giveaway_url"])
            close_list()

    box.bind("<<ListboxSelect>>", pick)
    win.bind("<Escape>", lambda e: close_list())
    win.update_idletasks()
    w, h = root.winfo_width(), win.winfo_reqheight()
    y = root.winfo_y() + root.winfo_height()
    if y + h > work_area()[3]:
        y = root.winfo_y() - h
    win.geometry(f"{w}x{h}+{root.winfo_x()}+{y}")
    cfg["seen"] = [g["id"] for g in games]
    new_ids.clear()
    save()


def settings():
    win = tk.Toplevel(root)
    win.title("Settings")
    boxes = {}
    for key, label in FEATURES.items():
        boxes[key] = tk.BooleanVar(value=on.get(key, False))
        tk.Checkbutton(win, text=label, variable=boxes[key]).pack(anchor="w", padx=15)
    tk.Label(win, text="City (weather and prayer):").pack(anchor="w", padx=15, pady=(8, 0))
    city = tk.Entry(win)
    city.insert(0, cfg.get("city", "Algiers"))
    city.pack(fill="x", padx=15)
    style = tk.StringVar(value=cfg.get("theme", "Windows 7 Aero"))
    tk.OptionMenu(win, style, *THEMES).pack(fill="x", padx=15, pady=5)

    def background(clear=False):
        path = "" if clear else filedialog.askopenfilename(
            parent=win, filetypes=[("Pictures", "*.jpg *.jpeg *.png *.gif *.webp")])
        if path or clear:
            cfg["background"] = path
            bg_cache.clear()
            save()

    def default_background():
        cfg.pop("background", None)
        bg_cache.clear()
        save()

    def add_shortcut():
        path = filedialog.askopenfilename(parent=win, filetypes=[("Programs", "*.exe *.lnk"), ("All", "*.*")])
        if path:
            name = os.path.splitext(os.path.basename(path))[0]
            cfg["shortcuts"] = (cfg.get("shortcuts", []) + [[name, path]])[-4:]
            save()

    for label, action in (("Choose background", background), ("Remove background", lambda: background(True)),
                          ("Default background", default_background),
                          ("Add shortcut (max 4)", add_shortcut),
                          ("Clear shortcuts", lambda: (cfg.pop("shortcuts", None), save()))):
        tk.Button(win, text=label, command=action).pack(fill="x", padx=15, pady=1)

    opacity = tk.Scale(win, from_=0, to=100, orient="horizontal", label="Button opacity")
    opacity.set(cfg.get("opacity", 30))
    opacity.pack(fill="x", padx=15)

    tk.Label(win, text="Font:").pack(anchor="w", padx=15)
    family = tk.StringVar(value=cfg.get("font", "Segoe UI"))
    tk.OptionMenu(win, family, *FONTS).pack(fill="x", padx=15)
    shadow = tk.BooleanVar(value=cfg.get("shadow", bool(background_path())))
    tk.Checkbutton(win, text="Text shadow (for busy pictures)", variable=shadow).pack(anchor="w", padx=15)

    def pick_color():
        color = colorchooser.askcolor(parent=win)[1]
        if color:
            cfg["color"] = color
            save()

    def top_right():
        cfg.pop("pos", None)
        place()

    tk.Button(win, text="Button color", command=pick_color).pack(fill="x", padx=15, pady=1)
    tk.Button(win, text="Move to top right", command=top_right).pack(fill="x", padx=15, pady=1)
    auto = tk.BooleanVar(value=cfg.get("autostart", False))
    if FROZEN:
        tk.Checkbutton(win, text="Start with Windows", variable=auto).pack(anchor="w", padx=15)

    def shot_folder():
        path = filedialog.askdirectory(parent=win)
        if path:
            cfg["shots"] = path
            save()

    tk.Button(win, text="Screenshot folder", command=shot_folder).pack(fill="x", padx=15, pady=1)

    def apply():
        cfg["opacity"], cfg["autostart"] = opacity.get(), auto.get()
        cfg["font"], cfg["shadow"] = family.get(), shadow.get()
        autostart()
        on.update({k: v.get() for k, v in boxes.items()})
        cfg["city"], cfg["theme"] = city.get().strip() or "Algiers", style.get()
        bg_cache.clear()
        save()
        fetch_all()
        win.destroy()

    tk.Button(win, text="Save", command=apply).pack(fill="x", padx=15, pady=10)


# ---------- voice, screenshot, clip ----------
commands = queue.Queue()
listening = threading.Event()
mic_thread = None


def load_model():
    """Use the model packed inside the EXE, else let vosk download it."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    if not os.path.isdir(os.path.join(base, "model")):
        return vosk.Model(lang="en-us")
    old = os.getcwd()
    os.chdir(base)  # relative path: vosk fails on folders with Arabic letters
    try:
        return vosk.Model("model")
    finally:
        os.chdir(old)


def listen():
    try:
        model = load_model()
        words = json.dumps(["screenshot", "screen shot", "clip it", "[unk]"])
        rec = vosk.KaldiRecognizer(model, 16000, words)
        audio = queue.Queue()
        with sounddevice.RawInputStream(samplerate=16000, blocksize=4000, dtype="int16", channels=1,
                                        callback=lambda data, *_: audio.put(bytes(data))):
            commands.put("ready")
            while listening.is_set():
                if rec.AcceptWaveform(audio.get(timeout=5)):
                    heard = json.loads(rec.Result())["text"]
                    if heard in ("screenshot", "screen shot"):
                        commands.put("shot")
                    elif heard == "clip it":
                        commands.put("clip")
    except Exception as error:
        listening.clear()
        try:
            with open(os.path.join(os.path.dirname(APP), "voice_error.txt"), "w", encoding="utf-8") as f:
                f.write(repr(error))
        except OSError:
            pass
        commands.put("error")


def start_mic():
    global mic_thread
    listening.set()
    if not (mic_thread and mic_thread.is_alive()):
        mic_thread = threading.Thread(target=listen, daemon=True)
        mic_thread.start()
        notify("Starting microphone...")


def toggle_mic():
    if not vosk:
        notify("Install vosk and sounddevice")
        return
    cfg["voice"] = not listening.is_set()
    if cfg["voice"]:
        start_mic()
    else:
        listening.clear()
        notify("Microphone off")
    save()


def beep():
    try:
        import winsound
        winsound.MessageBeep()
    except ImportError:
        root.bell()


def screenshot():
    global message
    try:
        from PIL import ImageGrab
        folder = cfg.get("shots") or os.path.join(os.path.expanduser("~"), "Pictures", "Sakura")
        os.makedirs(folder, exist_ok=True)
        ImageGrab.grab(all_screens=True).save(
            os.path.join(folder, f"{datetime.datetime.now():%Y-%m-%d_%H-%M-%S-%f}.png"))
        message = "Screenshot saved"
    except Exception:
        message = "Screenshot failed"
    beep()


def clip():
    """Win+Alt+G: Xbox Game Bar saves the last moments."""
    global message
    for key, flag in ((0x5B, 0), (0x12, 0), (0x47, 0), (0x47, 2), (0x12, 2), (0x5B, 2)):
        ctypes.windll.user32.keybd_event(key, 0, flag, 0)
    message = "Clip command sent"
    beep()


def poll_commands():
    global message
    while not commands.empty():
        command = commands.get()
        if command == "ready":
            message = "Listening: screenshot / clip it"
        elif command == "error":
            notify("Mic error: see voice_error.txt")
        elif listening.is_set():
            screenshot() if command == "shot" else clip()
        draw()
    root.after(150, poll_commands)


# ---------- drawing ----------
def rounded(x1, y1, x2, y2, r, **kw):
    pts = [x1+r, y1, x1+r, y1, x2-r, y1, x2-r, y1, x2, y1, x2, y1+r, x2, y1+r, x2, y2-r, x2, y2-r,
           x2, y2, x2-r, y2, x2-r, y2, x1+r, y2, x1+r, y2, x1, y2, x1, y2-r, x1, y2-r,
           x1, y1+r, x1, y1+r, x1, y1]
    return canvas.create_polygon(pts, smooth=True, **kw)


def font(size):
    return (cfg.get("font", "Segoe UI"), -max(8, round(size * S * 4 / 3)))  # pixels


def text(x, y, value, size=10, **kw):
    fill = theme()[2]
    if cfg.get("shadow", bool(background_path())) and Image:
        canvas.create_text(x+1, y+1, text=value, font=font(size), fill="#000000", **kw)
    if background_path() and Image:
        fill = "#ffffff"
    canvas.create_text(x, y, text=value, font=font(size), fill=fill, **kw)


def pill(w, h, color, alpha):
    """A see-through glass pill, drawn large then shrunk for smooth edges."""
    key = (w, h, color, alpha)
    if key not in pills:
        if len(pills) > 80:
            pills.clear()
        rgb = tuple(int(color[i:i+2], 16) for i in (1, 3, 5))
        big = Image.new("RGBA", (w*3, h*3))
        ImageDraw.Draw(big).rounded_rectangle((0, 0, w*3-1, h*3-1), h*3//2, fill=rgb + (alpha,),
                                              outline=(255, 255, 255, 170), width=3)
        shine = Image.new("RGBA", big.size)
        ImageDraw.Draw(shine).rounded_rectangle((h//2, 4, w*3-h//2, h*3//2), h*3//4, fill=(255, 255, 255, 45))
        pills[key] = ImageTk.PhotoImage(Image.alpha_composite(big, shine).resize((w, h)))
    return pills[key]


def button(x1, y, x2, label, action, color=None, size=9):
    over = x1*S <= mouse[0] <= x2*S and y*S <= mouse[1] <= (y+28)*S
    fill = color or cfg.get("color", theme()[3])
    alpha = 230 if color else min(255, round(cfg.get("opacity", 30) * 2.55) + (70 if over else 0))
    if Image:
        image = pill(round((x2-x1)*S), round(28*S), fill, alpha)
        canvas.create_image(x1, y, anchor="nw", image=image)
    else:
        rounded(x1, y, x2, y+28, 14, fill=fill, outline=theme()[4])
    if label:
        text((x1+x2)/2, y+14, label, size)
    hits.append((x1, y, x2, y+28, action))


def row(y, items):
    width = 260 / len(items)
    for i, (label, action) in enumerate(items):
        button(20 + i*width + 2, y, 20 + (i+1)*width - 2, label, action)


def backgrounds(w, h):
    """Rounded background frames for this size (picture, GIF or gradient)."""
    if (w, h) in bg_cache:
        return bg_cache[w, h]
    if len(bg_cache) > 2:
        bg_cache.clear()
    frames = []
    mask = Image.new("1", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w-1, h-1), round(22*S), fill=1)

    # glass rim: a faint light that fades inwards, plus a soft top shine
    glass = Image.new("RGBA", (w, h))
    g = ImageDraw.Draw(glass)
    r = round(22*S)
    g.rounded_rectangle((3, 3, w-4, round(55*S)), max(r-3, 1), fill=(255, 255, 255, 28))
    for i, alpha in enumerate((95, 70, 45, 28, 15, 7)):
        g.rounded_rectangle((i, i, w-1-i, h-1-i), max(r-i, 1), outline=(255, 255, 255, alpha))

    def add(img, delay):
        img = Image.alpha_composite(img.convert("RGBA"), glass)
        out = Image.new("RGB", (w, h), KEY)
        out.paste(img, (0, 0), mask)
        frames.append((ImageTk.PhotoImage(out), delay))

    try:
        with Image.open(background_path()) as src:
            for i, f in enumerate(ImageSequence.Iterator(src)):
                if i == 100:
                    break
                add(ImageOps.fit(f.convert("RGB"), (w, h)), max(f.info.get("duration", 100), 40))
    except Exception:
        frames.clear()
        top, bottom = [tuple(int(c[i:i+2], 16) for i in (1, 3, 5)) for c in theme()[:2]]
        img = Image.new("RGB", (w, h))
        d = ImageDraw.Draw(img)
        for y in range(h):
            d.line((0, y, w, y), fill=tuple(int(a + (b-a)*y/h) for a, b in zip(top, bottom)))
        add(img, 1000)
    bg_cache[w, h] = frames
    return frames


def layout_height(full):
    """Fixed height: space stays reserved even while data is missing."""
    h = 98
    if full:
        parts = {"weather": 24, "prayer": 40, "spotify": 80 + (72 if on["cover"] else 0),
                 "timer": 56, "notes": 88, "shortcuts": 34, "monitor": 22, "games": 34}
        h += sum(v for k, v in parts.items() if on[k])
    return h + 8


def clock_time(seconds):
    return f"{int(seconds)//60}:{int(seconds)%60:02}"


def draw():
    global height, S
    canvas.delete("all")
    hits.clear()
    full = not on["compact"] or hover
    base = layout_height(full)
    left_, top_, right_, bottom_ = work_area()
    S = min(cfg.get("scale", DPI), (bottom_ - top_) / base, (right_ - left_) / W)
    now = datetime.datetime.now()
    text(W/2, 38, now.strftime("%H:%M"), 32)
    if message:
        text(W/2, 80, "🔔 " + message, 10)
        hits.append((20, 70, 280, 92, dismiss))
    else:
        text(W/2, 80, f"{now:%A}, {now.day} {now:%B %Y}", 11)
    button(254, 10, 286, "⚙", settings)
    button(14, 10, 46, "🎤", toggle_mic, "#1db954" if listening.is_set() else None)
    y = 98
    if full and on["weather"]:
        text(W/2, y+8, weather or "Weather..."); y += 24
    if full and on["prayer"]:
        for i, name in enumerate(("Fajr", "Dhuhr", "Asr", "Maghrib", "Isha")):
            text(44 + i*53, y+8, name, 8); text(44 + i*53, y+24, prayers.get(name, "--:--")[:5], 9)
        y += 40
    if full and on["spotify"]:
        if on["cover"]:
            if cover and cover[0] == song:
                canvas.create_image(W/2, y+34, image=cover[1])
            else:
                text(W/2, y+34, "♪", 28)
            y += 72
        text(W/2, y+9, song[:42] or "Open Spotify")
        hits.append((20, y, 280, y+18, lambda: start("spotify:")))
        y += 24
        pos, end = (player[1], player[2]) if player else (0, 0)
        ratio = min(pos / end, 1) if end else 0
        text(32, y+6, clock_time(pos), 8); text(268, y+6, clock_time(end), 8)
        canvas.create_line(58, y+6, 242, y+6, fill=theme()[4], width=4, capstyle="round")
        canvas.create_line(58, y+6, 58 + 184*ratio, y+6, fill="#1db954", width=4, capstyle="round")
        hits.append((58, y-2, 242, y+14, "seek"))
        y += 22
        for x1, label, cmd in ((20, "⏮", 12), (86, "⏯", 14), (152, "⏭", 11)):
            button(x1, y, x1+62, label, lambda c=cmd: media(c))
        button(218, y, 280, "", "volume")
        level = get_volume()
        canvas.create_oval(237, y+2, 261, y+26, outline=theme()[4], width=2)
        if level:
            canvas.create_arc(237, y+2, 261, y+26, start=90, extent=-359.9*level,
                              style="arc", outline="#1db954", width=3)
        text(249, y+14, "🔊", 8)
        y += 34
    if full and on["timer"]:
        left = max(int(timer_end - time.time()), 0) if timer_end else 0
        info = f"{pomodoro or 'Timer'}  {left//60:02}:{left%60:02}"
        text(W/2, y+8, info + (f"   ⏰ {alarm}" if alarm else ""), 11); y += 22
        row(y, [("Pomodoro", lambda: set_timer(25, "Focus")), ("+5 min", lambda: set_timer(
            left / 60 + 5)), ("Stop", lambda: set_timer(0)), ("Alarm", set_alarm)])
        y += 34
    if full and on["notes"]:
        for i, line in enumerate(cfg.get("notes", "").splitlines()[:3]):
            text(W/2, y+8 + i*18, line[:40], 9)
        button(90, y+54, 210, "Notes", edit_notes); y += 88
    if full and on["shortcuts"]:
        items = [(n[:9], lambda p=p: start(p)) for n, p in cfg.get("shortcuts", [])]
        row(y, items or [("Add shortcuts", settings)]); y += 34
    if full and on["monitor"]:
        usage = (f"CPU {psutil.cpu_percent():.0f}%    RAM {psutil.virtual_memory().percent:.0f}%"
                 if psutil else "Run: py -m pip install psutil")
        text(W/2, y+8, usage, 9); y += 22
    if full and on["games"]:
        label = f"🔔 New free games: {len(new_ids)} ▾" if new_ids else f"🎮 Free games: {len(games)} ▾"
        button(65, y, 235, label, show_games, "#ffd54a" if new_ids else None, 8)
    canvas.scale("all", 0, 0, S, S)
    width, height = round(W*S), round(base*S)
    canvas.config(width=width, height=height)
    border, r = theme()[4], 22*S
    if Image:
        frames = backgrounds(width, height)
        canvas.tag_lower(canvas.create_image(0, 0, anchor="nw", image=frames[frame % len(frames)][0], tags="bg"))
    else:
        canvas.tag_lower(rounded(1, 1, width-2, height-2, r, fill=theme()[0], outline=border, width=2))


def animate():
    global frame
    frames = bg_cache.get((round(W*S), height), [])
    if len(frames) > 1:
        frame = (frame + 1) % len(frames)
        canvas.itemconfig("bg", image=frames[frame][0])
    root.after(frames[frame % len(frames)][1] if len(frames) > 1 else 500, animate)


def tick():
    global song, player, weather, prayers, cover, games, alarm
    while not results.empty():
        kind, data = results.get()
        if kind == "media":
            player = data
            if data and data[0] != song:
                song = data[0]
                if on["cover"]:
                    run("cover", lambda n=song: fetch_cover(n))
        if data is None:
            continue
        if kind == "games" and isinstance(data, list):
            games = data
            fresh = {g["id"] for g in games} - set(cfg.get("seen", []))
            if fresh - new_ids:
                root.bell()
            new_ids.clear()
            new_ids.update(fresh)
        elif kind == "weather":
            weather = data
        elif kind == "prayer":
            prayers = data
        elif kind == "cover" and Image:
            image = Image.open(io.BytesIO(data[1])).resize((64, 64))
            cover = (data[0], ImageTk.PhotoImage(image))
    if on["spotify"]:
        if Media:
            run("media", lambda: asyncio.run(session()))
        else:  # keep the last song (and its cover) while paused
            name = next((t for _, t in spotify_windows() if " - " in t), None)
            if name and name != song:
                song = name
                if on["cover"]:
                    run("cover", lambda: fetch_cover(name))
    now = datetime.datetime.now()
    if timer_end and time.time() >= timer_end:
        if pomodoro == "Focus":
            set_timer(5, "Break")
            notify("Focus done! Take a 5 minute break.")
        else:
            set_timer(0)
            notify("Time is up!")
    if alarm == now.strftime("%H:%M"):
        alarm = None
        notify("Alarm!")
    if on["prayer"]:
        soon = (now + datetime.timedelta(minutes=10)).strftime("%H:%M")
        for p in ("Fajr", "Dhuhr", "Asr", "Maghrib", "Isha"):
            if prayers.get(p, "")[:5] == soon and (now.date(), p) not in alerted:
                alerted.add((now.date(), p))
                notify(f"{p} is in 10 minutes")
    if time.time() - last_fetch > 3600:
        fetch_all()
    draw()
    keep_inside()
    to_back()
    root.after(1000, tick)


# ---------- window ----------
def work_area():
    """Screen without the taskbar: left, top, right, bottom."""
    try:
        r = wintypes.RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
        return r.left, r.top, r.right, r.bottom
    except AttributeError:
        return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()


def inside(x, y):
    left, top, right, bottom = work_area()
    return (max(left, min(x, right - round(W*S))), max(top, min(y, bottom - height)))


def place():
    default = [work_area()[2] - round(W*S) - 12, work_area()[1] + 12]  # top right
    x, y = inside(*cfg.get("pos", default))
    root.geometry(f"+{x}+{y}")


def keep_inside():
    x, y = root.winfo_x(), root.winfo_y()
    if (x, y) != inside(x, y):
        root.geometry("+%d+%d" % inside(x, y))


def hwnd():
    return ctypes.windll.user32.GetParent(root.winfo_id())


def to_back():
    try:  # behind every program, without taking focus
        ctypes.windll.user32.SetWindowPos(hwnd(), 1, 0, 0, 0, 0, 0x13)
    except AttributeError:
        pass


def attach_to_desktop():
    try:  # owned by the desktop, so "show desktop" does not hide it
        user32 = ctypes.windll.user32
        user32.FindWindowW.restype = wintypes.HWND
        user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
        user32.SetWindowLongPtrW(hwnd(), -8, user32.FindWindowW("Progman", None))
    except AttributeError:
        pass
    to_back()


# ---------- mouse ----------
def seek(e):
    if Media and player and player[2]:
        ratio = min(max((e.x / S - 58) / 184, 0), 1)
        run("done", lambda: asyncio.run(session("seek", int(ratio * player[2] * 10_000_000))))


def press(e):
    root.dx, root.dy = e.x_root - root.winfo_x(), e.y_root - root.winfo_y()
    root.sx, root.sy, root.scale0 = e.x_root, e.y_root, S
    width = round(W*S)
    if e.x > width - 10 or e.y > height - 10:
        root.action = "resize"
        return
    x, y = e.x / S, e.y / S
    root.action = next((a for x1, y1, x2, y2, a in reversed(hits)
                        if x1 <= x <= x2 and y1 <= y <= y2), None)
    if root.action != show_games:
        close_list()
    if root.action == "seek":
        seek(e)
    elif callable(root.action):
        root.action()
        draw()


def drag(e):
    if root.action == "resize":
        change = max((e.x_root - root.sx) / W, (e.y_root - root.sy) / max(height / S, 1), key=abs)
        cfg["scale"] = min(max(root.scale0 + change, 0.7), 2.5)
        draw()
        keep_inside()
    elif root.action == "volume":
        level = get_volume()
        if level is not None:
            set_volume(level + (root.sy - e.y_root) / 150)
        root.sy = e.y_root
    elif not root.action:
        close_list()
        root.geometry("+%d+%d" % inside(e.x_root - root.dx, e.y_root - root.dy))


def release(e):
    if root.action == "resize":
        save()
    elif not root.action:
        cfg["pos"] = [root.winfo_x(), root.winfo_y()]
        save()
    to_back()


def wheel(e):
    x, y = e.x / S, e.y / S
    over = any(a == "volume" and x1 <= x <= x2 and y1 <= y <= y2 for x1, y1, x2, y2, a in hits)
    level = get_volume() if over else None
    if level is not None:
        set_volume(level + (0.05 if e.delta > 0 else -0.05))


def move(e):
    global mouse
    mouse = (e.x, e.y)
    edge = e.x > round(W*S) - 10 or e.y > height - 10
    canvas.config(cursor="size_nw_se" if edge else "")


def set_hover(value):
    global hover, mouse
    hover = value
    if not value:
        mouse = (-1, -1)
    draw()


def autostart():
    """EXE only: add or remove the widget from Windows startup."""
    if not FROZEN:
        return
    import winreg
    path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
        if cfg.get("autostart", False):
            winreg.SetValueEx(key, "Sakura", 0, winreg.REG_SZ, f'"{APP}"')
        else:
            try:
                winreg.DeleteValue(key, "Sakura")
            except OSError:
                pass


menu = tk.Menu(root, tearoff=0)
menu.add_command(label="Settings", command=settings)
menu.add_command(label="Close", command=root.destroy)
canvas.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))
canvas.bind("<Button-1>", press)
canvas.bind("<B1-Motion>", drag)
canvas.bind("<ButtonRelease-1>", release)
canvas.bind("<MouseWheel>", wheel)
canvas.bind("<Motion>", move)
canvas.bind("<Enter>", lambda e: set_hover(True))
canvas.bind("<Leave>", lambda e: set_hover(False))

autostart()
draw()
place()
root.update_idletasks()
attach_to_desktop()
if vosk and cfg.get("voice"):
    start_mic()
poll_commands()
fetch_all()
tick()
animate()
root.mainloop()
