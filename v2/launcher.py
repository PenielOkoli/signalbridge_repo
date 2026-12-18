"""One console for the six V2 services. Never import V1 or read its settings."""
import http.client
import json
import os
from pathlib import Path
import runpy
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parent
HOST, PORT = "127.0.0.1", 8021
URL = f"http://{HOST}:{PORT}/"
SERVICES = {
    "Dashboard": ("signalbridge_v2", "--port", str(PORT)),
    "Markets": ("signalbridge_v2.collector", "--public"),
    "Scanner": ("signalbridge_v2.scanner", "--interval", "60", "--limit", "60"),
    "News": ("signalbridge_v2.news", "--public"),
    "Fundamentals": ("signalbridge_v2.fundamentals", "--public"),
    "Social": ("signalbridge_v2.social", "--public"),
}


def service_job(label):
    # A Windows venv redirector can put each interpreter under a distinct
    # parent job. Never try to nest one job under several parents.
    return "SignalBridge-"+label+"-"+secrets.token_hex(16)


def windows_job(name, join=False):
    """Only the supervisor keeps an open handle. Windows cleans up on console close."""
    import ctypes as c
    from ctypes import wintypes as w

    class Basic(c.Structure):
        _fields_ = [("processTime",c.c_longlong),("jobTime",c.c_longlong),
                    ("flags",w.DWORD),("minWS",c.c_size_t),("maxWS",c.c_size_t),
                    ("active",w.DWORD),("affinity",c.c_size_t),("priority",w.DWORD),
                    ("scheduling",w.DWORD)]

    class Limits(c.Structure):
        _fields_ = [("basic",Basic),("io",c.c_ulonglong*6),("memory",c.c_size_t*4)]

    kernel = c.WinDLL("kernel32",use_last_error=True)
    def call(func,result,types,*args):
        fn = getattr(kernel,func)
        fn.restype,fn.argtypes = result,types
        value = fn(*args)
        if not value:
            raise c.WinError(c.get_last_error())
        return value

    if join:
        handle = call("OpenJobObjectW",w.HANDLE,[w.DWORD,w.BOOL,w.LPCWSTR],1,False,name)
        try:
            try:
                call("AssignProcessToJobObject",w.BOOL,[w.HANDLE,w.HANDLE],handle,w.HANDLE(-1))
            except PermissionError as exc:
                if exc.winerror != 5:
                    raise
                # Keep the existing Windows containment. The dedicated stdin
                # pipe also closes if the supervisor dies.
                return False
            return True
        finally:
            call("CloseHandle",w.BOOL,[w.HANDLE],handle)
    else:
        handle = call("CreateJobObjectW",w.HANDLE,[c.c_void_p,w.LPCWSTR],None,name)
        limits = Limits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        call("SetInformationJobObject",w.BOOL,[w.HANDLE,c.c_int,c.c_void_p,w.DWORD],
             handle,9,c.byref(limits),c.sizeof(limits))
        # The OS closes this non-inheritable handle when this supervisor exits.
        return handle


def child(label,job):
    if os.name=="nt" and not windows_job(job,join=True):
        print(label,"using pipe shutdown because Windows denied nested job assignment.",flush=True)
    # Dedicated pipe. EOF also signals a lost parent. Dispatch to each existing
    # service's own stop handler so its normal cleanup and logout paths run.
    def listen():
        try:
            os.read(0,1)
        except OSError:
            pass
        # A forced stop of the venv redirector alone might leave Python alive.
        # Bound shutdown here, inside this one service, even if its parent died.
        watchdog = threading.Timer(19,os._exit,args=(2,))
        watchdog.daemon = True
        watchdog.start()
        for _ in range(100):
            handler = signal.getsignal(signal.SIGINT)
            if callable(handler) and handler is not signal.default_int_handler:
                handler(signal.SIGINT,None)
                return
            time.sleep(.05)
        os._exit(2)

    threading.Thread(target=listen,daemon=True).start()
    sys.path.insert(0,str(ROOT))
    sys.argv = list(SERVICES[label])
    runpy.run_module(sys.argv[0],run_name="__main__",alter_sys=True)


def preflight():
    with socket.socket() as probe:
        if os.name=="nt":
            probe.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        try:
            probe.bind((HOST,PORT))
        except OSError as exc:
            raise RuntimeError("Port 8021 is busy. Close the previous dashboard or launcher first.") from exc
    if os.name=="nt":
        import msvcrt
        for path in (".market/collector.lock",".research/scanner.lock",".news/collector.lock",
                     ".fundamentals/collector.lock",".social/collector.lock"):
            lock = ROOT/path
            if lock.exists():
                try:
                    with lock.open("r+b") as f:
                        msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                except OSError as exc:
                    raise RuntimeError(f"{path} busy. Stop the separate V2 worker first.") from exc


def healthy():
    conn = http.client.HTTPConnection(HOST,PORT,timeout=.6)
    try:
        conn.request("GET","/health")
        response = conn.getresponse()
        return response.status==200 and json.loads(response.read(4096)).get("status")=="healthy"
    except (OSError,http.client.HTTPException,ValueError,AttributeError):
        return False
    finally:
        conn.close()


def check_running(children):
    for label,p in children.items():
        if p.poll() is not None:
            raise RuntimeError(f"{label} stopped unexpectedly (exit {p.returncode}).")


def shutdown(children):
    print("Stopping this launcher's services...")
    for p in children.values():
        try:
            p.stdin.close()
        except OSError:
            pass
    deadline = time.monotonic()+20
    for label,p in children.items():
        try:
            p.wait(timeout=max(0,deadline-time.monotonic()))
        except subprocess.TimeoutExpired:
            print(label,"did not stop within 20s. Forcing exit.")
            p.kill()
            p.wait(timeout=5)


def main():
    children = {}
    stop = threading.Event()
    signal.signal(signal.SIGINT,lambda *_:stop.set())
    signal.signal(signal.SIGTERM,lambda *_:stop.set())
    try:
        preflight()
        print("SignalBridge AI V2  |  Local dashboard and public data only")
        print("Press ENTER in this window to stop all six services.")
        def keyboard():
            os.read(0,1)
            stop.set()
        threading.Thread(target=keyboard,daemon=True).start()
        for label in SERVICES:
            if stop.is_set():
                return 0
            job = service_job(label)
            if os.name=="nt":
                windows_job(job)
            print("Starting",label)
            children[label] = subprocess.Popen(
                [sys.executable,"-I","-B","-u",str(ROOT/"launcher.py"),label,job],
                cwd=ROOT,stdin=subprocess.PIPE,
                creationflags=getattr(subprocess,"CREATE_NEW_PROCESS_GROUP",0))
            if label=="Dashboard":
                deadline=time.monotonic()+25
                while not healthy():
                    check_running(children)
                    if stop.wait(.25):
                        return 0
                    if time.monotonic()>deadline:
                        raise RuntimeError("Dashboard did not become ready within 25 seconds.")
        if stop.wait(1.5):
            return 0
        check_running(children)
        print("Six processes running. Check feed freshness in the dashboard.",URL)
        if os.name=="nt":
            try:
                os.startfile(URL)
            except OSError:
                print("Open the local address above in your browser.")
        while not stop.wait(.5):
            check_running(children)
        return 0
    except (OSError,RuntimeError) as exc:
        print("Launcher:",exc)
        return 1
    finally:
        if children:
            shutdown(children)


if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1] in SERVICES:
        child(*sys.argv[1:])
    elif len(sys.argv)==1:
        raise SystemExit(main())
    else:
        raise SystemExit("Run Start SignalBridge.cmd")
