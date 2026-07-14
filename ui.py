# ui.py - the Tkinter desktop UI: main status window + first-run setup wizard.
"""All on-screen UI lives here. No web server, no browser - native ttk widgets only.

Two surfaces:
  * MainWindow  - the status dashboard (banner, flight table, Check Now / Log Oil
                  Change / Settings / Quit-to-tray).
  * SetupWizard - a 4-step modal collecting data source, aircraft+oil, notifications,
                  and schedule, then writing settings + secrets and registering the task.

Long actions (ForeFlight login, sending email) run on a worker thread so the window
never freezes; results are marshalled back to the Tk thread via window.after().
"""
from __future__ import annotations

import json
import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser

import config
import engine
import oil
import scheduler

# Status-banner colors per tier.
TIER_COLOR = {"OK": "#1b7f3b", "DUE_SOON": "#b8860b", "DUE": "#c2570a", "OVERDUE": "#b00020"}
TIER_TEXT = {"OK": "OK", "DUE_SOON": "DUE SOON", "DUE": "DUE", "OVERDUE": "OVERDUE"}


def launch(force_setup: bool = False) -> int:
    """Open the app. Shows the setup wizard first if unconfigured (or forced)."""
    root = tk.Tk()
    root.title("OilWatch")
    try:
        root.iconbitmap(os.path.join(os.path.dirname(__file__), "assets", "oilwatch.ico"))
    except Exception:
        pass  # icon optional in dev

    settings = config.load_settings()
    if force_setup or not settings.get("configured"):
        SetupWizard(root, settings, on_done=lambda s: MainWindow(root, s))
    else:
        MainWindow(root, settings)
    root.mainloop()
    return 0


class MainWindow:
    """The status dashboard shown once the app is configured."""

    def __init__(self, root: tk.Tk, settings: dict):
        self.root = root
        self.settings = settings
        for w in root.winfo_children():
            w.destroy()
        root.geometry("640x560")
        root.minsize(560, 480)

        tail = settings.get("tail", "?")
        root.title(f"OilWatch - {tail}")

        # Status banner.
        self.banner = tk.Label(root, text="Checking...", font=("Segoe UI", 16, "bold"),
                               fg="white", bg="#444", pady=16)
        self.banner.pack(fill="x")

        self.subline = ttk.Label(root, text="", font=("Segoe UI", 9))
        self.subline.pack(pady=(6, 2))

        # Flight table.
        cols = ("date", "from", "to", "hours")
        self.tree = ttk.Treeview(root, columns=cols, show="headings", height=14)
        for c, w in zip(cols, (110, 90, 90, 80)):
            self.tree.heading(c, text=c.capitalize())
            self.tree.column(c, width=w, anchor="center")
        self.tree.pack(fill="both", expand=True, padx=12, pady=8)

        # Buttons.
        bar = ttk.Frame(root)
        bar.pack(fill="x", padx=12, pady=10)
        ttk.Button(bar, text="Check Now", command=self.check_now).pack(side="left")
        ttk.Button(bar, text="Log Oil Change...", command=self.log_oil_change).pack(side="left", padx=6)
        ttk.Button(bar, text="Settings...", command=self.open_settings).pack(side="left", padx=6)
        ttk.Button(bar, text="Quit", command=self.root.destroy).pack(side="right")

        self._show_cached()
        self.check_now()  # refresh on open

    def _show_cached(self):
        """Paint the last saved result immediately so the window isn't blank."""
        path = os.path.join(config.APP_DIR, "last_result.json")
        try:
            with open(path, encoding="utf-8") as fh:
                self._render(json.load(fh))
        except Exception:
            pass

    def check_now(self):
        self.banner.config(text="Checking ForeFlight...", bg="#444")
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self):
        # send=False: the GUI just displays; scheduled --run is what notifies.
        result = engine.check_oil(self.settings, send=False, verbose=False)
        self.root.after(0, lambda: self._render(result))

    def _render(self, result: dict):
        if not result.get("ok"):
            self.banner.config(text="Could not check", bg=TIER_COLOR["OVERDUE"])
            self.subline.config(text=result.get("error", "Unknown error"))
            return
        tier = result["tier"]
        self.banner.config(
            text=f"{TIER_TEXT.get(tier, tier)}  -  {result['hours_since']:.1f} h since oil, "
                 f"{result['remaining']:.1f} h to {result['interval']:.0f} h",
            bg=TIER_COLOR.get(tier, "#444"))
        self.subline.config(
            text=f"Last oil change: {self.settings.get('oil_date','?')}   |   "
                 f"Checked: {result['ran_at']}   |   Source: {result['source_label']}")
        self.tree.delete(*self.tree.get_children())
        for f in result["flights"]:
            self.tree.insert("", "end", values=(f["date"], f["from"], f["to"], f"{f['hours']:.1f}"))
        self.tree.insert("", "end", values=("TOTAL", "", "", f"{result['hours_since']:.1f}"))

    def log_oil_change(self):
        d = _ask_date(self.root, "New oil-change date (YYYY-MM-DD):",
                      self.settings.get("oil_date", ""))
        if d:
            self.settings["oil_date"] = d
            config.save_settings(self.settings)
            self.check_now()

    def open_settings(self):
        SetupWizard(self.root, self.settings,
                    on_done=lambda s: MainWindow(self.root, s))


