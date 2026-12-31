"""Tailscale mode for Mullvad Server Finder on macOS."""
import concurrent.futures as futures
import datetime
import ipaddress
import json
import re
import time
import tempfile
from pathlib import Path
import exit_benchmark as bench
import measurements as store
from exit_benchmark import run
import statistics
import subprocess
import threading
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk, messagebox
import sv_ttk
from regions import ALL_REGIONS, region_for

DIRECTORY = "https://api.mullvad.net/www/relays/all/"
ALL = "All countries"


def status():
    current, nodes, _ = bench.snapshot()
    return current.name, nodes


CACHE = bench.STORE / "relay-addresses.json"


def addresses(rows, nodes):
    ips = {}
    for row in rows:
        name = row.get("hostname")
        if name in nodes and row.get("active") and row.get("type") == "wireguard":
            try:
                ip = ipaddress.IPv4Address(row.get("ipv4_addr_in"))
            except ValueError:
                continue
            if ip.is_global and not ip.is_multicast:
                ips[name] = str(ip)
    return ips


def cached(nodes):
    try:
        age = time.time() - CACHE.stat().st_mtime
        if 0 <= age <= 7 * 86400:
            return addresses(json.loads(CACHE.read_text()), nodes)
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return {}


def directory(nodes):
    for attempt in range(2):
        try:
            payload = run(["/usr/bin/curl", "-q", "-fsS", "--connect-timeout", "4",
                           "--max-time", "7", DIRECTORY], 9)
            ips = addresses(json.loads(payload), nodes)
            if not ips:
                raise ValueError("No matches")
            rows = [dict(hostname=n, ipv4_addr_in=ip, active=True, type="wireguard")
                    for n, ip in ips.items()]
            try:
                with tempfile.NamedTemporaryFile(mode="w", dir=CACHE.parent, delete=False) as f:
                    json.dump(rows, f)
                Path(f.name).replace(CACHE)
            except OSError:
                return ips, "Live addresses loaded. Local cache unavailable."
            return ips, f"{len(ips)} public addresses matched. Select rows with ⌘ or Shift. Double-click copies the hostname."
        except (RuntimeError, OSError, ValueError, AttributeError, TypeError, subprocess.TimeoutExpired) as exc:
            reason = "Mullvad DNS lookup failed" if "resolv" in str(exc).lower() else "Mullvad directory unavailable"
            if not attempt:
                time.sleep(1)
    ips = cached(nodes)
    if ips:
        return ips, f"{reason}. Using {len(ips)} cached ping addresses. Tailscale list is live."
    return {}, f"{reason}. Tailscale list is live. Retry Refresh for public pings."


def probe(ip):
    p = subprocess.run(["/sbin/ping", "-n", "-c", "3", "-W", "1500", ip],
                       capture_output=True, text=True, timeout=7)
    times = [float(t) for t in re.findall(r"time[=<]([0-9.]+) ms", p.stdout)]
    return (round(statistics.median(times), 1) if times else None, len(times))


def download(cancel):
    node, _, _, before = bench.snapshot(with_ip=True)
    rate = bench.transfer(cancel)
    when = time.time()
    current, _, _, after = bench.snapshot(with_ip=True)
    if current != node:
        raise RuntimeError("Exit changed during download. Please repeat.")
    ip = before if before == after else None
    store.remember_download(node, rate, when, ip)
    return node, rate, when, ip


