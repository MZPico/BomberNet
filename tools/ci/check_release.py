#!/usr/bin/env python3
"""Check a release's files, their containers read back by tools of their own, without tools/set_relay.py's parsers.

  tools/ci/check_release.py DIR HOST:PORT

DIR holds one set of release files (bombernet-VERSION-*: the release workflow's names); every file with a relay
field must name HOST:PORT. Each container is read by a tool of its own (env XDFTOOL: amitools' xdftool, C1541:
VICE's c1541; mtools and fsck.fat from PATH) or by a reader written here, separately from set_relay.py:
  .tap        every block's XOR checksum, the blocks end at the file's end, each ROM header's length is its block's
  .xex        the segments (FFFF, start <= end) end at the file's end
  .mzf        the header's length is the file's
  .adf        xdftool reads the file bomber (it checks every block's checksum); it is the plain Amiga file
  .d64        c1541 reads BOMBERNET; it is the .prg
  .st, .img   fsck.fat -n finds nothing wrong (but the volume label, which make_st_disk.py keeps in the root only);
              mtools copies AUTO/BOMBER.PRG, BOMBER.EXE out; it is the .prg, the .exe
  .ssd        the DFS catalogue (a reader here): the files apart, !BOOT's commands naming files on the disc; its
              BOMBER holds the relay (the disc itself is checked byte for byte against its build by release.yml)
  .dsk        the CP/M directory (an AMSDOS disk, a reader here) gives the file; its AMSDOS header's checksum and
              length hold; it is the .cpc (but the name in the header: the disk's BOMBER, the .cpc's BOMBER.CPC)
  web.zip     its CRCs (zipfile), the three files in it
  .po         (the Apple II) 1600 blocks of 512; block 0 the boot block, its segment table (blocks, page; a 0 ends
              it) within the image, the first segment the program at $4000 (the relay field in it)
  picopad.zip unzip -t (Info-ZIP) passes; it holds GAME/BOMBER.UF2, .TXT, .BMP (unzip -p takes them out); the UF2's
              blocks (a reader here): their magics, numbered 0..n-1 of n, the RP2040's family, 256 bytes each, no
              address twice; the flash image they make starts at 10000000h with the Boot3 loader, the application at
              10008000h with "PPAD" at word 48, its length the rest of the image, its CRC-32/MPEG-2 right; the BMP
              160 x 120, 16 bits; the relay field in the application
and in each program (the plain files, the TAP blocks) the marker BNRELAY is there once, followed by the host
(0-padded) and the port (high byte first for the 68000's: the Amiga, the ST).
"""
import os, re, subprocess, sys, tempfile, zipfile

MARK, HOST = b'BNRELAY\0', 46
BIG = ('-amiga', '-amiga.adf', '-atari-st.prg', '-atari-st.st')


class Bad(Exception):
    pass


def field(name, data, want):
    """the relay in a program's bytes: once, as want"""
    k = data.find(MARK)
    if k < 0: raise Bad('no relay field')
    if data.find(MARK, k + 1) >= 0: raise Bad('the relay field twice')
    if len(data) < k + 10 + HOST: raise Bad('the relay field is cut short')
    host = data[k + 8:k + 8 + HOST]
    h = host.split(b'\0')[0]
    if host[len(h):].strip(b'\0'): raise Bad(f'bytes after the host {h!r} in its field')
    port = int.from_bytes(data[k + 8 + HOST:k + 10 + HOST], 'big' if name.endswith(BIG) else 'little')
    got = f'{h.decode("ascii", "replace")}:{port}'
    if got != want: raise Bad(f'the relay is {got}, not {want}')
    return got


