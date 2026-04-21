import tkinter as tk
import subprocess
import threading
import sys
import os
import time
from datetime import datetime

import matplotlib
matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
import matplotlib.dates as mdates

import firebase_admin
from firebase_admin import credentials, db
from phe import paillier

# ─────────────────────────────────────────────
#   COLORS
# ─────────────────────────────────────────────
BG           = "#0b0e14"
CARD         = "#12151f"
CARD2        = "#181c28"
BORDER       = "#1f2535"
BLUE         = "#4d9fff"
RED          = "#ff4d6d"
GREEN        = "#3ddc84"
ORANGE       = "#ffaa44"
WHITE        = "#eef0f6"
GREY         = "#6b7280"
DIM          = "#2e3447"
BTN_STOP_BG  = "#2a1a1f"
BTN_STOP_FG  = "#ff4d6d"
BTN_START_BG = "#0d2440"
BTN_START_FG = "#4d9fff"

# ─────────────────────────────────────────────
#   APP
# ─────────────────────────────────────────────
class App:
    def __init__(self, root):
        self.root = root
        self.root.title("IoT Health Monitor")
        self.root.geometry("1100x780")
        self.root.configure(bg=BG)
        self.root.resizable(True, True)

        self.server_proc = None
        self.graph_proc  = None

        self.fb_ready    = False
        self.heart_ref   = None
        self.temp_ref    = None
        self.public_key  = None
        self.private_key = None

        self.last_hr_key  = None
        self.last_tmp_key = None
        self.fetching     = False

        # ✅ Plain lists — replaced fully on every fetch
        self.ht = []
        self.hv = []
        self.tt = []
        self.tv = []

        self._build_ui()
        self._try_load_firebase()
        self.root.after(2000, self._poll_graph)

    # ──────────────────────────────────────────
    #   BUILD UI
    # ──────────────────────────────────────────
    def _build_ui(self):
        hdr = tk.Frame(self.root, bg=BG)
        hdr.pack(fill="x", padx=24, pady=(20, 0))

        tk.Label(hdr, text="❤  IoT Health Monitor",
                 bg=BG, fg=WHITE,
                 font=("Courier New", 16, "bold")).pack(side="left")

        self.clock_lbl = tk.Label(hdr, text="", bg=BG, fg=GREY,
                                  font=("Courier New", 11))
        self.clock_lbl.pack(side="right")
        self._tick()

        tk.Frame(self.root, bg=BORDER, height=1).pack(
            fill="x", padx=24, pady=(12, 16))

        main = tk.Frame(self.root, bg=BG)
        main.pack(fill="both", expand=True, padx=24, pady=(0, 12))
        main.columnconfigure(1, weight=1)
        main.rowconfigure(0, weight=1)

        # ── LEFT ──
        left = tk.Frame(main, bg=BG, width=268)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 14))
        left.pack_propagate(False)

        self._build_proc_card(
            left, "Flask Server", "Server.py", BLUE, "⬡",
            self._start_server, self._stop_server,
            "srv_dot", "srv_status")

        tk.Frame(left, bg=BORDER, height=1).pack(fill="x", pady=10)

        self._build_proc_card(
            left, "Live Graph", "compute_live.py", RED, "◈",
            self._start_graph, self._stop_graph,
            "grp_dot", "grp_status")

        tk.Frame(left, bg=BORDER, height=1).pack(fill="x", pady=10)

        stop_all = tk.Label(left, text="■  STOP ALL",
                            bg=BTN_STOP_BG, fg=BTN_STOP_FG,
                            font=("Courier New", 9, "bold"),
                            cursor="hand2", pady=7)
        stop_all.pack(fill="x")
        stop_all.bind("<Button-1>", lambda e: self._stop_all())
        stop_all.bind("<Enter>",    lambda e: stop_all.config(bg=BTN_STOP_FG, fg=BG))
        stop_all.bind("<Leave>",    lambda e: stop_all.config(bg=BTN_STOP_BG, fg=BTN_STOP_FG))

        tk.Frame(left, bg=BORDER, height=1).pack(fill="x", pady=10)

        tk.Label(left, text="CONSOLE", bg=BG, fg=DIM,
                 font=("Courier New", 8, "bold")).pack(anchor="w")

        log_wrap = tk.Frame(left, bg=BORDER, padx=1, pady=1)
        log_wrap.pack(fill="both", expand=True, pady=(6, 0))
        log_inner = tk.Frame(log_wrap, bg=CARD)
        log_inner.pack(fill="both", expand=True)

        self.console = tk.Text(log_inner, bg=CARD, fg=WHITE,
                               font=("Courier New", 8),
                               bd=0, relief="flat", padx=8, pady=6,
                               wrap="word", state="disabled")
        self.console.pack(side="left", fill="both", expand=True)
        self._max_console_lines = 200

        sb = tk.Scrollbar(log_inner, command=self.console.yview,
                          bg=CARD, troughcolor=CARD)
        sb.pack(side="right", fill="y")
        self.console.config(yscrollcommand=sb.set)

        self.console.tag_config("srv", foreground=BLUE)
        self.console.tag_config("grp", foreground=RED)
        self.console.tag_config("sys", foreground=GREEN)
        self.console.tag_config("err", foreground="#ff6b6b")
        self.console.tag_config("dim", foreground=GREY)

        clr = tk.Label(left, text="clear console", bg=BG, fg=GREY,
                       font=("Courier New", 8), cursor="hand2")
        clr.pack(anchor="e", pady=(4, 0))
        clr.bind("<Button-1>", lambda e: self._clear_console())

        # ── RIGHT ──
        right_wrap = tk.Frame(main, bg=BORDER, padx=1, pady=1)
        right_wrap.grid(row=0, column=1, sticky="nsew")
        right = tk.Frame(right_wrap, bg=CARD2)
        right.pack(fill="both", expand=True)

        gh = tk.Frame(right, bg=CARD2)
        gh.pack(fill="x", padx=16, pady=(14, 0))
        tk.Label(gh, text="LIVE DATA", bg=CARD2, fg=DIM,
                 font=("Courier New", 8, "bold")).pack(side="left")
        self.fb_lbl = tk.Label(gh, text="● connecting...",
                               bg=CARD2, fg=GREY, font=("Courier New", 8))
        self.fb_lbl.pack(side="right")

        badges = tk.Frame(right, bg=CARD2)
        badges.pack(fill="x", padx=16, pady=(10, 6))

        hr_b = tk.Frame(badges, bg=CARD, padx=14, pady=10)
        hr_b.pack(side="left", padx=(0, 10))
        tk.Label(hr_b, text="❤  HEART RATE", bg=CARD, fg=RED,
                 font=("Courier New", 8, "bold")).pack(anchor="w")
        self.hr_lbl = tk.Label(hr_b, text="-- BPM", bg=CARD, fg=WHITE,
                               font=("Courier New", 22, "bold"))
        self.hr_lbl.pack(anchor="w")

        tmp_b = tk.Frame(badges, bg=CARD, padx=14, pady=10)
        tmp_b.pack(side="left")
        tk.Label(tmp_b, text="🌡  TEMPERATURE", bg=CARD, fg=ORANGE,
                 font=("Courier New", 8, "bold")).pack(anchor="w")
        self.tmp_lbl = tk.Label(tmp_b, text="-- °C", bg=CARD, fg=WHITE,
                                font=("Courier New", 22, "bold"))
        self.tmp_lbl.pack(anchor="w")

        self.fig = Figure(figsize=(6, 4), dpi=90,
                          facecolor=CARD2, tight_layout=False)
        self.fig.subplots_adjust(left=0.1, right=0.97,
                                 top=0.95, bottom=0.15, hspace=0.45)

        self.ax_hr  = self.fig.add_subplot(2, 1, 1)
        self.ax_tmp = self.fig.add_subplot(2, 1, 2)

        # ✅ Dynamic y-axis — auto scales to actual data
        self._style_ax(self.ax_hr,  "BPM", RED,    40,  180)
        self._style_ax(self.ax_tmp, "°C",  ORANGE, 30,  42)

        self.line_hr,  = self.ax_hr.plot([],  [], color=RED,    lw=1.8,
                                          solid_capstyle='round')
        self.line_tmp, = self.ax_tmp.plot([], [], color=ORANGE, lw=1.8,
                                           solid_capstyle='round')

        # Dot markers for latest value
        self.dot_hr,  = self.ax_hr.plot([],  [], 'o', color=RED,    ms=5)
        self.dot_tmp, = self.ax_tmp.plot([], [], 'o', color=ORANGE, ms=5)

        self.canvas = FigureCanvasTkAgg(self.fig, master=right)
        self.canvas.get_tk_widget().configure(bg=CARD2, highlightthickness=0)
        self.canvas.get_tk_widget().pack(fill="both", expand=True,
                                          padx=8, pady=(0, 10))

        bot = tk.Frame(self.root, bg=BG)
        bot.pack(fill="x", padx=24, pady=(0, 10))
        self.sys_lbl = tk.Label(bot, text="● All stopped",
                                bg=BG, fg=GREY, font=("Courier New", 9))
        self.sys_lbl.pack(side="left")

        self._log("GUI ready", "sys")

    # ──────────────────────────────────────────
    #   PROCESS CARD
    # ──────────────────────────────────────────
    def _build_proc_card(self, parent, title, subtitle, accent, icon,
                         start_fn, stop_fn, dot_attr, status_attr):
        card = tk.Frame(parent, bg=CARD, padx=14, pady=12)
        card.pack(fill="x")

        top = tk.Frame(card, bg=CARD)
        top.pack(fill="x")

        tk.Label(top, text=icon, bg=CARD, fg=accent,
                 font=("Courier New", 17)).pack(side="left", padx=(0, 8))

        info = tk.Frame(top, bg=CARD)
        info.pack(side="left")
        tk.Label(info, text=title, bg=CARD, fg=WHITE,
                 font=("Courier New", 11, "bold")).pack(anchor="w")
        tk.Label(info, text=subtitle, bg=CARD, fg=GREY,
                 font=("Courier New", 8)).pack(anchor="w")

        dot = tk.Label(top, text="●", bg=CARD, fg=DIM,
                       font=("Courier New", 13))
        dot.pack(side="right")
        setattr(self, dot_attr, dot)

        status = tk.Label(card, text="STOPPED", bg=CARD, fg=GREY,
                          font=("Courier New", 8))
        status.pack(anchor="w", pady=(6, 8))
        setattr(self, status_attr, status)

        row = tk.Frame(card, bg=CARD)
        row.pack(fill="x")
        row.columnconfigure(0, weight=1)
        row.columnconfigure(1, weight=1)

        start = tk.Label(row, text="▶  START",
                         bg=BTN_START_BG, fg=BTN_START_FG,
                         font=("Courier New", 9, "bold"),
                         cursor="hand2", pady=7)
        start.grid(row=0, column=0, sticky="ew", padx=(0, 3))
        start.bind("<Button-1>", lambda e: start_fn())
        start.bind("<Enter>",    lambda e: start.config(bg=BTN_START_FG, fg=BG))
        start.bind("<Leave>",    lambda e: start.config(bg=BTN_START_BG, fg=BTN_START_FG))

        stop = tk.Label(row, text="■  STOP",
                        bg=BTN_STOP_BG, fg=BTN_STOP_FG,
                        font=("Courier New", 9, "bold"),
                        cursor="hand2", pady=7)
        stop.grid(row=0, column=1, sticky="ew", padx=(3, 0))
        stop.bind("<Button-1>", lambda e: stop_fn())
        stop.bind("<Enter>",    lambda e: stop.config(bg=BTN_STOP_FG, fg=BG))
        stop.bind("<Leave>",    lambda e: stop.config(bg=BTN_STOP_BG, fg=BTN_STOP_FG))

    # ──────────────────────────────────────────
    #   GRAPH STYLE
    # ──────────────────────────────────────────
    def _style_ax(self, ax, ylabel, color, ymin, ymax):
        ax.set_facecolor(CARD2)
        ax.set_ylabel(ylabel, color=color, fontsize=8, fontfamily="monospace")
        ax.set_ylim(ymin, ymax)
        ax.tick_params(colors=GREY, labelsize=7)
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%H:%M:%S'))
        ax.xaxis.set_tick_params(rotation=20)
        for spine in ax.spines.values():
            spine.set_color(BORDER)
        ax.grid(True, color=BORDER, linewidth=0.5, alpha=0.8)

    # ──────────────────────────────────────────
    #   CLOCK
    # ──────────────────────────────────────────
    def _tick(self):
        self.clock_lbl.config(text=time.strftime("%H:%M:%S"))
        self.root.after(1000, self._tick)

    # ──────────────────────────────────────────
    #   CONSOLE
    # ──────────────────────────────────────────
    def _log(self, msg, tag="dim"):
        def _do():
            self.console.config(state="normal")
            line_count = int(self.console.index("end-1c").split(".")[0])
            if line_count > self._max_console_lines:
                self.console.delete("1.0",
                    f"{line_count - self._max_console_lines}.0")
            ts = time.strftime("%H:%M:%S")
            self.console.insert("end", f"[{ts}] ", "dim")
            self.console.insert("end", msg + "\n", tag)
            self.console.see("end")
            self.console.config(state="disabled")
        self.root.after(0, _do)

    def _clear_console(self):
        self.console.config(state="normal")
        self.console.delete("1.0", "end")
        self.console.config(state="disabled")

    # ──────────────────────────────────────────
    #   STATUS
    # ──────────────────────────────────────────
    def _set_proc_status(self, which, running):
        if which == "server":
            dot, lbl, accent = self.srv_dot, self.srv_status, BLUE
        else:
            dot, lbl, accent = self.grp_dot, self.grp_status, RED
        if running:
            dot.config(fg=accent)
            lbl.config(text="RUNNING", fg=accent)
        else:
            dot.config(fg=DIM)
            lbl.config(text="STOPPED", fg=GREY)
        self._update_sys()

    def _update_sys(self):
        s = self.server_proc is not None and self.server_proc.poll() is None
        g = self.graph_proc  is not None and self.graph_proc.poll()  is None
        if s and g:
            self.sys_lbl.config(text="● Server + Graph running", fg=GREEN)
        elif s:
            self.sys_lbl.config(text="● Server running",         fg=BLUE)
        elif g:
            self.sys_lbl.config(text="● Graph running",          fg=RED)
        else:
            self.sys_lbl.config(text="● All stopped",            fg=GREY)

    # ──────────────────────────────────────────
    #   SUBPROCESS STREAM
    # ──────────────────────────────────────────
    def _stream(self, proc, tag, name):
        try:
            for line in iter(proc.stdout.readline, ''):
                if line:
                    self._log(f"[{name}] {line.rstrip()}", tag)
                if proc.poll() is not None:
                    break
        except Exception:
            pass
        self._log(f"{name} process ended", "dim")
        self._set_proc_status("server" if tag == "srv" else "graph", False)

    def _script(self, name):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), name)

    # ──────────────────────────────────────────
    #   SERVER
    # ──────────────────────────────────────────
    def _start_server(self):
        if self.server_proc and self.server_proc.poll() is None:
            self._log("Server already running", "dim"); return
        path = self._script("Server.py")
        if not os.path.exists(path):
            self._log("❌ Server.py not found", "err"); return
        try:
            self.server_proc = subprocess.Popen(
                [sys.executable, path],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, cwd=os.path.dirname(path))
            self._set_proc_status("server", True)
            self._log("✅ Server started", "srv")
            threading.Thread(target=self._stream,
                             args=(self.server_proc, "srv", "Server"),
                             daemon=True).start()
        except Exception as e:
            self._log(f"❌ {e}", "err")

    def _stop_server(self):
        if self.server_proc and self.server_proc.poll() is None:
            self.server_proc.terminate()
            self.server_proc = None
            self._set_proc_status("server", False)
            self._log("■ Server stopped", "dim")
        else:
            self._log("Server not running", "dim")

    # ──────────────────────────────────────────
    #   GRAPH PROCESS
    # ──────────────────────────────────────────
    def _start_graph(self):
        if self.graph_proc and self.graph_proc.poll() is None:
            self._log("Graph process already running", "dim"); return
        path = self._script("compute_live.py")
        if not os.path.exists(path):
            self._log("❌ compute_live.py not found", "err"); return
        try:
            self.graph_proc = subprocess.Popen(
                [sys.executable, path],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, cwd=os.path.dirname(path))
            self._set_proc_status("graph", True)
            self._log("✅ Graph process started", "grp")
            threading.Thread(target=self._stream,
                             args=(self.graph_proc, "grp", "Graph"),
                             daemon=True).start()
        except Exception as e:
            self._log(f"❌ {e}", "err")

    def _stop_graph(self):
        if self.graph_proc and self.graph_proc.poll() is None:
            self.graph_proc.terminate()
            self.graph_proc = None
            self._set_proc_status("graph", False)
            self._log("■ Graph process stopped", "dim")
        else:
            self._log("Graph not running", "dim")

    def _stop_all(self):
        self._stop_server()
        self._stop_graph()

    # ──────────────────────────────────────────
    #   FIREBASE
    # ──────────────────────────────────────────
    def _try_load_firebase(self):
        def _load():
            try:
                key_path = self._script("firebase_key.json")
                pub_path = self._script("public_key.txt")
                prv_path = self._script("private_key.txt")

                if not os.path.exists(key_path):
                    self.root.after(0, lambda: self.fb_lbl.config(
                        text="● firebase_key.json missing", fg=RED))
                    self._log("❌ firebase_key.json not found", "err"); return

                if not (os.path.exists(pub_path) and os.path.exists(prv_path)):
                    self.root.after(0, lambda: self.fb_lbl.config(
                        text="● key files missing", fg=RED))
                    self._log("❌ key files not found", "err"); return

                if not firebase_admin._apps:
                    cred = credentials.Certificate(key_path)
                    firebase_admin.initialize_app(cred, {
                        'databaseURL': 'https://iot-health-monitor-d46a1-default-rtdb.asia-southeast1.firebasedatabase.app'
                    })

                self.heart_ref = db.reference("heart_data")
                self.temp_ref  = db.reference("temp_data")

                with open(pub_path) as f:
                    n = int(f.read().strip())
                self.public_key = paillier.PaillierPublicKey(n=n)

                with open(prv_path) as f:
                    p, q = map(int, f.read().strip().split(","))
                self.private_key = paillier.PaillierPrivateKey(
                    self.public_key, p, q)

                self.fb_ready = True
                self.root.after(0, lambda: self.fb_lbl.config(
                    text="● Firebase: connected", fg=GREEN))
                self._log("✅ Firebase + keys loaded", "sys")

            except Exception as e:
                self._log(f"❌ Firebase init failed: {e}", "err")
                self.root.after(0, lambda: self.fb_lbl.config(
                    text="● Firebase: error", fg=RED))

        threading.Thread(target=_load, daemon=True).start()

    # ──────────────────────────────────────────
    #   GRAPH POLLING
    # ──────────────────────────────────────────
    def _poll_graph(self):
        if self.fb_ready and not self.fetching:
            self.fetching = True
            threading.Thread(target=self._fetch_and_draw,
                             daemon=True).start()
        self.root.after(10000, self._poll_graph)

    def _fetch_and_draw(self):
        try:
            new_ht, new_hv = [], []
            new_tt, new_tv = [], []

            # ── Heart rate ──
            hr_data = self.heart_ref.order_by_key().limit_to_last(30).get()
            if hr_data:
                items    = list(hr_data.items())
                last_key = items[-1][0]
                if last_key != self.last_hr_key:
                    for _, item in items:
                        try:
                            enc = paillier.EncryptedNumber(
                                self.public_key,
                                int(item['heartRate']),
                                int(item['heartExp']))
                            val = self.private_key.decrypt(enc) / 100
                            ts  = item.get('timestamp', 0)
                            new_ht.append(datetime.fromtimestamp(ts)
                                          if ts > 1000 else datetime.now())
                            new_hv.append(val)
                        except Exception:
                            continue
                    self.last_hr_key = last_key

            # ── Temperature ──
            tmp_data = self.temp_ref.order_by_key().limit_to_last(30).get()
            if tmp_data:
                items    = list(tmp_data.items())
                last_key = items[-1][0]
                if last_key != self.last_tmp_key:
                    for _, item in items:
                        try:
                            enc = paillier.EncryptedNumber(
                                self.public_key,
                                int(item['temperature']),
                                int(item['tempExp']))
                            val = self.private_key.decrypt(enc) / 100
                            ts  = item.get('timestamp', 0)
                            new_tt.append(datetime.fromtimestamp(ts)
                                          if ts > 1000 else datetime.now())
                            new_tv.append(val)
                        except Exception:
                            continue
                    self.last_tmp_key = last_key

            if new_ht or new_tt:
                self.root.after(0, lambda: self._update_graph(
                    new_ht, new_hv, new_tt, new_tv))

        except Exception as e:
            self._log(f"Fetch error: {e}", "err")
        finally:
            self.fetching = False

    def _update_graph(self, ht, hv, tt, tv):
        try:
            changed = False

            if ht and hv:
                # ✅ REPLACE data, don't extend
                self.ht = ht
                self.hv = hv
                self.line_hr.set_data(self.ht, self.hv)
                self.dot_hr.set_data([self.ht[-1]], [self.hv[-1]])

                # ✅ Dynamic y-axis with padding around actual data
                mn, mx = min(self.hv), max(self.hv)
                pad = max((mx - mn) * 0.3, 5)
                self.ax_hr.set_ylim(max(40, mn - pad), min(180, mx + pad))

                self.ax_hr.relim()
                self.ax_hr.autoscale_view(scaley=False)
                self.hr_lbl.config(text=f"{self.hv[-1]:.0f} BPM")
                changed = True

            if tt and tv:
                # ✅ REPLACE data, don't extend
                self.tt = tt
                self.tv = tv
                self.line_tmp.set_data(self.tt, self.tv)
                self.dot_tmp.set_data([self.tt[-1]], [self.tv[-1]])

                # ✅ Dynamic y-axis with padding around actual data
                mn, mx = min(self.tv), max(self.tv)
                pad = max((mx - mn) * 0.3, 0.5)
                self.ax_tmp.set_ylim(max(30, mn - pad), min(42, mx + pad))

                self.ax_tmp.relim()
                self.ax_tmp.autoscale_view(scaley=False)
                self.tmp_lbl.config(text=f"{self.tv[-1]:.1f} °C")
                changed = True

            if changed:
                self.canvas.draw_idle()

        except Exception as e:
            self._log(f"Draw error: {e}", "err")

    # ──────────────────────────────────────────
    #   CLOSE
    # ──────────────────────────────────────────
    def on_close(self):
        self._stop_all()
        self.root.destroy()


# ─────────────────────────────────────────────
#   ENTRY
# ─────────────────────────────────────────────
if __name__ == "__main__":
    root = tk.Tk()
    app  = App(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()