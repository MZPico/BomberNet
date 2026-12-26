#!/usr/bin/env python3
"""Point a BomberNet release file at another relay (relay/relay.py on a LAN):
the Spectrum, CPC and Atari builds keep the relay behind the marker BNRELAY
(net_relay_cfg in c/common/netdev_soft.c: the host in 46 bytes, 0-padded,
then the port, 16 bits little-endian); this rewrites it.

  tools/set_relay.py FILE... HOST[:PORT]      PORT 8765 when left out (relay.py's WebSocket)
  tools/set_relay.py FILE...                  show the relay of each file
  tools/set_relay.py FILE... api.mzpico.com:80   back to the production relay

Files: .tap (ZX Spectrum; the block checksum is redone), .dsk (CPC disk image,
standard or extended; the field may cross sectors), .cpc (an AMSDOS file),
.xex (Atari), .po (the Apple II's disk: the program is plain in it), .prg and .d64 (C64; on the disk the file BOMBERNET, or its
first program, whose sector chain the field may cross), an AmigaOS
executable and .adf (an OFS disk with the file bomber; the port's bytes in
the 68000's order), the Atari ST's .PRG and .st (a FAT12 floppy image with
BOMBER.PRG in its root or a folder, AUTO; big-endian too), the PC's BOMBER.EXE and
.img (its FAT12 floppy, the program in the root; the PC also takes /RELAY=), the BBC Master's .ssd (an Acorn DFS
disc: the file BOMBER, found in its catalogue), the Picopad's .uf2 (the field in the flash image the blocks
hold, which it may cross; with the Boot3 loader's application header at 10008000h its CRC is redone) and its
release .zip (GAME/BOMBER.UF2 in it so patched, the zip written again as tools/build_picopad.py --zip writes
it). The MZ-800 takes its relay from its card: mzpico.ini
([cloud] net_relay, net_port) on an MZPico, /unicard/network.cfg on a Unicard.
"""
import io, os, struct, sys, zipfile

MARK = b'BNRELAY\0'
FIELD = 56                               # the marker (8), the host (46), the port (2)
HOST = 46


def tap_map(d):
    """the TAP's block contents as one stream: (file offset of each byte), and a fix-up for the checksums"""
    offs, blocks, i = [], [], 0
    while i + 2 <= len(d):
        n = d[i] | d[i + 1] << 8
        blocks.append((i + 2, n))                    # flag, data, checksum
        offs += range(i + 3, i + 1 + n)              # the data only
        i += 2 + n

    def fix(b):
        for start, n in blocks:
            x = 0
            for v in b[start:start + n - 1]: x ^= v
            b[start + n - 1] = x
    return offs, fix


def dsk_map(d):
    """the disk's sectors in logical order (track, side, sector id) as one stream"""
    ext = d.startswith(b'EXTENDED')
    if not ext and not d.startswith(b'MV - CPC'): raise ValueError('not a DSK image')
    tracks, sides = d[0x30], d[0x31]
    pos, secs = 0x100, []
    for t in range(tracks * sides):
        size = d[0x34 + t] * 256 if ext else d[0x32] | d[0x33] << 8
        if not size: continue
        h = d[pos:pos + 0x100]
        if not h.startswith(b'Track-Info'): raise ValueError(f'track {t}: no Track-Info')
        data = pos + 0x100
        for k in range(h[0x15]):
            c, s_, r, n = h[0x18 + 8 * k:0x1c + 8 * k]
            ln = (h[0x1e + 8 * k] | h[0x1f + 8 * k] << 8) if ext else 128 << h[0x14]
            secs.append(((c, s_, r), data, ln))
            data += ln
        pos += size
    offs = []
    for _, start, ln in sorted(secs): offs += range(start, start + ln)
    return offs, None


def d64_map(d, name=b'BOMBERNET'):
    """the data bytes of the disk's file called name (or its first program) in order: the
    sector chain from the directory (track 18); a sector holds 254 bytes after its link"""
    spt = [21] * 17 + [19] * 7 + [18] * 6 + [17] * 5          # sectors a track, tracks 1-35
    if len(d) < 174848 or len(d) > 175531 + 683: raise ValueError('not a 35-track D64 image')
    first = [0]
    for n in spt: first.append(first[-1] + n)
    sec = lambda t, s_: (first[t - 1] + s_) * 256
    chain, t, s_ = [], 18, 1                                    # the directory
    while t:
        at = sec(t, s_)
        for e in range(8):
            entry = d[at + 32 * e:at + 32 * (e + 1)]
            if entry[2] & 7 == 2 and entry[2] & 0x80:           # a closed PRG
                fname = entry[5:21].rstrip(b'\xa0')
                if fname == name or not chain: chain = [(entry[3], entry[4])]
                if fname == name: break
        else:
            t, s_ = d[at], d[at + 1]
            continue
        break
    if not chain: raise ValueError('no program on the disk')
    offs, t, s_ = [], chain[0][0], chain[0][1]
    while t:
        at = sec(t, s_)
        nt, ns = d[at], d[at + 1]
        offs += range(at + 2, at + 2 + (254 if nt else ns - 1))
        t, s_ = nt, ns
    return offs, None


