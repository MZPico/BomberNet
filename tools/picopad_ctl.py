"""The Picopad's desktop build driven by a test (c/platform/picopad/ctl.c): tools/crossplay.py's Picopad,
tools/picopad_test.py. The program runs headless in real time; its commands go in on stdin, its answers and
the frames' hashes come out on stdout (a thread reads them).

  card(path, text)        an SD card image (FAT, mtools' mformat) with BOMBER/WIFI.TXT holding text (bytes or str;
                          None: no file)
  Picopad(card=..., relay='127.0.0.1:8765', extra=[...])
    .rd(name, n) .wr(name, bytes) .buttons(mask) .flushes .maps .close() .stop() .cont()
"""
import atexit, os, queue, signal, subprocess, sys, tempfile, threading

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
EXE = os.path.join(ROOT, 'build', 'picopad', 'bombernet-picopad')
BUTTONS = {'up': 0x01, 'down': 0x02, 'left': 0x04, 'right': 0x08, 'a': 0x10, 'b': 0x20, 'x': 0x40, 'y': 0x80}


def build():
    if os.environ.get('PICOPAD_PREBUILT') == '1': return    # (tools/ci/test_picopad.sh: built once, before its tasks run side by side)
    r = subprocess.run([sys.executable, os.path.join(HERE, 'build_picopad.py')], capture_output=True, text=True)
    if r.returncode: sys.exit('picopad build failed: ' + r.stdout[-1500:] + r.stderr[-1500:])


def card(path, text):
    """a 2 MB FAT12 card image (mformat), BOMBER/WIFI.TXT in it unless text is None"""
    with open(path, 'wb') as f: f.truncate(2 * 1024 * 1024)
    env = dict(os.environ, MTOOLS_SKIP_CHECK='1')
    subprocess.run(['mformat', '-i', path, '-v', 'PICOPAD', '::'], check=True, env=env, capture_output=True)
    if text is not None:
        subprocess.run(['mmd', '-i', path, '::/BOMBER'], check=True, env=env, capture_output=True)
        with tempfile.NamedTemporaryFile(delete=False) as t:
            t.write(text.encode() if isinstance(text, str) else text)
        try: subprocess.run(['mcopy', '-i', path, t.name, '::/BOMBER/WIFI.TXT'], check=True, env=env, capture_output=True)
        finally: os.unlink(t.name)
    return path


class Picopad:
    def __init__(self, card=None, relay=None, extra=()):
        args = [EXE, '--headless', '--ctl'] + (['--sd', card] if card else []) + (['--relay', relay] if relay else []) + list(extra)
        env = {k: v for k, v in os.environ.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}   # never a window
        self.p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True, bufsize=1, env=env)
        self.answers, self.flushes, self.maps, self.held = queue.Queue(), [], {}, 0
        self.lock = threading.Lock()
        threading.Thread(target=self._read, daemon=True).start()
        atexit.register(self.close)              # (a test that fails: the program ends with it; it also quits at its stdin's end)

    def _read(self):
        frame = None
        for l in self.p.stdout:
            t = l.split()
            if not t: continue
            if t[0] == 'r': self.answers.put(t[1] if len(t) > 1 else '')
            elif t[0] == 'f' and len(t) == 3:
                with self.lock: self.flushes.append((int(t[1]), int(t[2], 16)))
            elif t[0] == 'm' and len(t) == 3:
                with self.lock: self.maps[int(t[1])] = bytes.fromhex(t[2])
        self.answers.put(None)                       # the program ended

    def _send(self, line):
        try: self.p.stdin.write(line + '\n'); self.p.stdin.flush()
        except (BrokenPipeError, ValueError): pass

    def rd(self, name, n=1):
        """n bytes of the core's variable (ctl.c's table; map_layer: the agreed frame's map)"""
        while not self.answers.empty():              # (a late answer to a read that timed out: not this one's)
            try:
                if self.answers.get_nowait() is None: raise RuntimeError('picopad: the program ended')
            except queue.Empty: break
        self._send(f'r {name} {n}')
        try: a = self.answers.get(timeout=5)
        except queue.Empty: raise RuntimeError(f'picopad: no answer to r {name}')
        if a is None: raise RuntimeError('picopad: the program ended')
        return None if a == '-' else bytes.fromhex(a)

    def wr(self, name, bs): self._send(f'w {name} {bytes(bs).hex()}')
    def buttons(self, mask): self.held = mask; self._send(f'k {mask:x}')
    def press(self, b): self.buttons(self.held | BUTTONS[b])
    def release(self, b): self.buttons(self.held & ~BUTTONS[b])
    def take(self):
        """the flushes and maps since the last take"""
        with self.lock:
            f, m = self.flushes, self.maps
            self.flushes, self.maps = [], {}
        return f, m
    def screenshot(self, png):
        """the screen as a PNG (via a PPM the program writes)"""
        import time
        ppm = png + '.ppm'
        if os.path.exists(ppm): os.remove(ppm)
        self._send(f's {os.path.abspath(ppm)}')
        for _ in range(100):
            if os.path.exists(ppm) and os.path.getsize(ppm) >= 320 * 240 * 3: break
            time.sleep(0.05)
        else: return False
        time.sleep(0.1)
        from PIL import Image
        Image.open(ppm).save(png); os.remove(ppm)
        return True
    def stop(self): os.kill(self.p.pid, signal.SIGSTOP)   # a link that died: the program frozen, its connection open
    def cont(self): os.kill(self.p.pid, signal.SIGCONT)

    def close(self):
        if self.p.poll() is None:
            try: os.kill(self.p.pid, signal.SIGCONT)
            except ProcessLookupError: pass
            self._send('x')
            try: self.p.wait(timeout=5)
            except subprocess.TimeoutExpired: self.p.kill(); self.p.wait()
        return self.p.returncode
