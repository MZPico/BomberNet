#!/usr/bin/env python3
"""A headless Apple II for the tests: AppleWin's libretro core (github.com/audetto/AppleWin,
built user-locally, docs/port-apple2.md) driven from Python through ctypes: no frontend, no window.

  from applewin import AppleWin
  a = AppleWin(content='build/apple2/bomber.po', machine='Apple //e (enhanced)')
  a.run(60)                      # 60 video frames (1/60 s each, 17,030 CPU cycles)
  a.key('A'); a.ram[0x2000]      # a key press; main RAM as a writable buffer (aux: a.aux)
  a.screenshot('shot.png')

AppleWin brings its own ROM images (its repository's resource/*.rom, compiled into the core):
no ROM files are needed. APPLEWIN_CORE: the core (default ~/src/applewin/build/source/frontends/libretro/applewin_libretro.so).
Run as a script: tools/applewin.py image.po out.png [frames] boots the image and saves a picture."""
import ctypes as C, os, sys

CORE = os.environ.get('APPLEWIN_CORE', os.path.expanduser('~/src/applewin/build/source/frontends/libretro/applewin_libretro.so'))

ENV_GET_SYSTEM_DIRECTORY, ENV_SET_PIXEL_FORMAT, ENV_SET_KEYBOARD_CALLBACK = 9, 10, 12
ENV_GET_VARIABLE, ENV_GET_VARIABLE_UPDATE, ENV_GET_SAVE_DIRECTORY = 15, 17, 31
ENV_SET_MEMORY_MAPS, ENV_GET_INPUT_BITMASKS = 36 | 0x10000, 51 | 0x10000
ENV_GET_CORE_OPTIONS_VERSION = 52
RETROK = {'LEFT': 276, 'RIGHT': 275, 'UP': 273, 'DOWN': 274, 'RETURN': 13, 'ESCAPE': 27, 'SPACE': 32,
          'BACKSPACE': 8, 'TAB': 9, 'DELETE': 127}
JOYPAD = {'B': 0, 'Y': 1, 'SELECT': 2, 'START': 3, 'UP': 4, 'DOWN': 5, 'LEFT': 6, 'RIGHT': 7, 'A': 8, 'X': 9}


class retro_variable(C.Structure):
    _fields_ = [('key', C.c_char_p), ('value', C.c_char_p)]


class retro_game_info(C.Structure):
    _fields_ = [('path', C.c_char_p), ('data', C.c_void_p), ('size', C.c_size_t), ('meta', C.c_char_p)]


class retro_memory_descriptor(C.Structure):
    _fields_ = [('flags', C.c_uint64), ('ptr', C.c_void_p), ('offset', C.c_size_t), ('start', C.c_size_t),
                ('select', C.c_size_t), ('disconnect', C.c_size_t), ('len', C.c_size_t), ('addrspace', C.c_char_p)]


class retro_memory_map(C.Structure):
    _fields_ = [('descriptors', C.POINTER(retro_memory_descriptor)), ('num_descriptors', C.c_uint)]


KEYBOARD_CB = C.CFUNCTYPE(None, C.c_bool, C.c_uint, C.c_uint32, C.c_uint16)


class retro_keyboard_callback(C.Structure):
    _fields_ = [('callback', KEYBOARD_CB)]


ENV_CB = C.CFUNCTYPE(C.c_bool, C.c_uint, C.c_void_p)
VIDEO_CB = C.CFUNCTYPE(None, C.c_void_p, C.c_uint, C.c_uint, C.c_size_t)
AUDIO_CB = C.CFUNCTYPE(None, C.c_int16, C.c_int16)
AUDIO_BATCH_CB = C.CFUNCTYPE(C.c_size_t, C.c_void_p, C.c_size_t)
POLL_CB = C.CFUNCTYPE(None)
STATE_CB = C.CFUNCTYPE(C.c_int16, C.c_uint, C.c_uint, C.c_uint, C.c_uint)