def xex_map(d):
    """the segments' contents in file order; each byte also by its address, to check the field is contiguous"""
    offs, addrs, i = [], [], 0
    while i + 4 <= len(d):
        if d[i] == 0xff and d[i + 1] == 0xff: i += 2; continue
        a, e = d[i] | d[i + 1] << 8, d[i + 2] | d[i + 3] << 8
        offs += range(i + 4, i + 5 + e - a); addrs += range(a, e + 1)
        i += 5 + e - a
    return offs, addrs


def adf_map(d, name=b'bomber'):
    """the data bytes of the OFS disk's file called name, in order: the file header
    from the root block's hash table, then the data blocks' chain; each holds 488
    bytes after a 24-byte header whose checksum (every long of the block sums
    to zero) is redone after the patch"""
    if len(d) != 901120 or d[:3] != b'DOS': raise ValueError('not an ADF (880 KB, DOS)')
    if d[3] & 1: raise ValueError('an FFS disk: only OFS disks are patched')
    be = lambda at: int.from_bytes(d[at:at + 4], 'big')
    h = len(name)
    for c in name.upper(): h = (h * 13 + c) & 0x7ff
    blk = be(880 * 512 + 24 + (h % 72) * 4)                     # the hash chain of the name
    while blk:
        at = blk * 512
        if d[at + 512 - 80 + 1:at + 512 - 80 + 1 + d[at + 512 - 80]].upper() == name.upper() and be(at + 508) == 0xfffffffd: break
        blk = be(at + 496)
    if not blk: raise ValueError(f'no file {name.decode()} on the disk')
    blocks, nxt = [], be(blk * 512 + 16)                         # the first data block, then each one's next
    while nxt: blocks.append(nxt); nxt = be(nxt * 512 + 16)
    offs = []
    for b in blocks: offs += range(b * 512 + 24, b * 512 + 24 + be(b * 512 + 12))
    def fix(b):
        for blk in blocks:
            at = blk * 512
            b[at + 20:at + 24] = b'\0\0\0\0'
            total = sum(int.from_bytes(b[at + i:at + i + 4], 'big') for i in range(0, 512, 4))
            b[at + 20:at + 24] = ((-total) & 0xffffffff).to_bytes(4, 'big')
    return offs, fix