class Finder:
    def __init__(self, root):
        self.root = root
        root.title("Mullvad Server Finder  ·  Tailscale")
        root.geometry("1320x760")
        root.minsize(1020, 630)
        sv_ttk.set_theme("dark" if subprocess.run(
            ["/usr/bin/defaults", "read", "-g", "AppleInterfaceStyle"],
            capture_output=True, text=True).stdout.strip() == "Dark" else "light")
        self.nodes, self.ips, self.results = {}, {}, {}
        self.route = ""
        self.speeds = {}
        self.current_ip = None
        self.speed_meta, self.ping_meta = {}, {}
        self.connection = tk.StringVar(value="Checking public IPv4…")
        self.detail = tk.StringVar()
        self.failures = {}
        self.temporary_route = self.closing = False
        self.generation = 0
        self.live = tk.StringVar(value="Checking Tailscale…")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.createcommand("tk::mac::Quit", self.close)
        self.sort, self.reverse = 0, False
        self.busy = False
        self.cancel = threading.Event()
        self.active_mullvad = None
        self.connecting = False
        self.next_update = 0
        self.regions = {}
        self.region = tk.StringVar(value=ALL_REGIONS)
        self.country = tk.StringVar(value=ALL)
        self.query = tk.StringVar()
        self.summary = tk.StringVar(value="Reading Tailscale…")
        self.note = tk.StringVar()
        self.history = []
        self.report = tk.StringVar(value="Compare the current route with a 10 MiB download from OVH. Switch exits in Tailscale and repeat.")
        self.footer = []
        self.load_results()
        self.show_footer(self.history)
        body = ttk.Frame(root, padding=18)
        body.pack(fill="both", expand=True)
        def bar():
            f = ttk.Frame(body)
            f.pack(fill="x", pady=5)
            return f
        top = bar()
        self.indicator = ttk.Label(top, textvariable=self.live, font=("Helvetica", 19, "bold"))
        self.indicator.pack(side="left")
        ttk.Label(top, textvariable=self.summary).pack(side="left", padx=16)
        ttk.Button(top, text="Refresh", command=self.refresh).pack(side="right")
        ttk.Label(top, textvariable=self.connection).pack(side="right", padx=12)
        ttk.Label(body, text="Pausing Mullvad during pings uses your normal internet route for all apps. Tailscale stays connected and the exit is restored afterward.").pack(anchor="w")
        tools = bar()
        self.region_combo = ttk.Combobox(tools, textvariable=self.region, state="readonly", width=16)
        self.region_combo.pack(side="left", padx=(0, 8))
        self.region_combo.bind("<<ComboboxSelected>>", self.filter_region)
        self.combo = ttk.Combobox(tools, textvariable=self.country, state="readonly", width=19)
        self.combo.pack(side="left")
        self.combo.bind("<<ComboboxSelected>>", self.draw)
        ttk.Label(tools, text="  Search  ").pack(side="left")
        ttk.Entry(tools, textvariable=self.query, width=18).pack(side="left")
        self.query.trace_add("write", self.draw)
        self.connect_btn = ttk.Button(tools, text="Connect selected…", style="Accent.TButton",
                                     command=self.connect, state="disabled")
        self.connect_btn.pack(side="right")
        self.disconnect_btn = ttk.Button(tools, text="Disconnect exit…", command=self.disconnect,
                                         state="disabled")
        self.disconnect_btn.pack(side="right", padx=6)
        tools = bar()
        for label, action in [("Ping selected", lambda: self.ping(self.table.selection())),
                              ("Ping visible", lambda: self.ping(self.table.get_children())),
                              ("Stop", self.stop), ("Copy name", self.copy)]:
            ttk.Button(tools, text=label, command=action).pack(side="left", padx=(6,0))
        self.pause_exit = tk.BooleanVar(value=False)
        self.pause_btn = ttk.Checkbutton(tools, text="Pause Mullvad during pings",
                                         variable=self.pause_exit)
        self.pause_btn.pack(side="left", padx=12)
        self.updated = tk.StringVar()
        ttk.Label(tools, textvariable=self.updated).pack(side="right")
        grid = ttk.Frame(body)
        grid.pack(fill="both", expand=True, pady=5)
        self.labels = ["Country", "City", "Exit node", "Median ms", "Replies", "Exit during ping", "Ping IP", "Mbps", "Last speed test", "Speed IP", "Rank"]
        self.row_font = tkfont.nametofont("TkDefaultFont")
        row_height = max(24, self.row_font.metrics("linespace") + 8)
        ttk.Style(root).configure("Relays.Treeview", font=self.row_font, rowheight=row_height)
        self.table = t = ttk.Treeview(grid, style="Relays.Treeview", columns=list("abcdefghijk"), show="headings", selectmode="extended")
        for i, width in enumerate([99, 109, 132, 93, 68, 135, 101, 72, 158, 101, 62]):
            t.column(i, width=width, minwidth=width)
            t.heading(i, text=self.labels[i], command=lambda i=i: self.order(i))
        scroll = ttk.Scrollbar(grid, command=t.yview)
        horizontal = ttk.Scrollbar(grid, orient="horizontal", command=t.xview)
        horizontal.pack(side="bottom", fill="x")
        t.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        scroll.pack(side="right", fill="y")
        t.pack(fill="both", expand=True)
        t.bind("<<TreeviewSelect>>", self.sync_connect)
        t.bind("<<TreeviewSelect>>", self.show_detail, add="+")
        ttk.Label(body, textvariable=self.detail).pack(anchor="w")
        t.bind("<Double-1>", self.copy)
        t.bind("<Command-c>", self.copy)
        ttk.Label(body, textvariable=self.note).pack(anchor="w")
        ttk.Separator(body).pack(fill="x", pady=10)
        bottom = bar()
        ttk.Button(bottom, text="Test current download", command=self.speed).pack(side="left")
        ttk.Button(bottom, text="Compare selected exits…", command=self.compare, style="Accent.TButton").pack(side="left", padx=10)
        ttk.Label(bottom, text="OVH  ·  10 MiB per exit  ·  Select multiple rows with ⌘ or Shift").pack(side="left")
        ttk.Label(body, textvariable=self.report, justify="left").pack(anchor="w")
        self.show_detail()
        root.after(50, self.startup)
        root.after(10, self.monitor)

    def load_results(self):
        try:
            records = store.load()
            self.history = store.recent()
        except Exception as exc:
            messagebox.showerror("Cannot load saved measurements", str(exc), parent=self.root)
            return
        for kind, n, when, ip, value, count, route in records:
            if kind == "speed":
                self.speeds[n] = value
                self.speed_meta[n] = (when, ip)
            elif kind == "ping":
                self.results[n] = (value, count, route)
                self.ping_meta[n] = (when, ip)

    def show_footer(self, tests):
        self.footer = tests
        if tests:
            self.report.set("\n".join(
                f"{store.local_time(when)}     {name}     {round(rate, 2)} Mbps     ·     {store.match(ip, self.current_ip)}"
                for when, name, rate, ip in tests))

    def show_detail(self, *_):
        selected = self.table.selection()
        if len(selected) != 1:
            self.detail.set("IP labels compare your public IPv4 with the test connection. Select a row for details. Rank uses matching IPs only.")
            return
        n = selected[0]
        parts = [n]
        for label, metadata in (("Ping", self.ping_meta), ("Speed", self.speed_meta)):
            if n in metadata:
                when, ip = metadata[n]
                parts.append(f"{label}   {store.local_time(when)}   ·   {ip or 'IP unknown'}")
        self.detail.set("     |     ".join(parts) if len(parts)>1 else n + "   ·   No saved results")

    def startup(self):
        if bench.JOURNAL.exists():
            try:
                saved = bench.Exit(**json.loads(bench.JOURNAL.read_text()))
                with bench.lock():
                    pass
            except Exception as exc:
                self.note.set(str(exc))
                self.refresh()
                return
            if messagebox.askyesno("Interrupted exit test",
                    f"Restore the saved selection ({saved.name}) now? This changes routing for this Mac.",
                    default="no", parent=self.root):
                self.start("Restoring " + saved.name, lambda: bench.recover(saved), lambda _: self.refresh())
                return
            if messagebox.askyesno("Keep current route", "Discard the pending recovery record and keep the current route?",
                                   default="no", parent=self.root):
                with bench.lock():
                    if bench.JOURNAL.exists() and json.loads(bench.JOURNAL.read_text()) == vars(saved):
                        bench.JOURNAL.unlink()
        self.refresh()

    def monitor(self):
        self.generation += 1
        generation = self.generation
        future = futures.Future()
        def read():
            try:
                future.set_result(bench.snapshot(with_ip=True))
            except Exception as exc:
                future.set_exception(exc)
        def show():
            if generation != self.generation:
                return
            if not future.done():
                self.root.after(150, show)
                return
            previous = self.route
            color = "#cf7823"
            try:
                node, live_nodes, _, ip = future.result()
                if not self.busy and time.monotonic() >= self.next_update and live_nodes != self.nodes:
                    self.refresh()
                self.active_mullvad = node if node.mullvad else None
                self.route = node.name
                if node == bench.DIRECT:
                    text = "Tailscale connected   ·   No exit selected"
                elif not node.online:
                    text = "Exit offline   ·   " + node.name
                else:
                    text = "Tailscale exit online   ·   " + node.name
                    color = "#16966c"
            except Exception as exc:
                self.active_mullvad = None
                self.route = ""
                ip = None
                text = "Exit unknown   ·   " + str(exc)[:50]
            self.connection.set("Connection IPv4   " + (ip or "Unknown"))
            if self.current_ip != ip:
                self.current_ip = ip
                self.show_footer(self.footer)
                self.draw()
            self.live.set("●  " + text)
            self.indicator.configure(foreground=color)
            self.sync_connect()
            for n in (previous, self.route):
                if n and self.table.exists(n):
                    self.table.set(n, "c", ("● " if n == self.route else "") + n)
            self.root.after(1200 if self.temporary_route else 3000, lambda: self.monitor() if generation == self.generation else None)
        threading.Thread(target=read, daemon=True).start()
        show()

    def sync_connect(self, *_):
        self.pause_btn.configure(state="disabled" if self.busy else "normal")
        ready = not self.busy and len(self.table.selection()) == 1
        self.connect_btn.configure(state="normal" if ready else "disabled")

        enabled = not self.busy and self.active_mullvad is not None
        self.disconnect_btn.configure(state="normal" if enabled else "disabled")

    def disconnect(self):
        node = self.active_mullvad
        if self.busy or node is None:
            return
        if not messagebox.askokcancel("Disconnect Mullvad exit?",
                f"Stop routing this Mac’s internet traffic through {node.name}?\n\n"
                "Tailscale will stay connected. Internet traffic will use your normal route "
                "and sites may see your regular public IP address.",
                default="cancel", parent=self.root):
            return
        if self.busy or self.active_mullvad != node:
            self.note.set("The exit or app status changed. Check the current exit and try again.")
            return
        self.connecting = True
        self.start(f"Disconnecting {node.name}…", lambda: bench.disconnect(node), self.note.set)

    def connect(self):
        names = self.table.selection()
        if self.busy or len(names) != 1:
            return
        name = names[0]
        country, city, _ = self.nodes[name]
        if not messagebox.askokcancel("Connect to Mullvad exit?",
                f"{name}  ·  {city}, {country}\n\n"
                "This routes this Mac’s internet traffic through the selected exit. "
                "It stays selected after you close Server Finder, until you change it.",
                default="cancel", parent=self.root):
            return
        if self.busy:
            self.note.set("Refresh in progress. Please select Connect again.")
            return
        self.connecting = True
        self.start(f"Connecting to {name}…", lambda: bench.connect(name), self.note.set)

    def filter_region(self, event=None):
        region = self.region.get()
        countries = {loc[0] for name, loc in self.nodes.items()
                     if region in (ALL_REGIONS, self.regions[name])}
        self.combo["values"] = [ALL] + sorted(countries)
        if event is not None or self.country.get() not in countries:
            self.country.set(ALL)
        self.draw()
        self.table.yview_moveto(0)

    def stop(self):
        self.cancel.set()
        if self.temporary_route:
            self.progress = "Stopping test… Please wait for restoration."

    def close(self):
        if self.connecting:
            self.closing = True
            self.note.set("Waiting for the exit selection before closing…")
        elif self.temporary_route:
            self.closing = True
            self.stop()
        else:
            self.root.destroy()

    def compare(self):
        if self.busy:
            return
        names = self.table.selection()
        if not names:
            self.note.set("Select the exits to compare using ⌘ or Shift.")
            return
        preview = ", ".join(names[:5]) + (" …" if len(names) > 5 else "")
        if not messagebox.askokcancel("Switch Tailscale exits?",
                f"Test {len(names)} exits ({10*len(names)} MiB total)?\n{preview}\n\n"
                "This changes internet routing for the whole Mac and may interrupt connections. "
                "Each test checks the exit with Mullvad and downloads from OVH. "
                "Avoid changing Tailscale during the run. Stop or close to restore the original selection. "
                "Force quitting may require recovery on reopening.",
                default="cancel", parent=self.root):
            return
        self.temporary_route = True
        self.failures = {}
        self.draw()
        self.footer = []
        self.report.set("Comparing selected exits…")
        def finished(data):
            saved, batch, self.failures = data
            self.load_results()
            self.sort, self.reverse = 7, True
            self.draw()
            self.table.yview_moveto(0)
            label = "Stopped" if self.cancel.is_set() else "Finished"
            self.note.set(f"{label}   ·   {len(batch)} verified   ·   {len(self.failures)} failed   ·   Original selection: {saved.name}")
            ranked = sorted(batch, key=batch.get, reverse=True)
            self.report.set("No verified downloads.")
            self.show_footer([(self.speed_meta[n][0], n, batch[n], self.speed_meta[n][1])
                              for n in ranked[:3] if n in self.speed_meta])
            if self.failures and not self.closing:
                messagebox.showwarning("Unranked exits", "\n".join(f"{n}: {e}" for n,e in list(self.failures.items())[:6]), parent=self.root)
        def update(text):
            self.progress = text
        self.start("Saving original selection…", lambda: bench.compare(names, self.cancel, update, store.save_speed), finished)

    def draw(self, *_):
        selected = self.table.selection()
        q = self.query.get().strip().casefold()
        rows = []
        eligible = [n for n, (_, ip) in self.speed_meta.items() if n in self.nodes and ip and ip == self.current_ip]
        ranks = {name:i for i,name in enumerate(sorted(eligible, key=self.speeds.get, reverse=True),1)}
        for n, (country, city, _) in self.nodes.items():
            if self.region.get() not in (ALL_REGIONS, self.regions[n]):
                continue
            if self.country.get() not in (ALL, country) or q not in f"{country} {city} {n}".casefold():
                continue
            ms, count, route = self.results.get(n, (None, None, ""))
            value = ms if ms is not None else ("No reply" if count == 0 else ("—" if n in self.ips else "No match"))
            rows.append((country, city, n, value, f"{count}/3" if count is not None else "", route,
                         store.match(self.ping_meta[n][1], self.current_ip) if n in self.ping_meta else "",
                         round(self.speeds[n], 2) if n in self.speeds else ("Failed" if n in self.failures else ""),
                         store.local_time(self.speed_meta[n][0]) if n in self.speed_meta else "",
                         store.match(self.speed_meta[n][1], self.current_ip) if n in self.speed_meta else "",
                         ranks.get(n, "")))
        rows.sort(key=lambda r: (r[0], r[1], r[2]))
        i = self.sort
        if i in (3, 7, 10):
            rows.sort(key=lambda r: r[i] if isinstance(r[i], (float, int)) else 0, reverse=self.reverse)
            rows.sort(key=lambda r: not isinstance(r[i], (float, int)))
        else:
            rows.sort(key=lambda r: r[i], reverse=self.reverse)
            if i in (6, 8, 9):
                rows.sort(key=lambda r: not r[i])
        self.table.delete(*self.table.get_children())
        for row in rows:
            n = row[2]
            self.table.insert("", "end", iid=n, values=(*row[:2], ("● " if n == self.route else "") + n, *row[3:]))
        self.table.selection_set([n for n in selected if self.table.exists(n)])
        self.show_detail()
        self.summary.set(f"{len(rows)} of {len(self.nodes)} exits")
        for j, label in enumerate(self.labels):
            self.table.heading(j, text=label + ((" ↓" if self.reverse else " ↑") if i == j else ""))

    def order(self, i):
        self.reverse = not self.reverse if self.sort == i else i in (7, 8)
        self.sort = i
        self.draw()

    def copy(self, *_):
        if self.table.selection():
            n = self.table.selection()[0]
            self.root.clipboard_clear()
            self.root.clipboard_append(n)
            self.note.set(f"Copied {n}. Use Connect selected to switch to this exit.")

    def start(self, label, task, done):
        if self.busy:
            self.note.set("Wait for the current test or refresh to finish.")
            return
        self.busy = True
        self.sync_connect()
        self.cancel.clear()
        self.note.set(label)
        self.progress = ""
        future = futures.Future()
        def worker():
            try:
                future.set_result(task())
            except Exception as exc:
                future.set_exception(exc)
        def poll():
            if not future.done():
                if self.progress:
                    self.note.set(self.progress)
                self.root.after(150, poll)
                return
            self.busy = False
            if self.connecting or self.temporary_route:
                self.active_mullvad = None
            self.sync_connect()
            if self.connecting:
                self.connecting = False
                self.monitor()
            if self.temporary_route:
                self.live.set("Checking restored exit…")
                self.monitor()
            self.temporary_route = False
            try:
                done(future.result())
                if self.closing:
                    self.root.destroy()
            except Exception as exc:
                if self.report.get() == "Comparing selected exits…":
                    self.load_results()
                    self.draw()
                    self.report.set("Comparison interrupted. Check the Tailscale exit above.")
                self.closing = False
                self.note.set(str(exc)[:115])
                messagebox.showerror("Server Finder", str(exc), parent=self.root)
        threading.Thread(target=worker, daemon=not (self.temporary_route or self.connecting)).start()
        poll()

    def refresh(self):
        def updated(data):
            self.ips, message = data
            self.draw()
            self.note.set(message)

        def loaded(data):
            _, self.nodes = data
            self.ips = cached(self.nodes)
            self.regions = {n: region_for(loc[2], n) for n, loc in self.nodes.items()}
            self.region_combo["values"] = [ALL_REGIONS] + sorted(set(self.regions.values()))
            if self.region.get() not in self.region_combo["values"]:
                self.region.set(ALL_REGIONS)
                self.country.set(ALL)
            self.updated.set(f"Exit list updated at {datetime.datetime.now():%H:%M:%S}")
            self.filter_region()
            self.start("Tailscale list loaded. Updating public ping addresses…",
                       lambda: directory(self.nodes), updated)
        self.next_update = time.monotonic() + 30
        self.start("Reading exits from Tailscale…", status, loaded)

    def ping(self, names):
        if self.busy:
            return
        targets = {n:self.ips[n] for n in names if n in self.ips}
        if not targets:
            self.note.set("Select rows with matching addresses or use Ping visible.")
            return
        if len(targets) > 60 and not messagebox.askokcancel("Large test", f"Send three pings each to {len(targets)} public addresses? Filter by country for a shorter test."):
            return
        if self.busy:
            return
        direct = self.pause_exit.get()
        self.temporary_route = direct

        def probe_all():
            current, available, _, before = bench.snapshot(with_ip=True)
            if direct and current != bench.DIRECT:
                raise RuntimeError("Could not confirm a direct route. Ping test cancelled.")
            route = current.name
            out = {}
            def one(n):
                if self.cancel.is_set() or n not in available:
                    return None
                return (*probe(targets[n]), route)
            with futures.ThreadPoolExecutor(6) as pool:
                jobs = {pool.submit(one,n):n for n in targets}
                for job in futures.as_completed(jobs):
                    result = job.result()
                    if result:
                        out[jobs[job]] = result
                        self.progress = f"Pinged {len(out)} of {len(targets)} exits…"
            end, _, _, after = bench.snapshot(with_ip=True)
            if end != current:
                raise RuntimeError("Exit changed during the test. Repeat for comparable results.")
            ip = before if before == after else None
            when = time.time()
            store.save([("ping", n, when, ip, ms, count, route) for n, (ms,count,route) in out.items()])
            return out

        def measure():
            if not direct:
                return None, probe_all()
            def progress(text):
                self.progress = text
            with bench.direct_ping(self.cancel, progress) as saved:
                return saved, {} if self.cancel.is_set() else probe_all()

        def finished(data):
            saved, out = data
            self.load_results()
            self.sort, self.reverse = 3, False
            self.draw()
            self.table.yview_moveto(0)
            label = "Stopped" if self.cancel.is_set() else "Finished"
            suffix = f"Restored {saved.name}" if saved else "Compare rows with the same exit."
            self.note.set(f"{label}  ·  {len(out)} tested  ·  {sum(x[1]>0 for x in out.values())} replied  ·  {suffix}")
        self.start("Testing public relay latency…", measure, finished)

    def speed(self):
        def finished(data):
            node, rate, when, ip = data
            self.load_results()
            if node.mullvad:
                self.failures.pop(node.name, None)
                self.draw()
            self.show_footer(self.history)
            self.note.set("Download complete. This measures the current route to OVH only.")
        self.start("Downloading 10 MiB from OVH over the current route…", lambda: download(self.cancel), finished)


def main():
    # Older Dock installations import this module through a symlink.
    import os
    import sys
    if os.environ.get("FINDER_CLASSIC") != "1":
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from desktop import run as open_desktop
        return open_desktop(sys.modules[__name__])
    root = tk.Tk()
    Finder(root)
    root.mainloop()


if __name__ == "__main__":
    main()