class AppleWin:
    def __init__(self, content=None, machine='Apple //e (enhanced)', video='Color (Composite Idealized)', options=None,
                 workdir=None, reset=False, core=None):
        self.workdir = os.path.abspath(workdir or os.path.join('build', 'applewin'))
        os.makedirs(self.workdir, exist_ok=True)
        self.opts = {'applewin_machine': machine, 'applewin_video_mode': video,
                     'applewin_video_style': '560 x 192', 'applewin_slot4': 'Empty', 'applewin_slot5': 'Empty',
                     'applewin_slot7': 'Hard Disk Controller'}
        self.opts.update(options or {})
        self._strings = {}                     # the char * handed to the core stay alive
        self.lib = C.CDLL(core or os.environ.get('APPLEWIN_CORE', CORE))
        self.frame = None; self.fw = self.fh = self.fpitch = 0
        self.joy = [set(), set()]
        self.keyboard = None
        self.maps = {}
        self.audio = 0
        self._env = ENV_CB(self._environment)
        self._video = VIDEO_CB(self._video_refresh)
        self._audio1 = AUDIO_CB(lambda l, r: None)
        self._audiob = AUDIO_BATCH_CB(self._audio_batch)
        self._poll = POLL_CB(lambda: None)
        self._state = STATE_CB(self._input_state)
        L = self.lib
        L.retro_set_environment(self._env)
        L.retro_set_video_refresh(self._video)
        L.retro_set_audio_sample(self._audio1)
        L.retro_set_audio_sample_batch(self._audiob)
        L.retro_set_input_poll(self._poll)
        L.retro_set_input_state(self._state)
        L.retro_init()
        self._info = retro_game_info(os.path.abspath(content).encode(), None, 0, None) if content else None
        if not L.retro_load_game(C.byref(self._info) if self._info else None):
            raise RuntimeError(f'the core refused {content}')
        if reset: L.retro_reset()             # a restart (the aux pointer then is stale)
        L.retro_get_memory_data.restype = C.c_void_p
        self.ram = (C.c_uint8 * 0x10000).from_address(L.retro_get_memory_data(2))   # RETRO_MEMORY_SYSTEM_RAM
        self.aux = self.maps.get('AuxRAM')
        self.frames = 0

    def pc(self):
        """The 6502's program counter (AppleWin's regs: a, x, y, ps, pc)."""
        r = C.addressof(C.c_uint8.in_dll(self.lib, 'regs'))
        return C.c_uint16.from_address(r + 4).value

    def run_cycles(self, n):
        """Run about n cycles more (a frame at a time)."""
        cyc = C.c_uint64.in_dll(self.lib, 'g_nCumulativeCycles')
        end = cyc.value + n
        while cyc.value < end: self.run(1)

    def cycles(self): return C.c_uint64.in_dll(self.lib, 'g_nCumulativeCycles').value

    def step(self, n):
        """Run about n CPU cycles, as the frontend's frame does in its 1 ms batches (CommonFrame::Execute), for a
        profile at a finer grain than a frame (tools/apple2_profile.py); the picture is not presented."""
        L = self.lib
        if not hasattr(self, '_cpu'):
            self._cpu = getattr(L, '_Z10CpuExecutejb'); self._cpu.restype = C.c_uint32
            self._cpu.argtypes = [C.c_uint32, C.c_bool]
            self._cpf = getattr(L, '_Z22NTSC_GetCyclesPerFramev'); self._cpf.restype = C.c_uint32
            self._ctf = C.c_uint32.in_dll(L, 'g_dwCyclesThisFrame')
        done = self._cpu(n, True)
        self._ctf.value = (self._ctf.value + done) % self._cpf()
        return done

    def cpu_view(self):
        """The 64 KB the 6502 sees now (AppleWin's mem: main RAM as switched, the language card's bank in), to read
        and write between frames without a sync (writes to self.ram reach the emulator only where its frontend copies
        them back, which the FujiNet fork's does not)."""
        p = C.c_void_p.in_dll(self.lib, 'mem').value
        return (C.c_uint8 * 0x10000).from_address(p)

    def sync(self):
        """Main memory as the CPU sees it now, after step() (a frame brings it up to date by itself): the
        emulator's dirty pages back to the image self.ram shows (MemGetBankPtr(0, true))."""
        f = getattr(self.lib, '_Z13MemGetBankPtrjb'); f.restype = C.c_void_p; f.argtypes = [C.c_uint, C.c_bool]
        f(0, True)

    def _s(self, s):
        b = self._strings.get(s)
        if b is None: b = self._strings[s] = C.create_string_buffer(s.encode())
        return b

    def _environment(self, cmd, data):
        if cmd in (ENV_GET_SYSTEM_DIRECTORY, ENV_GET_SAVE_DIRECTORY):
            C.cast(data, C.POINTER(C.c_void_p))[0] = C.cast(self._s(self.workdir), C.c_void_p).value
            return True
        if cmd == ENV_SET_PIXEL_FORMAT: return C.cast(data, C.POINTER(C.c_int))[0] == 1   # XRGB8888
        if cmd == ENV_GET_VARIABLE:
            v = C.cast(data, C.POINTER(retro_variable))[0]
            val = self.opts.get(v.key.decode())
            if val is None: return False
            C.cast(data, C.POINTER(C.c_void_p))[1] = C.cast(self._s(val), C.c_void_p).value
            return True
        if cmd == ENV_GET_VARIABLE_UPDATE:
            C.cast(data, C.POINTER(C.c_bool))[0] = False
            return True
        if cmd == ENV_SET_KEYBOARD_CALLBACK:
            self.keyboard = KEYBOARD_CB(C.cast(data, C.POINTER(C.c_void_p))[0])   # (the struct is the core's stack: the address copied)
            return True
        if cmd == ENV_SET_MEMORY_MAPS:
            m = C.cast(data, C.POINTER(retro_memory_map))[0]
            for i in range(m.num_descriptors):
                d = m.descriptors[i]
                self.maps[d.addrspace.decode()] = (C.c_uint8 * d.len).from_address(d.ptr)
            return True
        if cmd == ENV_GET_CORE_OPTIONS_VERSION:
            C.cast(data, C.POINTER(C.c_uint))[0] = 0          # the plain variables (GET_VARIABLE)
            return True
        return False

    def _video_refresh(self, data, w, h, pitch):
        if data:
            self.fw, self.fh, self.fpitch = w, h, pitch
            self.frame = C.string_at(data, pitch * h)

    def _audio_batch(self, data, frames):
        self.audio += frames
        return frames

    def _input_state(self, port, device, index, id_):
        if device == 1 and port < 2: return 1 if id_ in self.joy[port] else 0
        return 0

    def run(self, n=1):
        for _ in range(n):
            self.lib.retro_run()
            self.frames += 1

    def _code(self, k):
        if k in RETROK: return RETROK[k], (RETROK[k] if k in ('SPACE', 'RETURN', 'ESCAPE') else 0)
        return ord(k.lower()), ord(k)

    def key_down(self, k, mods=0): self.keyboard(True, *self._code(k), mods)

    def key_up(self, k, mods=0): self.keyboard(False, *self._code(k), mods)

    def key(self, k, frames=2, mods=0):
        """A key press: a character, or a RETROK name ('LEFT', 'RETURN', ...); held for frames, then released."""
        self.key_down(k, mods); self.run(frames); self.key_up(k, mods)

    def peek16(self, a): return self.ram[a] | self.ram[a + 1] << 8

    def screenshot(self, path):
        from PIL import Image
        im = Image.frombuffer('RGBX', (self.fw, self.fh), self.frame, 'raw', 'BGRX', self.fpitch, 1).convert('RGB')
        im.save(path)
        return im

    def close(self):
        self.lib.retro_unload_game()
        self.lib.retro_deinit()


if __name__ == '__main__':
    a = AppleWin(content=sys.argv[1] if sys.argv[1] != '-' else None)
    a.run(int(sys.argv[3]) if len(sys.argv) > 3 else 120)
    a.screenshot(sys.argv[2])
    print(f'{a.frames} frames, {a.fw}x{a.fh}, audio {a.audio} samples')