def tap(d):
    """the data of the blocks, after their checks"""
    out, i, hdr = [], 0, None
    while i < len(d):
        if i + 2 > len(d): raise Bad('a stray byte at the end')
        n = d[i] | d[i + 1] << 8
        b = d[i + 2:i + 2 + n]
        if n < 2 or len(b) != n: raise Bad(f'the block at {i} runs past the end')
        x = 0
        for v in b: x ^= v
        if x: raise Bad(f'the block at {i}: its checksum is wrong')
        if hdr is not None and b[0] == 0: raise Bad(f'the block at {i}: a header, but the one before has no block')
        if hdr is not None and hdr != n - 2: raise Bad(f'the block at {i}: {n - 2} bytes, its header says {hdr}')
        hdr = (b[12] | b[13] << 8) if b[0] == 0 and n == 19 else None
        out.append(bytes(b[1:-1]))
        i += 2 + n
    if hdr is not None: raise Bad('a header without its block')
    return out


def xex(d):
    i, segs = 0, []
    while i < len(d):
        if d[i:i + 2] == b'\xff\xff': i += 2
        if i + 4 > len(d): raise Bad(f'a cut segment header at {i}')
        a, e = d[i] | d[i + 1] << 8, d[i + 2] | d[i + 3] << 8
        if e < a or i + 5 + e - a > len(d): raise Bad(f'the segment at {i} ({a:04x}-{e:04x}) is wrong or cut')
        segs.append(d[i + 4:i + 5 + e - a])
        i += 5 + e - a
    if not d.startswith(b'\xff\xff'): raise Bad('no FFFF at the start')
    return segs