class SetupWizard:
    """Modal 4-step wizard. Writes settings + secrets and registers the task on finish."""

    def __init__(self, root, settings: dict, on_done):
        self.root = root
        self.s = dict(settings)
        self.on_done = on_done
        for w in root.winfo_children():
            w.destroy()
        root.geometry("640x600")
        root.title("OilWatch Setup")

        self.frame = ttk.Frame(root, padding=18)
        self.frame.pack(fill="both", expand=True)
        self.step = 0
        self._render_step()

    def _clear(self):
        for w in self.frame.winfo_children():
            w.destroy()

    def _render_step(self):
        self._clear()
        [self._step_source, self._step_aircraft, self._step_notify, self._step_schedule][self.step]()

    # --- Step 1: data source ---
    def _step_source(self):
        ttk.Label(self.frame, text="Step 1 of 4 - Where should OilWatch get your logbook?",
                  font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(0, 12))
        self.var_source = tk.StringVar(value=self.s.get("source", "foreflight"))
        ttk.Radiobutton(self.frame, text="Log into ForeFlight for me (recommended)",
                        variable=self.var_source, value="foreflight").pack(anchor="w")
        box = ttk.Frame(self.frame, padding=(24, 4))
        box.pack(fill="x")
        ttk.Label(box, text="ForeFlight username (email):").grid(row=0, column=0, sticky="w")
        self.var_ffuser = tk.StringVar(value=self.s.get("foreflight_user", ""))
        ttk.Entry(box, textvariable=self.var_ffuser, width=36).grid(row=0, column=1, padx=6, pady=3)
        ttk.Label(box, text="ForeFlight password:").grid(row=1, column=0, sticky="w")
        self.var_ffpass = tk.StringVar(value=config.get_foreflight_password())
        ttk.Entry(box, textvariable=self.var_ffpass, width=36, show="*").grid(row=1, column=1, padx=6, pady=3)
        ttk.Label(box, foreground="#666", wraplength=520,
                  text="Read-only. Stored only on this PC in Windows Credential Manager, used to "
                       "export your logbook. OilWatch never files, pays, or changes anything.").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(2, 8))

        ttk.Radiobutton(self.frame, text="I'll provide my logbook CSV (no password)",
                        variable=self.var_source, value="csv").pack(anchor="w")
        box2 = ttk.Frame(self.frame, padding=(24, 4))
        box2.pack(fill="x")
        self.var_csv = tk.StringVar(value=self.s.get("csv_path", ""))
        ttk.Entry(box2, textvariable=self.var_csv, width=44).grid(row=0, column=0, padx=(0, 6))
        ttk.Button(box2, text="Browse...", command=self._pick_csv).grid(row=0, column=1)
        ttk.Label(box2, foreground="#666", wraplength=520,
                  text="Export from ForeFlight: Logbook -> Export -> Export (CSV).").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(2, 0))

        self._nav(back=False)

    def _pick_csv(self):
        p = filedialog.askopenfilename(title="Select your ForeFlight logbook CSV",
                                       filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if p:
            self.var_csv.set(p)

    # --- Step 2: aircraft + oil ---
    def _step_aircraft(self):
        ttk.Label(self.frame, text="Step 2 of 4 - Aircraft & oil change",
                  font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(0, 12))
        grid = ttk.Frame(self.frame)
        grid.pack(fill="x")
        ttk.Label(grid, text="Aircraft tail (e.g. N2552X):").grid(row=0, column=0, sticky="w", pady=4)
        self.var_tail = tk.StringVar(value=self.s.get("tail", ""))
        self.tail_combo = ttk.Combobox(grid, textvariable=self.var_tail, width=20,
                                       values=self._detect_tails())
        self.tail_combo.grid(row=0, column=1, sticky="w", padx=6)
        ttk.Label(grid, text="Last oil-change date (YYYY-MM-DD):").grid(row=1, column=0, sticky="w", pady=4)
        self.var_oildate = tk.StringVar(value=self.s.get("oil_date", ""))
        ttk.Entry(grid, textvariable=self.var_oildate, width=22).grid(row=1, column=1, sticky="w", padx=6)
        ttk.Label(grid, text="Oil-change interval (hours):").grid(row=2, column=0, sticky="w", pady=4)
        self.var_interval = tk.StringVar(value=str(self.s.get("interval_hours", 50.0)))
        ttk.Spinbox(grid, from_=10, to=200, increment=5, textvariable=self.var_interval,
                    width=8).grid(row=2, column=1, sticky="w", padx=6)
        self._nav()

    def _detect_tails(self):
        """Best-effort: read the chosen CSV (if any) and offer the tails found in it."""
        try:
            path = self.var_csv.get() if hasattr(self, "var_csv") else self.s.get("csv_path", "")
            if path and os.path.exists(path):
                import parser as ff_parser
                with open(path, "rb") as fh:
                    data = fh.read()
                seen = []
                for fl in ff_parser.parse_flights(data):
                    if fl.aircraft_id and fl.aircraft_id not in seen:
                        seen.append(fl.aircraft_id)
                return seen
        except Exception:
            pass
        return []

    # --- Step 3: notifications ---
    def _step_notify(self):
        ttk.Label(self.frame, text="Step 3 of 4 - How should we tell you?",
                  font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(0, 12))
        self.var_desktop = tk.BooleanVar(value=self.s.get("notify_desktop", True))
        ttk.Checkbutton(self.frame, text="Windows desktop notification (no setup)",
                        variable=self.var_desktop).pack(anchor="w")
        self.var_email = tk.BooleanVar(value=self.s.get("notify_email", False))
        ttk.Checkbutton(self.frame, text="Email me", variable=self.var_email).pack(anchor="w", pady=(8, 0))

        box = ttk.Frame(self.frame, padding=(24, 4))
        box.pack(fill="x")
        ttk.Label(box, text="Provider:").grid(row=0, column=0, sticky="w")
        self.var_provider = tk.StringVar(value="Gmail")
        prov = ttk.Combobox(box, textvariable=self.var_provider, width=18,
                            values=list(config.EMAIL_PROVIDERS.keys()), state="readonly")
        prov.grid(row=0, column=1, sticky="w", padx=6)
        prov.bind("<<ComboboxSelected>>", self._apply_provider)
        ttk.Label(box, text="Your email:").grid(row=1, column=0, sticky="w")
        self.var_emailto = tk.StringVar(value=self.s.get("email_to", ""))
        ttk.Entry(box, textvariable=self.var_emailto, width=34).grid(row=1, column=1, sticky="w", padx=6, pady=3)
        ttk.Label(box, text="App password:").grid(row=2, column=0, sticky="w")
        self.var_smtppass = tk.StringVar(value=config.get_smtp_password())
        ttk.Entry(box, textvariable=self.var_smtppass, width=34, show="*").grid(row=2, column=1, sticky="w", padx=6)
        link = ttk.Label(box, text="How to get an app password", foreground="#0a5", cursor="hand2")
        link.grid(row=3, column=1, sticky="w", pady=(2, 6))
        link.bind("<Button-1>", lambda e: self._open_provider_help())
        ttk.Button(box, text="Send test email", command=self._send_test).grid(row=4, column=1, sticky="w")
        self.test_status = ttk.Label(box, text="", foreground="#666")
        self.test_status.grid(row=5, column=0, columnspan=2, sticky="w", pady=4)
        self._nav()

    def _apply_provider(self, _evt=None):
        p = config.EMAIL_PROVIDERS.get(self.var_provider.get(), {})
        self.s["smtp_host"] = p.get("smtp_host", "")
        self.s["smtp_port"] = p.get("smtp_port", 587)

    def _open_provider_help(self):
        url = config.EMAIL_PROVIDERS.get(self.var_provider.get(), {}).get("help", "")
        if url:
            webbrowser.open(url)

    def _send_test(self):
        self._commit_email_fields()
        self.test_status.config(text="Sending...")
        def work():
            import oil as _oil
            cfg = engine._build_config(self.s)
            # a minimal status object for the test email body
            st = _oil.assess(0.0, 0, cfg)
            ok = engine._send_email(st, [], cfg, None, self.s)
            self.root.after(0, lambda: self.test_status.config(
                text="Test email sent." if ok else "Failed - check address/app password.",
                foreground="#1b7f3b" if ok else "#b00020"))
        self._commit_secrets()
        threading.Thread(target=work, daemon=True).start()

    def _commit_email_fields(self):
        self.s["email_to"] = self.var_emailto.get().strip()
        self.s["smtp_user"] = self.var_emailto.get().strip()
        self._apply_provider()

    # --- Step 4: schedule ---
    def _step_schedule(self):
        ttk.Label(self.frame, text="Step 4 of 4 - When should OilWatch check?",
                  font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(0, 12))
        self.var_kind = tk.StringVar(value=self.s.get("schedule_kind", "weekly"))
        wk = ttk.Frame(self.frame); wk.pack(fill="x")
        ttk.Radiobutton(wk, text="Weekly on", variable=self.var_kind, value="weekly").pack(side="left")
        self.var_day = tk.StringVar(value=self.s.get("schedule_day", "MON"))
        ttk.Combobox(wk, textvariable=self.var_day, width=6, state="readonly",
                     values=["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]).pack(side="left", padx=6)
        nd = ttk.Frame(self.frame); nd.pack(fill="x", pady=4)
        ttk.Radiobutton(nd, text="Every", variable=self.var_kind, value="every_n_days").pack(side="left")
        self.var_n = tk.StringVar(value=str(self.s.get("schedule_every_days", 7)))
        ttk.Spinbox(nd, from_=1, to=60, textvariable=self.var_n, width=5).pack(side="left", padx=6)
        ttk.Label(nd, text="days").pack(side="left")
        tm = ttk.Frame(self.frame); tm.pack(fill="x", pady=8)
        ttk.Label(tm, text="At time (HH:MM, 24h):").pack(side="left")
        self.var_time = tk.StringVar(value=self.s.get("schedule_time", "07:00"))
        ttk.Entry(tm, textvariable=self.var_time, width=8).pack(side="left", padx=6)
        self.var_startup = tk.BooleanVar(value=self.s.get("start_at_login", False))
        ttk.Checkbutton(self.frame, text="Start OilWatch in the tray when I log in",
                        variable=self.var_startup).pack(anchor="w", pady=8)
        self._nav(finish=True)

    # --- navigation + commit ---
    def _nav(self, back=True, finish=False):
        bar = ttk.Frame(self.frame)
        bar.pack(side="bottom", fill="x", pady=12)
        if back and self.step > 0:
            ttk.Button(bar, text="< Back", command=self._back).pack(side="left")
        label = "Finish" if finish else "Next >"
        ttk.Button(bar, text=label, command=self._next).pack(side="right")

    def _back(self):
        self._collect()
        self.step -= 1
        self._render_step()

    def _next(self):
        if not self._collect():
            return
        if self.step < 3:
            self.step += 1
            self._render_step()
        else:
            self._finish()

    def _collect(self) -> bool:
        """Pull the current step's widgets into self.s. Returns False on validation error."""
        if self.step == 0:
            self.s["source"] = self.var_source.get()
            self.s["foreflight_user"] = self.var_ffuser.get().strip()
            self.s["csv_path"] = self.var_csv.get().strip()
            if self.s["source"] == "foreflight" and not (self.s["foreflight_user"] and self.var_ffpass.get()):
                messagebox.showwarning("OilWatch", "Enter your ForeFlight username and password.")
                return False
            if self.s["source"] == "csv" and not self.s["csv_path"]:
                messagebox.showwarning("OilWatch", "Choose your logbook CSV file.")
                return False
        elif self.step == 1:
            self.s["tail"] = self.var_tail.get().strip()
            self.s["oil_date"] = self.var_oildate.get().strip()
            try:
                self.s["interval_hours"] = float(self.var_interval.get())
                from datetime import date
                date.fromisoformat(self.s["oil_date"])
            except ValueError:
                messagebox.showwarning("OilWatch", "Enter a valid tail, date (YYYY-MM-DD), and interval.")
                return False
            if not self.s["tail"]:
                messagebox.showwarning("OilWatch", "Enter the aircraft tail.")
                return False
        elif self.step == 2:
            self.s["notify_desktop"] = self.var_desktop.get()
            self.s["notify_email"] = self.var_email.get()
            self._commit_email_fields()
        elif self.step == 3:
            self.s["schedule_kind"] = self.var_kind.get()
            self.s["schedule_day"] = self.var_day.get()
            self.s["schedule_every_days"] = int(self.var_n.get() or 7)
            self.s["schedule_time"] = self.var_time.get().strip()
            self.s["start_at_login"] = self.var_startup.get()
        return True

    def _commit_secrets(self):
        """Write secrets to keyring (only if the user entered them)."""
        if hasattr(self, "var_ffpass") and self.var_ffpass.get():
            config.set_foreflight_password(self.var_ffpass.get())
        if hasattr(self, "var_smtppass") and self.var_smtppass.get():
            config.set_smtp_password(self.var_smtppass.get())

    def _finish(self):
        self._commit_secrets()
        self.s["configured"] = True
        config.save_settings(self.s)
        ok, msg = scheduler.register(self.s)
        if not ok:
            messagebox.showwarning("OilWatch",
                                   f"Settings saved, but the weekly schedule couldn't be set:\n{msg}")
        self.on_done(self.s)


def _ask_date(root, prompt, initial):
    """Tiny modal date entry (avoids a heavy calendar dependency)."""
    from tkinter.simpledialog import askstring
    return (askstring("OilWatch", prompt, initialvalue=initial) or "").strip() or None
