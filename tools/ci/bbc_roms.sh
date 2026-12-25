#!/bin/sh
# The BBC Master's ROMs for MAME (bbcm), from b-em (github.com/stardot/b-em, which distributes them "in good faith"):
#   tools/ci/bbc_roms.sh [DIR]     (default ~/src/bbc-roms; BEM_COMMIT from tools/ci/toolchains.env)
# DIR becomes a MAME rompath (docs/port-bbc.md): bbcm/mos320.ic24 (b-em's MOS 3.20: another dump, MAME warns about
# its checksum and runs it), bbcm/mos320.cmos (b-em's CMOS: DFS, BASIC), saa5050/saa5050 (the teletext character
# ROM, made from b-em's src/m7makechars.c: 96 characters of 10 rows of 5 bits).
set -eu
cd "$(dirname "$0")/../.."
[ -n "${BEM_COMMIT:-}" ] || BEM_COMMIT=$(sed -n 's/^BEM_COMMIT=//p' tools/ci/toolchains.env)
dir=${1:-$HOME/src/bbc-roms}
url=https://raw.githubusercontent.com/stardot/b-em/$BEM_COMMIT
mkdir -p "$dir/bbcm" "$dir/saa5050"
get() { curl -fsSL --retry 5 --retry-delay 5 -o "$2" "$url/$1"; }
get roms/os/mos320.rom "$dir/bbcm/mos320.ic24"
get cmos.bin "$dir/bbcm/mos320.cmos"
get src/m7makechars.c "$dir/m7makechars.c"
python3 - "$dir/m7makechars.c" "$dir/saa5050/saa5050" <<'PY'
import re, sys
s = open(sys.argv[1]).read()
body = s[s.index('teletext_characters[96*60]={') + 28:]
body = re.sub(r'//[^\n]*', '', body[:body.index('};')])
v = [int(x) for x in re.findall(r'\d+', body)]
assert len(v) == 96 * 60, len(v)
out = bytearray()
for ch in range(96):                      # 10 rows of 6 pixels each; the ROM's 5 bits, the leftmost in bit 4
    for r in range(10):
        px = v[ch * 60 + r * 6: ch * 60 + r * 6 + 6]
        out.append(sum(px[c] << (5 - c) for c in range(1, 6)))
open(sys.argv[2], 'wb').write(out)
PY
rm "$dir/m7makechars.c"
ls -l "$dir/bbcm" "$dir/saa5050"
