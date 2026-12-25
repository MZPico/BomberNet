#!/usr/bin/env python3
"""openMSX for the MSX build's tests: BOMBER.COM on an MSX-DOS 1 boot disk (a
folder openMSX shows as drive A: MSXDOS.SYS and COMMAND.COM from Nextor's
tools, which carry the MSX-DOS 1 system files, an AUTOEXEC.BAT that starts
BOMBER), a C-BIOS machine with a disk drive, headless, driven by a Tcl
script; and the screen rendered from a VRAM dump (no renderer needed).

  OPENMSX      the binary (default: ~/src/openmsx's staticbindist)
  MSXDOS_FILES the folder with MSXDOS.SYS and COMMAND.COM (default ~/src/nextor/tools)

  tools/openmsx.py shot COM PNG [SECONDS]   the screen SECONDS (default 15) of MSX time after the boot
"""
import os, shutil, subprocess, sys, tempfile

OPENMSX = os.path.expanduser(os.environ.get('OPENMSX', '~/src/openmsx/derived/x86_64-linux-opt-3rd/bindist/install/bin/openmsx'))
MSXDOS_FILES = os.path.expanduser(os.environ.get('MSXDOS_FILES', '~/src/nextor/tools'))
# the TMS9918's colours (openMSX's palette, near enough)
PALETTE = [(0, 0, 0), (0, 0, 0), (33, 200, 66), (94, 220, 120), (84, 85, 237), (125, 118, 252), (212, 82, 77),
           (66, 235, 245), (252, 85, 84), (255, 121, 120), (212, 193, 84), (230, 206, 128), (33, 176, 59),
           (201, 91, 186), (204, 204, 204), (255, 255, 255)]


def boot_disk(com, folder):
    """the folder openMSX shows as the boot disk"""
    os.makedirs(folder, exist_ok=True)
    for f in ('MSXDOS.SYS', 'COMMAND.COM'):
        shutil.copy(os.path.join(MSXDOS_FILES, f), folder)
    shutil.copy(com, os.path.join(folder, 'BOMBER.COM'))
    open(os.path.join(folder, 'AUTOEXEC.BAT'), 'wb').write(b'BOMBER\r\n')
    return folder


def run(tcl, com, machine='C-BIOS_MSX1_EU_DISK', timeout=1800):
    """run openMSX with the Tcl script (which ends with exit) on a boot disk with com"""
    tmp = tempfile.mkdtemp(prefix='openmsx')
    disk = boot_disk(com, os.path.join(tmp, 'disk'))
    script = os.path.join(tmp, 'run.tcl')
    open(script, 'w').write('set renderer none\nset throttle off\nset mute on\n' + tcl)
    env = dict(os.environ, SDL_AUDIODRIVER='dummy', SDL_VIDEODRIVER='dummy')
    env.pop('WAYLAND_DISPLAY', None)
    env.setdefault('OPENMSX_SYSTEM_DATA', os.path.join(os.path.dirname(os.path.dirname(OPENMSX)), 'share'))
    p = subprocess.run(['nice', '-n', '19', OPENMSX, '-machine', machine, '-diska', disk, '-script', script],
                       env=env, capture_output=True, text=True, timeout=timeout)
    return p, tmp


def screen2_png(vram, path, scale=2):
    """a SCREEN 2 picture from a 16 KB VRAM dump (patterns 0000h, names 1800h, colours 2000h)"""
    from PIL import Image
    img = Image.new('RGB', (256, 192)); px = img.load()
    for y in range(192):
        for cx in range(32):
            name = vram[0x1800 + (y >> 3) * 32 + cx]
            a = ((y >> 6) << 11) + name * 8 + (y & 7)
            p, c = vram[a], vram[0x2000 + a]
            fg, bg = PALETTE[c >> 4], PALETTE[c & 15]
            for i in range(8):
                px[cx * 8 + i, y] = fg if (p >> (7 - i)) & 1 else bg
    img.resize((256 * scale, 192 * scale), Image.NEAREST).save(path)


if __name__ == '__main__' and sys.argv[1:2] == ['shot']:
    com, png = sys.argv[2], sys.argv[3]
    secs = float(sys.argv[4]) if len(sys.argv) > 4 else 15
    out = os.path.join(tempfile.mkdtemp(prefix='openmsx_shot'), 'vram.bin')
    run(f'after time {secs} {{ set o [open {{{out}}} w]; fconfigure $o -translation binary; '
        f'puts -nonewline $o [debug read_block VRAM 0 0x4000]; close $o; exit }}', com)
    screen2_png(open(out, 'rb').read(), png)
    print('screenshot:', png)