def dfs(d):
    """an Acorn DFS disc (.ssd, one side), read on its own: the catalogue in sectors 0 and 1 (the title, the
    entries' names in $, their load, exec and length, their start sectors), the files lying apart in the disc's
    sectors, after the catalogue, in the order the catalogue lists them (the last file first); !BOOT *EXEC'd
    (option 3), every file it names there. Returns {name: (load, exec, data)}"""
    if len(d) % 256 or len(d) < 512: raise Bad(f'{len(d)} bytes: not whole sectors')
    c0, c1 = d[:256], d[256:512]
    if c1[5] % 8 or c1[5] > 31 * 8: raise Bad(f'the catalogue says {c1[5]} bytes of entries')
    sectors = (c1[6] & 3) << 8 | c1[7]
    if sectors * 256 != len(d): raise Bad(f'the catalogue says {sectors} sectors, the image has {len(d) // 256}')
    if c1[6] >> 4 & 3 != 3: raise Bad(f'boot option {c1[6] >> 4 & 3}, not 3 (*EXEC !BOOT)')
    files, below = {}, sectors
    for i in range(c1[5] // 8):
        e, a = c0[8 + 8 * i:16 + 8 * i], c1[8 + 8 * i:16 + 8 * i]
        name, dirc = bytes(e[:7]).rstrip(b' ').decode('ascii'), chr(e[7] & 0x7f)
        if dirc != '$' or not name.isprintable(): raise Bad(f'entry {i}: {dirc}.{name!r}')
        hi = lambda sh: (a[6] >> sh) & 3
        load, exe = a[0] | a[1] << 8 | hi(2) << 16, a[2] | a[3] << 8 | hi(6) << 16
        length, start = a[4] | a[5] << 8 | hi(4) << 16, (a[6] & 3) << 8 | a[7]
        end = start + (length + 255) // 256
        if start < 2 or end > below: raise Bad(f'{name}: sectors {start}-{end - 1} overlap the next file or the catalogue')
        below = start
        if name in files: raise Bad(f'{name} twice')
        files[name] = (load, exe, d[start * 256:start * 256 + length])
    if '!BOOT' not in files: raise Bad('no !BOOT')
    for cmd in files['!BOOT'][2].decode('ascii').split('\r'):
        w = cmd.split()
        if not w: continue
        if len(w) < 2: raise Bad(f'!BOOT: {cmd!r}')
        if w[0] not in ('*SRLOAD', '*RUN'): raise Bad(f'!BOOT: {cmd!r}')
        if w[1] not in files: raise Bad(f'!BOOT names {w[1]}, not on the disc')
        if w[0] == '*RUN' and files[w[1]][1] & 0xffff != files[w[1]][0] & 0xffff: raise Bad(f'{w[1]}: it runs elsewhere than it loads')
    return files


def amsdos(d):
    """the first file of an AMSDOS disk (.dsk, standard or extended), from its CP/M directory"""
    ext = d.startswith(b'EXTENDED CPC DSK')
    if not ext and not d.startswith(b'MV - CPC'): raise Bad('not a DSK image')
    ntr, nsd = d[0x30], d[0x31]
    sectors, pos = {}, 0x100                                   # (track, sector id): bytes
    for t in range(ntr * nsd):
        size = d[0x34 + t] * 256 if ext else d[0x32] | d[0x33] << 8
        if not size: continue
        if d[pos:pos + 10] != b'Track-Info': raise Bad(f'track {t}: no Track-Info')
        at = pos + 0x100
        for k in range(d[pos + 0x15]):
            e = d[pos + 0x18 + 8 * k:pos + 0x20 + 8 * k]
            ln = (e[6] | e[7] << 8) if ext else 128 << d[pos + 0x14]
            sectors[(e[0], e[2])] = d[at:at + ln]
            at += ln
        pos += size
    first = min(r for (c, r) in sectors if c == 0)
    off = {0xc1: 0, 0x41: 2, 0x01: 1}.get(first)              # data, system, IBM format: the reserved tracks
    if off is None: raise Bad(f'an unknown format (first sector {first:02x})')
    per = len([1 for (c, r) in sectors if c == 0])
    def rec(n):                                                # a 512-byte sector by its number after the reserved tracks
        s = sectors.get((off + n // per, first + n % per))
        if s is None or len(s) != 512: raise Bad(f'sector {n} after the reserved tracks is missing')
        return s
    dirb = b''.join(rec(i) for i in range(4))                  # 64 entries
    ents = {}
    for i in range(64):
        e = dirb[32 * i:32 * i + 32]
        if e[0] > 15: continue
        name = bytes(e[1:9]).rstrip() + b'.' + bytes(c & 0x7f for c in e[9:12]).rstrip()
        ents.setdefault(name, []).append((e[12] + 32 * e[14], e[15], list(e[16:32])))
    if len(ents) != 1: raise Bad(f'{len(ents)} files on the disk, not one: {list(ents)}')
    name, exts = next(iter(ents.items()))
    data, used = b'', set()
    for k, (n, rc, blocks) in enumerate(sorted(exts)):
        if n != k: raise Bad(f'{name}: extent {k} missing')
        part = b''
        for blk in blocks:
            if not blk: break
            if blk < 2 or blk in used: raise Bad(f'{name}: block {blk} is the directory or used twice')
            used.add(blk)
            part += rec(2 * blk) + rec(2 * blk + 1)
        if len(part) < rc * 128: raise Bad(f'{name}: extent {n} has {rc} records, its blocks fewer')
        data += part[:rc * 128]
    h = data[:128]
    if (sum(h[:67]) & 0xffff) != h[67] | h[68] << 8: raise Bad(f'{name}: the AMSDOS header checksum is wrong')
    size = h[64] | h[65] << 8 | h[66] << 16
    if size + 128 > len(data): raise Bad(f'{name}: its header says {size} bytes, the disk has {len(data) - 128}')
    return name.decode(), data[:size + 128]


def run(*cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode: raise Bad(f'{" ".join(cmd)}: exit {r.returncode}: {(r.stdout + r.stderr).strip()[-400:]}')
    return r.stdout + r.stderr


def fat(path):
    """fsck.fat -n: nothing wrong but the label (exit 1 for that alone)"""
    r = subprocess.run(['fsck.fat', '-n', path], capture_output=True, text=True)
    out = [l for l in (r.stdout + r.stderr).splitlines()
           if l.strip() and not l.startswith('fsck.fat ') and 'Leaving filesystem unchanged' not in l
           and not re.match(r"\s*(Volume label '.*' stored in root directory and label '.*' stored in boot sector and different\.|Auto-copying volume label from root directory to boot sector\.)$", l)
           and not re.match(r'.*: \d+ files, \d+/\d+ clusters$', l)]
    if r.returncode not in (0, 1) or out: raise Bad('fsck.fat: ' + ' / '.join(out or [f'exit {r.returncode}']))


def po(d):
    """the Apple II's self-booting disk (c/platform/apple2/boot.s): the program, its first segment"""
    if len(d) != 1600 * 512: raise Bad(f'{len(d)} bytes, not 1600 blocks of 512')
    if d[0] != 1 or d[1] != 0x4C: raise Bad('block 0 is not the boot block (01, JMP)')
    segs, k = [], 4
    while d[k]:
        segs.append((d[k], d[k + 1])); k += 2
        if len(segs) > 4: raise Bad('more than 4 segments')
    if not segs or segs[0][1] != 0x40: raise Bad(f'the segments {segs}: the first is not the program at $4000')
    if 1 + sum(n for n, _ in segs) > 255: raise Bad('the segments pass block 255')
    return segs, d[512:512 + segs[0][0] * 512]


def crc_mpeg2(data):
    """CRC-32/MPEG-2 (poly 04C11DB7h, no reflection, init FFFFFFFFh, no final XOR): a table, unlike set_relay.py's"""
    t = []
    for i in range(256):
        c = i << 24
        for _ in range(8): c = ((c << 1) ^ 0x04c11db7) & 0xffffffff if c & 0x80000000 else (c << 1) & 0xffffffff
        t.append(c)
    c = 0xffffffff
    for b in data: c = ((c << 8) & 0xffffffff) ^ t[((c >> 24) ^ b) & 0xff]
    return c


def uf2(d):
    """the Picopad's UF2: (the flash image from its lowest address, that address)"""
    if not d or len(d) % 512: raise Bad('not whole 512-byte blocks')
    n, mem = len(d) // 512, {}
    for i in range(n):
        b = d[i * 512:(i + 1) * 512]
        m0, m1, flags, addr, size, no, total, fam = (int.from_bytes(b[k:k + 4], 'little') for k in range(0, 32, 4))
        if (m0, m1, int.from_bytes(b[508:], 'little')) != (0x0a324655, 0x9e5d5157, 0x0ab16f30): raise Bad(f'block {i}: its magics')
        if (no, total) != (i, n): raise Bad(f'block {i}: numbered {no} of {total}, not {i} of {n}')
        if not flags & 0x2000 or fam != 0xe48bff56: raise Bad(f'block {i}: not the RP2040 family')
        if size != 256 or addr % 256: raise Bad(f'block {i}: {size} bytes at {addr:x}')
        if addr in mem: raise Bad(f'block {i}: {addr:x} twice')
        mem[addr] = b[32:32 + 256]
    lo, hi = min(mem), max(mem) + 256
    if len(mem) * 256 != hi - lo: raise Bad(f'gaps between {lo:x} and {hi:x}')
    return b''.join(mem[a] for a in range(lo, hi, 256)), lo


def picopad(p, want):
    run('unzip', '-tq', p)
    names = sorted(subprocess.run(['unzip', '-Z1', p], capture_output=True, text=True, check=True).stdout.split())
    if names != ['GAME/BOMBER.BMP', 'GAME/BOMBER.TXT', 'GAME/BOMBER.UF2']: raise Bad(f'the zip holds {names}')
    get = lambda n: subprocess.run(['unzip', '-p', p, n], capture_output=True, check=True).stdout
    img, lo = uf2(get('GAME/BOMBER.UF2'))
    if lo != 0x10000000 or len(img) <= 0x8000 + 51 * 4: raise Bad(f'the image from {lo:x}, {len(img)} bytes: no loader and application')
    app = img[0x8000:]
    if app[48 * 4:49 * 4] != b'PPAD': raise Bad('no PPAD at the application\'s word 48')
    n, crc = int.from_bytes(app[49 * 4:50 * 4], 'little'), int.from_bytes(app[50 * 4:51 * 4], 'little')
    if not 0 <= len(app) - 51 * 4 - n < 256: raise Bad(f'its header says {n} bytes, the image has {len(app) - 51 * 4} (blocks of 256)')
    if crc_mpeg2(app[51 * 4:51 * 4 + n]) != crc: raise Bad('the application\'s CRC is wrong')
    bmp = get('GAME/BOMBER.BMP')
    if bmp[:2] != b'BM' or int.from_bytes(bmp[18:22], 'little') != 160 or int.from_bytes(bmp[22:26], 'little', signed=True) != -120 \
            or int.from_bytes(bmp[28:30], 'little') != 16: raise Bad('BOMBER.BMP is not 160 x 120, 16 bits, top-down')
    return f'unzip -t, its 3 files; {len(img) // 256} UF2 blocks, the Boot3 header (length, CRC); ' + field('-picopad.zip', app, want)


def main(dirname, want):
    files = sorted(f for f in os.listdir(dirname) if f.startswith('bombernet-'))
    expect = ['-mz800.mzf', '-zx-spectrum-48k.tap', '-zx-spectrum-128k-esp01.tap', '-amstrad-cpc.dsk',
              '-amstrad-cpc.cpc', '-atari-xl.xex', '-c64.prg', '-c64.d64', '-amiga', '-amiga.adf', '-atari-st.prg',
              '-atari-st.st', '-pc-dos.exe', '-pc-dos.img', '-bbc-master.ssd', '-web.zip', '-apple2.po', '-picopad.zip', '-msx.com']
    by, extra = {}, []                                         # '-c64.prg': its file
    for f in files:
        s = [s for s in expect if f.endswith(s)]
        if len(s) == 1 and s[0] not in by: by[s[0]] = f
        else: extra.append(f)
    rd = lambda s: open(os.path.join(dirname, by[s]), 'rb').read()
    missing = [s for s in expect if s not in by]
    if missing: print(f'::error::{dirname}: missing {missing} (there: {files})'); return 1
    tmp = tempfile.mkdtemp()
    env = dict(os.environ, MTOOLS_SKIP_CHECK='1')
    def same(what, data, s):
        if data != rd(s): raise Bad(f'{what} is not {by[s]} ({len(data)} and {len(rd(s))} bytes)')
    def mzf():
        d = rd('-mz800.mzf')
        if d[0] != 1 or len(d) - 128 != d[0x12] | d[0x13] << 8: raise Bad("not an MZF program, or its header's length is not the file's")
        return "its header; no relay field (its card's)"
    def web(p):
        with zipfile.ZipFile(p) as z:
            bad = z.testzip()
            if bad: raise Bad(f'{bad}: its CRC is wrong')
            names = sorted(z.namelist())
        if names != ['bombernet.html', 'bombernet.js', 'bombernet.wasm']: raise Bad(f'the zip holds {names}')
        return 'its CRCs; no relay field (its site\'s)'
    def adf():
        out = os.path.join(tmp, 'adf.bomber')
        run(os.environ.get('XDFTOOL', 'xdftool'), os.path.join(dirname, by['-amiga.adf']), 'read', 'bomber', out)
        same('the ADF\'s bomber', open(out, 'rb').read(), '-amiga')
        return 'xdftool read bomber (block checksums), = the Amiga file; ' + field('-amiga.adf', open(out, 'rb').read(), want)
    def d64():
        out = os.path.join(tmp, 'd64.prg')
        run(os.environ.get('C1541', 'c1541'), '-attach', os.path.join(dirname, by['-c64.d64']), '-read', 'bombernet', out)
        same('the D64\'s bombernet', open(out, 'rb').read(), '-c64.prg')
        return 'c1541 -read bombernet, = the .prg; ' + field('-c64.d64', open(out, 'rb').read(), want)
    def fat12(s, inside, plain):
        p, out = os.path.join(dirname, by[s]), os.path.join(tmp, s + '.out')
        fat(p)
        run('mcopy', '-n', '-i', p, '::' + inside, out, env=env)
        same(f'{inside} on {by[s]}', open(out, 'rb').read(), plain)
        return f'fsck.fat -n, mcopy {inside}, = the {plain[1:]}; ' + field(s, open(out, 'rb').read(), want)
    def dsk():
        name, data = amsdos(rd('-amstrad-cpc.dsk'))
        cpc = rd('-amstrad-cpc.cpc')                           # the same file but the name in its header (the disk's
        if (sum(cpc[:67]) & 0xffff) != cpc[67] | cpc[68] << 8:  # has none: BOMBER), so its checksum
            raise Bad(f"{by['-amstrad-cpc.cpc']}: the AMSDOS header checksum is wrong")
        if data[12:67] + data[128:] != cpc[12:67] + cpc[128:]:
            raise Bad(f"the disk's {name} is not {by['-amstrad-cpc.cpc']} (but the name in the header)")
        return f'its CP/M directory, {name}, its AMSDOS header, = the .cpc; ' + field('-amstrad-cpc.dsk', data, want)
    checks = {'-mz800.mzf': mzf, '-web.zip': lambda: web(os.path.join(dirname, by['-web.zip'])),
              '-picopad.zip': lambda: picopad(os.path.join(dirname, by['-picopad.zip']), want)}
    for s in ('-zx-spectrum-48k.tap', '-zx-spectrum-128k-esp01.tap'):
        checks[s] = (lambda s: lambda: f'{len(tap(rd(s)))} blocks, their checksums; ' + field(s, b'\1'.join(tap(rd(s))), want))(s)
    checks['-apple2.po'] = lambda: f'{len(po(rd("-apple2.po"))[0])} segments; ' + field('-apple2.po', po(rd('-apple2.po'))[1], want)
    checks['-atari-xl.xex'] = lambda: f'{len(xex(rd("-atari-xl.xex")))} segments; ' + field('-atari-xl.xex', b'\1'.join(xex(rd('-atari-xl.xex'))), want)
    for s in ('-amstrad-cpc.cpc', '-c64.prg', '-amiga', '-atari-st.prg', '-pc-dos.exe', '-msx.com'):
        checks[s] = (lambda s: lambda: field(s, rd(s), want))(s)
    def ssd():
        files = dfs(rd('-bbc-master.ssd'))
        load, _, data = files.get('BOMBER', (0, 0, b''))
        if not data: raise Bad('no BOMBER on the disc')
        return f'its catalogue ({", ".join(files)}), !BOOT; BOMBER at {load & 0xffff:04X}h, ' + field('-bbc-master.ssd', data, want)
    checks['-bbc-master.ssd'] = ssd
    checks.update({'-amiga.adf': adf, '-c64.d64': d64, '-amstrad-cpc.dsk': dsk,
                   '-atari-st.st': lambda: fat12('-atari-st.st', 'AUTO/BOMBER.PRG', '-atari-st.prg'),
                   '-pc-dos.img': lambda: fat12('-pc-dos.img', 'BOMBER.EXE', '-pc-dos.exe')})
    rc = 0
    for s in expect:
        try:
            print(f'{by[s]}: ok: {checks[s]()}')
        except (Bad, OSError, zipfile.BadZipFile) as e:
            print(f'::error::{dirname}/{by[s]}: {e}'); rc = 1
    if extra: print(f'::error::{dirname}: files no check knows: {extra}'); rc = 1
    return rc


if __name__ == '__main__':
    if len(sys.argv) != 3: print(__doc__); sys.exit(2)
    sys.exit(main(*sys.argv[1:]))