def st_map(d, names=(b'BOMBER  PRG',)):
    """the data bytes of an Atari ST floppy image's (.st: FAT12, any geometry, its
    BPB read) BOMBER.PRG, in the root or a folder of it, in cluster order (a PC's
    360 KB floppy has the same layout: names BOMBER.EXE then)"""
    sec, spc, res, nfats, nroot, total, _, spf = struct.unpack('<HBHBHHBH', bytes(d[11:24]))
    if sec != 512 or not spc or not spf or total * sec > len(d): raise ValueError('not an Atari ST disk image (no BPB)')
    fat_at, root_at = res * sec, (res + nfats * spf) * sec
    data_at = root_at + nroot * 32
    csize = spc * sec
    def nxt(c):
        v = d[fat_at + c * 3 // 2] | d[fat_at + c * 3 // 2 + 1] << 8
        return v >> 4 if c & 1 else v & 0xfff
    def chain(c):
        out = []
        while 2 <= c < 0xff0: out.append(c); c = nxt(c)
        return out
    def entries(at, n):
        for i in range(n):
            e = d[at + 32 * i:at + 32 * (i + 1)]
            if e[0] == 0: return
            if e[0] != 0xe5: yield bytes(e[:11]), e[11], e[26] | e[27] << 8, struct.unpack('<I', bytes(e[28:32]))[0]
    found = None
    for name, attr, c, size in entries(root_at, nroot):
        if name in names and not attr & 0x18: found = (c, size); break
        if attr & 0x10 and not name.startswith(b'.'):
            for cl in chain(c):
                for n2, a2, c2, s2 in entries(data_at + (cl - 2) * csize, csize // 32):
                    if n2 in names and not a2 & 0x18: found = found or (c2, s2)
    if not found: raise ValueError(f'no {names[0][:8].strip().decode()}.{names[0][8:].decode()} on the disk')
    c, size = found
    offs = []
    for cl in chain(c): offs += range(data_at + (cl - 2) * csize, data_at + (cl - 1) * csize)
    return offs[:size], None


def st_disk(d):
    """an Atari ST floppy image: a 512-byte-sector BPB, 9-11 sectors a track, a size of whole tracks"""
    try: sec, spt = struct.unpack('<H', bytes(d[11:13]))[0], struct.unpack('<H', bytes(d[24:26]))[0]
    except struct.error: return False
    return sec == 512 and 9 <= spt <= 11 and len(d) % (512 * spt) == 0 and len(d) <= 2 * 84 * 11 * 512


def ssd_map(d, name=b'BOMBER'):
    """the data bytes of an Acorn DFS disc's (.ssd: one side, the catalogue in sectors 0 and 1) file
    called name, in directory $: a DFS file lies in consecutive sectors from its start sector"""
    if len(d) < 512 or len(d) % 256: raise ValueError('not a DFS disc image')
    n = d[0x105] // 8
    if d[0x105] % 8 or n > 31: raise ValueError('not a DFS disc image (its catalogue)')
    sectors = (d[0x106] & 3) << 8 | d[0x107]
    for i in range(n):
        e, a = d[8 + 8 * i:16 + 8 * i], d[0x108 + 8 * i:0x110 + 8 * i]
        if bytes(e[:7]).rstrip(b' ') == name and e[7] & 0x7f == ord('$'):
            length = a[4] | a[5] << 8 | (a[6] >> 4 & 3) << 16
            start = (a[6] & 3) << 8 | a[7]
            if start < 2 or start * 256 + length > min(len(d), sectors * 256): raise ValueError(f'{name.decode()} runs past the disc')
            return list(range(start * 256, start * 256 + length)), None
    raise ValueError(f'no {name.decode()} on the disc')


def big_endian(d, path=''):
    """a 68000's file, which reads the port's two bytes high first: an AmigaOS executable (a hunk file,
    000003F3 first) or an Amiga disk (DOS), a TOS program (601A first: a C64 .prg begins with its load address)"""
    if path.lower().endswith(('.img', '.exe')): return False         # the PC's: its floppy has an ST's layout
    return d[:4] == b'\x00\x00\x03\xf3' or d[:3] == b'DOS' or d[:2] == b'\x60\x1a' or st_disk(d)


UF2_MAGIC = (0x0a324655, 0x9e5d5157, 0x0ab16f30)
BOOT3 = 0x10008000                       # the Picopad's Boot3 loader: the application from here, its header at word 48


def crc32_mpeg2(data):                   # the Boot3 loader's CRC (tools/build_picopad.py's)
    c = 0xffffffff
    for b in data:
        c ^= b << 24
        for _ in range(8): c = ((c << 1) ^ 0x04c11db7 if c & 0x80000000 else c << 1) & 0xffffffff
    return c


def uf2_map(d):
    """the flash image the UF2's blocks hold, in address order; the fix-up: the Boot3 header's length and CRC"""
    if len(d) % 512 or not d: raise ValueError('not a UF2 file (512-byte blocks)')
    at = {}                                          # flash address -> file offset
    for i in range(0, len(d), 512):
        m0, m1, flags, addr, n = struct.unpack('<5I', d[i:i + 20])
        if (m0, m1) != UF2_MAGIC[:2] or struct.unpack('<I', d[i + 508:i + 512])[0] != UF2_MAGIC[2] or n > 476:
            raise ValueError(f'block {i // 512}: not a UF2 block')
        for k in range(n): at[addr + k] = i + 32 + k
    addrs = sorted(at)
    offs = [at[a] for a in addrs]

    def fix(b):
        if BOOT3 + 51 * 4 > addrs[-1] or BOOT3 not in at: return
        app = [at[a] for a in addrs if a >= BOOT3]
        if bytes(b[o] for o in app[48 * 4:49 * 4]) != b'PPAD': return
        n = int.from_bytes(bytes(b[o] for o in app[49 * 4:50 * 4]), 'little')
        if 51 * 4 + n > len(app): raise ValueError('the Boot3 header is longer than the application')
        crc = crc32_mpeg2(bytes(b[o] for o in app[51 * 4:51 * 4 + n])).to_bytes(4, 'little')
        for o, v in zip(app[50 * 4:51 * 4], crc): b[o] = v
    return offs, fix


ZIP_TIME = (1980, 1, 1, 0, 0, 0)         # the Picopad's release zip: written the same way each time (no clock in it)


def write_zip(path, members):
    """members: [(name, bytes)] into a zip whose bytes depend on them alone (tools/build_picopad.py --zip, here)"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for name, data in members:
            zi = zipfile.ZipInfo(name, ZIP_TIME)
            zi.compress_type, zi.create_system, zi.external_attr = zipfile.ZIP_DEFLATED, 3, 0o644 << 16
            z.writestr(zi, data, compresslevel=9)
    open(path, 'wb').write(buf.getvalue())


def load_zip(path):
    """the Picopad's zip: its one .UF2 member as load() gives a file, and how to write the zip again"""
    with zipfile.ZipFile(path) as z:
        members = [(i.filename, z.read(i)) for i in z.infolist()]
    uf2 = [k for k, (n, _) in enumerate(members) if n.upper().endswith('.UF2')]
    if len(uf2) != 1: raise ValueError('no .UF2 in the zip, or more than one')
    d = bytearray(members[uf2[0]][1])
    offs, fix = uf2_map(d)

    def save(b):
        members[uf2[0]] = (members[uf2[0]][0], bytes(b))
        write_zip(path, members)
    return d, offs, fix, save


def load(path):
    low = path.lower()
    if low.endswith('.zip'):
        d, offs, fix, save = load_zip(path)
        return find(d, offs, None, fix) + (save,)
    d = bytearray(open(path, 'rb').read())
    fix, addrs = None, None
    if low.endswith('.tap'): offs, fix = tap_map(d)
    elif low.endswith('.dsk'): offs, fix = dsk_map(d)
    elif low.endswith('.d64'): offs, fix = d64_map(d)
    elif low.endswith('.adf'): offs, fix = adf_map(d)
    elif low.endswith('.st'): offs, fix = st_map(d)
    elif low.endswith('.img'): offs, fix = st_map(d, (b'BOMBER  EXE',))
    elif low.endswith('.xex'): offs, addrs = xex_map(d)
    elif low.endswith('.ssd'): offs, fix = ssd_map(d)
    elif low.endswith('.uf2'): offs, fix = uf2_map(d)
    else: offs = list(range(len(d)))                 # .cpc and anything plain
    return find(d, offs, addrs, fix) + (None,)


def find(d, offs, addrs, fix):
    stream = bytes(d[o] for o in offs)
    k = stream.find(MARK)
    if k < 0: return d, None, fix
    if stream.find(MARK, k + 1) >= 0: raise ValueError('the marker is there twice')
    if k + FIELD > len(stream): raise ValueError('the relay field is cut short (the file ends inside it)')
    if addrs and addrs[k + FIELD - 1] - addrs[k] != FIELD - 1: raise ValueError('the field crosses segments')
    return d, offs[k:k + FIELD], fix


def show(path, d, at):
    raw = bytes(d[o] for o in at)
    port = int.from_bytes(raw[54:56], 'big' if big_endian(d, path) else 'little')
    print(f'{path}: {raw[8:8 + HOST].split(b"\0")[0].decode("ascii", "replace")}:{port}')


def main(argv):
    if not argv: print(__doc__); return 2
    target = None
    if len(argv) > 1 and not os.path.exists(argv[-1]):
        target = argv.pop()
        if ':' not in target: target += ':8765'
        host, port = target.rsplit(':', 1)
        if not host or not port.isdigit() or not 0 < int(port) < 65536 or not all(32 < ord(c) < 127 for c in host):
            print(f'not a host:port: {target}'); return 2
        if len(host) >= HOST: print(f'host too long, {HOST - 1} characters at most'); return 2
    rc = 0
    for path in argv:
        try:
            d, at, fix, save = load(path)
        except (OSError, ValueError, zipfile.BadZipFile) as e:
            print(f'{path}: {e}'); rc = 1; continue
        if at is None:
            print(f'{path}: no relay field' + (' (the MZ-800 takes the relay from its card: mzpico.ini or '
                                              '/unicard/network.cfg)' if path.lower().endswith('.mzf') else '')); rc = 1
            continue
        if target:
            new = MARK + host.encode().ljust(HOST, b'\0') + int(port).to_bytes(2, 'big' if big_endian(d, path) else 'little')
            for o, v in zip(at, new): d[o] = v
            try:
                if fix: fix(d)                   # (a fix-up that finds the file damaged: this file not written, the rest go on)
            except ValueError as e:
                print(f'{path}: {e}; not changed'); rc = 1; continue
            if save: save(d)
            else: open(path, 'wb').write(d)
        show(path, d, at)
    return rc


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
