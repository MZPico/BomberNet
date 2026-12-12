#!/usr/bin/env python3
"""Checks of the shared and Z80 code that no compiler makes: the patterns that
broke a port before. Comments and strings are left out. Exit 1 on a find.
 - "x + ++y" / "x - --y": sccz80 (the sccz80 build, -DZ80_COMPILER=sccz80)
   reads it as "x++ + y" (it once advanced the frame counter in netplay.c;
   docs/net-timing.md).
 - A function declared ASM_ARGS or TCP_ARGS (the calling convention its
   assembly or bank 6 expects; c/cpu/z80/cpu.h, c/common/tcp.h) carries the
   marker on every definition too: zsdcc drops __smallc without a word when
   only the prototype has it, and the definition and the callers in its file
   then pass the arguments the other way round."""
import glob, os, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
FILES = [f for p in ('core', 'common', 'cpu/z80', 'platform/zx', 'platform/mz', 'platform/cpc')
         for f in sorted(glob.glob(os.path.join(ROOT, 'c', p, '*.c')))]
CODE = re.compile(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', re.S)
BAD = re.compile(r'(\+\s+\+\+|-\s+--)\s*[A-Za-z_(]')
fails = 0
MARKERS = ('ASM_ARGS', 'TCP_ARGS')
HEADERS = [f for p in ('core', 'common', 'cpu/z80', 'platform/zx', 'platform/mz', 'platform/cpc')
           for f in sorted(glob.glob(os.path.join(ROOT, 'c', p, '*.h')))]
PROTO = re.compile(r'\b(\w+)\s*\([^;{}()]*\)\s*(ASM_ARGS|TCP_ARGS)\s*;')
DEF = re.compile(r'^[ \t]*(?:static\s+)?[A-Za-z_][\w \t\*]*?\b(\w+)\s*\(([^;{}()]*)\)([^;{}()]*)\{', re.M)
blank = lambda src: CODE.sub(lambda m: re.sub(r'[^\n]', ' ', m.group(0)), src)
marked = {}
for f in HEADERS + FILES:
    for m in PROTO.finditer(blank(open(f, encoding='latin-1').read())): marked[m.group(1)] = m.group(2)
for f in FILES:
    code = blank(open(f, encoding='latin-1').read())
    for m in DEF.finditer(code):
        name, after = m.group(1), m.group(3)
        if name in marked and marked[name] not in after:
            line = code.count('\n', 0, m.start(1)) + 1
            print(f'{os.path.relpath(f, ROOT)}:{line}: {name} is declared {marked[name]}: its definition needs it too '
                  f'(zsdcc would drop __smallc and swap the arguments)')
            fails += 1
for f in FILES:
    src = open(f, encoding='latin-1').read()
    code = CODE.sub(lambda m: re.sub(r'[^\n]', ' ', m.group(0)), src)   # comments and strings blanked, lines kept
    for m in BAD.finditer(code):
        line = code.count('\n', 0, m.start()) + 1
        print(f'{os.path.relpath(f, ROOT)}:{line}: "{m.group(1)}": sccz80 reads "a + ++b" as "a++ + b": write two statements')
        fails += 1
print('lint: ok' if not fails else f'lint: {fails} found')
sys.exit(1 if fails else 0)
