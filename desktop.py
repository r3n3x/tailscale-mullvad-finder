"""Local-only WebKit interface. All route changes go through the Python controller."""
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import queue
import threading
import time
import objc
import AppKit as A
import WebKit as W
from Foundation import NSObject, NSRunLoop, NSTimer
import exit_benchmark as bench
import measurements as store
from regions import region_for
import finder_info as info


def run(api, preview=None):
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyRegular)
    delegate = Controller.alloc().init()
    delegate.api = api
    delegate.preview = preview
    app.setDelegate_(delegate)
    app.run()


class Controller(NSObject):
    @objc.python_method
    def js(self, fn, arg=None):
        self.web.evaluateJavaScript_completionHandler_(fn+'('+json.dumps(arg,ensure_ascii=True)+')', None)

    def applicationDidFinishLaunching_(self, notification):
        self.inbox = queue.Queue()
        self.stop = threading.Event()
        self.busy = self.closing = self.checking = self.loading = False
        self.next_poll = self.next_refresh = 0
        self.dirty = False
        self.location_id = 0
        self.located = False
        self.next_location = 0
        self.version_busy = False
        self.version_result = None
        self.next_version = 0
        self.nodes, self.ips, self.node, self.ip = {}, {}, None, None
        self.ready = False
        self.pending = bench.JOURNAL.exists()
        self.setupMenu()
        frame = A.NSScreen.mainScreen().visibleFrame()
        size = (min(1360,frame.size.width-34),min(870,frame.size.height-52))
        if self.preview:
            size = (1320,824)
        self.win = A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            ((0,0),size),15,A.NSBackingStoreBuffered,False)
        self.win.setTitle_("Tailscale Mullvad Exit Node Finder (Ping-Test and Speed-Test) for macOS")
        self.win.setReleasedWhenClosed_(False)
        self.win.setDelegate_(self)
        self.win.setContentMinSize_((940,620))
        self.win.center()
        config = W.WKWebViewConfiguration.new()
        config.setWebsiteDataStore_(W.WKWebsiteDataStore.nonPersistentDataStore())
        config.userContentController().addScriptMessageHandler_name_(self,"finder")
        self.web = W.WKWebView.alloc().initWithFrame_configuration_(((0,0),size),config)
        self.win.setContentView_(self.web)
        self.web.loadHTMLString_baseURL_(Path(__file__).with_name("finder.html").read_text(),None)
        self.timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(.10,self,"tick:",None,True)
        if self.preview:
            self.win.setAlphaValue_(0)
        self.win.makeKeyAndOrderFront_(None)
        if not self.preview:
            A.NSApp.activateIgnoringOtherApps_(True)

    @objc.python_method
    def setupMenu(self):
        menu=A.NSMenu.new()
        for title,items in [
            ("Finder",[("Quit Mullvad Server Finder","terminate:","q")]),
            ("Edit",[("Cut","cut:","x"),("Copy","copy:","c"),("Paste","paste:","v"),("Select All","selectAll:","a")]),
            ("Window",[("Minimize","performMiniaturize:","m"),("Close","performClose:","w")])]:
            group=A.NSMenuItem.new()
            menu.addItem_(group)
            sub=A.NSMenu.alloc().initWithTitle_(title)
            for label,sel,key in items:
                sub.addItemWithTitle_action_keyEquivalent_(label,sel,key)
            group.setSubmenu_(sub)
        A.NSApp.setMainMenu_(menu)

    @objc.typedSelector(b'B@:@')
    def windowShouldClose_(self, sender):
        A.NSApp.terminate_(None)
        return False

    @objc.typedSelector(b'Q@:@')
    def applicationShouldTerminate_(self, sender):
        if self.busy:
            self.stop.set()
            self.closing=True
            # AppKit waits in modal mode, where the default-mode timer never fires.
            NSRunLoop.currentRunLoop().addTimer_forMode_(self.timer,A.NSModalPanelRunLoopMode)
            self.js('notice','Finishing safely before closing…')
            return A.NSTerminateLater
        return A.NSTerminateNow

    @objc.python_method
    def confirm(self, title, body, label):
        alert=A.NSAlert.new()
        alert.setMessageText_(title)
        alert.setInformativeText_(body)
        alert.addButtonWithTitle_("Cancel")
        alert.addButtonWithTitle_(label)
        return alert.runModal()==A.NSAlertSecondButtonReturn

    @objc.python_method
    def background(self, event, task):
        def worker():
            try:
                result=task()
                self.inbox.put((event,result,None))
            except Exception as e:
                self.inbox.put((event,None,str(e) or type(e).__name__))
        threading.Thread(target=worker,daemon=True).start()

    def tick_(self, timer):
        if not self.ready or self.preview:
            return
        while not self.inbox.empty():
            event,data,error=self.inbox.get_nowait()
            if event=='progress':
                self.js('notice',data)
            elif event=='version':
                self.version_busy=False
                self.version_result=data or dict(latest="Unavailable",status="Check your connection and retry.")
                self.next_version=time.monotonic()+(60 if error else 3600)
                self.js('versionInfo',dict(installed=info.VERSION,**self.version_result))
            elif event=='region':
                if data and data[0]==self.location_id:
                    self.js('recommendRegion',dict(region=data[1]))
                    self.next_location=time.monotonic()+(86400 if data[1] else 900)
            elif event=='snapshot':
                self.checking=False
                if error:
                    self.node=self.ip=None
                    self.located=False
                    self.location_id+=1
                    self.js("recommendRegion",dict(region=None))
                    self.js("connection",dict(error=error))
                    continue
                node,nodes,_,ip=data
                changed=nodes!=self.nodes
                locate = not self.located or ip!=self.ip or time.monotonic()>=self.next_location
                self.node,self.ip=node,ip
                if changed or not self.next_refresh:
                    self.nodes=nodes
                    self.js('catalog',[[n,c,city,code,region_for(code,n)] for n,(c,city,code) in nodes.items()])
                self.js('connection',dict(name=node.name,ip=ip,mullvad=node.mullvad,online=node.online,direct=node==bench.DIRECT))
                if locate:
                    self.located=True
                    self.next_location=time.monotonic()+900
                    self.location_id+=1
                    if ip:
                        self.js("recommendRegion",dict(checking=True))
                        def resolve(address=ip, uid=self.location_id):
                            try:
                                return uid, info.recommend(address)
                            except Exception:
                                return uid, None
                        self.background("region",resolve)
                    else:
                        self.js("recommendRegion",dict(region=None))
                if changed:
                    self.dirty=True
                if not self.loading and (not self.next_refresh or (self.dirty and time.monotonic()>self.next_refresh)):
                    self.dirty=False
                    self.loading=True
                    self.next_refresh=time.monotonic()+20
                    self.ips=self.api.cached(nodes)
                    self.background('directory',lambda nodes=nodes:self.api.directory(nodes))
            elif event=='directory':
                self.loading=False
                if not error:
                    self.ips,directory_note=data
                    error=directory_note if 'Select rows' not in directory_note else ''
                self.js('refreshed',dict(error=error,count=len(self.ips)))
                print('Refresh complete:', len(self.nodes), 'exits,', len(self.ips), 'addresses', flush=True)
            elif event=='done':
                self.busy=False
                self.next_poll=0
                self.js("finish",dict(error=error,result=data))
                self.results()
                if self.closing:
                    self.closing=False
                    A.NSApp.replyToApplicationShouldTerminate_(not error)
        if not self.checking and time.monotonic()>=self.next_poll:
            self.checking=True
            self.next_poll=time.monotonic()+(1.3 if self.busy else 3)
            self.background('snapshot',lambda:bench.snapshot(with_ip=True))

    @objc.python_method
    def results(self):
        try:
            self.js('results',dict(records=store.load(),recent=store.recent()))
        except Exception as e:
            self.js('notice',str(e))

    def userContentController_didReceiveScriptMessage_(self, controller, message):
        if not message.frameInfo().isMainFrame() or message.name() != "finder":
            return
        if str(message.frameInfo().request().URL().absoluteString()) != "about:blank":
            return
        try:
            data=json.loads(message.body())
            cmd=data['cmd']
            if self.preview:
                self.preview(self,cmd,data)
                return
            if cmd=='ready' and not self.ready:
                self.ready=True
                print('Exit Finder interface ready', flush=True)
                self.js('favorites', list(A.NSUserDefaults.standardUserDefaults().arrayForKey_('FavoriteExits') or []))
                self.results()
                if self.pending:
                    self.recovery()
            elif cmd=='link':
                url=info.LINKS.get(data.get('key'))
                if url:
                    A.NSWorkspace.sharedWorkspace().openURL_(A.NSURL.URLWithString_(url))
            elif cmd=='version':
                if self.version_busy:
                    return
                if not data.get('force') and self.version_result and time.monotonic()<self.next_version:
                    self.js('versionInfo',dict(installed=info.VERSION,**self.version_result))
                else:
                    self.version_busy=True
                    self.js('versionInfo',dict(installed=info.VERSION,latest="Checking…",status="",checking=True))
                    self.background("version",info.latest)
            elif cmd=='stars':
                A.NSUserDefaults.standardUserDefaults().setObject_forKey_(data['names'],'FavoriteExits')
            elif cmd=='stop':
                self.stop.set()
                self.js('notice','Stopping… Waiting for any route changes to finish.')
            elif cmd=='copy':
                if data['name'] in self.nodes:
                    pb=A.NSPasteboard.generalPasteboard()
                    pb.clearContents()
                    pb.setString_forType_(data['name'],A.NSPasteboardTypeString)
                    self.js('notice','Copied '+data['name'])
            elif cmd=='refresh' and not self.busy:
                self.next_refresh=self.next_poll=0
                self.results()
            elif not self.busy and not self.closing:
                self.action(cmd,data)
        except Exception as exc:
            self.js('notice',str(exc))

    @objc.python_method
    def recovery(self):
        with bench.lock():
            saved=bench.Exit(**json.loads(bench.JOURNAL.read_text()))
        if self.confirm("Interrupted exit test",f"Restore {saved.name}? This changes internet routing for this Mac.","Restore"):
            self.start("Restoring route",lambda:bench.recover(saved) or "Restored "+saved.name)
        elif self.confirm("Keep current route?","Discard the interrupted test’s recovery record?","Keep current"):
            with bench.lock():
                if bench.JOURNAL.exists() and json.loads(bench.JOURNAL.read_text())==vars(saved):
                    bench.JOURNAL.unlink()

    @objc.python_method
    def start(self,title,fn):
        self.busy=True
        self.stop.clear()
        self.js("begin",title)
        self.background('done',fn)

    @objc.python_method
    def progress(self,text):
        self.inbox.put(('progress',text,None))

    @objc.python_method
    def action(self,cmd,data):
        names=list(dict.fromkeys(data.get('names',[])))
        if any(n not in self.nodes for n in names):
            raise ValueError("Server list changed. Refresh and try again.")
        node=self.node
        if node is None:
            raise ValueError("Waiting for Tailscale. Check the connection and refresh.")
        if cmd=='connect' and len(names)==1:
            name=names[0]
            if self.confirm("Connect to "+name+"?", "This changes internet routing for the whole Mac and stays active after you close Finder.","Connect"):
                self.start("Connecting to "+name,lambda:bench.connect(name))
        elif cmd=='disconnect' and node.mullvad and data.get("name")==node.name:
            if self.confirm("Disconnect "+node.name+"?", "Tailscale stays connected. Apps and websites may see your regular public IP.","Disconnect exit"):
                self.start("Disconnecting exit",lambda:bench.disconnect(node))
        elif cmd=='download':
            def test():
                try:
                    active,speed,when,ip=self.api.download(self.stop)
                except InterruptedError:
                    # A requested stop is not a failure and must not cancel a pending quit.
                    return "Stopped"
                return f"{active.name}   ·   {speed:.2f} Mbps   ·   {store.local_time(when)}"
            self.start("Downloading 10 MiB from OVH",test)
        elif cmd=='compare' and names:
            if self.confirm(f"Compare {len(names)} exits?",f"Switch the whole Mac’s route between selected exits and download up to {len(names)*10} MiB from OVH. Avoid changing Tailscale during the test. Stop or quit normally to restore the original route.","Compare"):
                def compare():
                    saved,batch,failed=bench.compare(names,self.stop,self.progress,store.save_speed)
                    return dict(batch=batch,failed=failed,route=saved.name,stopped=self.stop.is_set())
                self.start("Saving original route",compare)
        elif cmd=='ping' and names:
            targets={n:self.ips[n] for n in names if n in self.ips}
            if not targets:
                raise ValueError("No matching public addresses yet. Try Refresh.")
            direct=bool(data.get('direct'))
            if len(targets)>60 or direct:
                warning="All apps will use the normal internet route while Mullvad is paused. Websites may see your regular public IP. The original exit will be restored afterward." if direct else "This will send three public pings per server via your current route."
                if not self.confirm(f"Ping {len(targets)} servers?",warning,"Start ping test"):
                    return
            self.start(f"Testing {len(targets)} exits",lambda:self.ping(targets,direct))

    @objc.python_method
    def ping(self,targets,direct):
        from contextlib import nullcontext
        with (bench.direct_ping(self.stop,self.progress) if direct else nullcontext()) as saved:
            if self.stop.is_set():
                return "Stopped"
            route,available,_,before=bench.snapshot(with_ip=True)
            if direct and route!=bench.DIRECT:
                raise RuntimeError("Could not confirm a direct route.")
            output={}
            def one(n):
                if not self.stop.is_set() and n in available:
                    return self.api.probe(targets[n])
            with ThreadPoolExecutor(6) as pool:
                jobs={pool.submit(one,n):n for n in targets}
                for job in as_completed(jobs):
                    result=job.result()
                    if result:
                        output[jobs[job]]=result
                        self.progress(f"Pinged {len(output)} of {len(targets)} exits")
            end,_,_,after=bench.snapshot(with_ip=True)
            if end!=route:
                raise RuntimeError("Exit changed during test. Results discarded.")
            ip=before if before==after else None
            store.save([('ping',n,time.time(),ip,ms,count,route.name) for n,(ms,count) in output.items()])
        return dict(ping=len(output),replied=sum(c>0 for _,c in output.values()),restored=saved.name if saved else '',stopped=self.stop.is_set())
