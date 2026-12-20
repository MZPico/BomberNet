#!/usr/bin/env python3
"""Checks of the shared and Z80 code that no compiler makes: the patterns that
broke a port before. Comments and strings are left out. Exit 1 on a find.
 - "x + ++y" / "x - --y": sccz80 (the sccz80 build, -DZ80_COMPILER=sccz80)
   reads it as "x++ + y" (it once advanced the frame counter in netplay.c;
   docs/net-timing.md).
 - A function declared ASM_ARGS or TCP_ARGS (the calling convention its
   assembly or bank 6 expects; c/cpu/z80/cpu.h, c/common/tcp.h) carries the
   marker on every definition too (and __z88dk_fastcall: the one argument in HL,
   which a definition without it would take from the stack): zsdcc drops __smallc without a word when
   only the prototype has it, and the definition and the callers in its file
   then pass the arguments the other way round. Assembly that calls a C
   function with arguments needs that function ASM_ARGS too, and a __naked
   function with arguments needs ASM_ARGS / TCP_ARGS or __z88dk_fastcall."""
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
PROTO = re.compile(r'\b(\w+)\s*\([^;{}()]*\)[^;{}()]*?\b(ASM_ARGS|TCP_ARGS|__z88dk_fastcall)\b[^;{}()]*;')
DEF = re.compile(r'^[ \t]*(?:static\s+)?[A-Za-z_][\w \t\*]*?\b(\w+)\s*\(([^;{}()]*)\)([^;{}()]*)\{', re.M)
blank = lambda src: CODE.sub(lambda m: re.sub(r'[^\n]', ' ', m.group(0)), src)
marked = {}                                               # name -> every marker its prototypes carry
for f in HEADERS + FILES:
    for m in PROTO.finditer(blank(open(f, encoding='latin-1').read())): marked.setdefault(m.group(1), set()).add(m.group(2))
C_ALT = {('core/player.c', 'step_tone'), ('common/netdev_soft.c', 'fast_input')}   # the C ones of the builds without the
                                                          # assembly (static, their own functions): no fastcall there
for f in FILES:
    code = blank(open(f, encoding='latin-1').read())
    rel = os.path.relpath(f, os.path.join(ROOT, 'c'))
    for m in DEF.finditer(code):
        name, after = m.group(1), m.group(3)
        if (rel, name) in C_ALT and re.search(r'\bstatic\b', m.group(0).split('(')[0]): continue
        for mk in sorted(marked.get(name, ())):
            if mk in after: continue
            line = code.count('\n', 0, m.start(1)) + 1
            print(f'{os.path.relpath(f, ROOT)}:{line}: {name} is declared {mk}: its definition needs it too '
                  f'(zsdcc would drop __smallc and swap the arguments; or take a fastcall one from the stack)')
            fails += 1
# a __naked function with arguments reads them from the stack in assembly: it must say how they come
# (ASM_ARGS / TCP_ARGS, or __z88dk_fastcall: the one argument in HL)
for f in FILES:
    code = blank(open(f, encoding='latin-1').read())
    for m in DEF.finditer(code):
        name, params, after = m.group(1), m.group(2).strip(), m.group(3)
        if '__naked' in after and params not in ('', 'void') and '__z88dk_fastcall' not in after \
                and not any(k in after for k in MARKERS):
            line = code.count('\n', 0, m.start(1)) + 1
            print(f'{os.path.relpath(f, ROOT)}:{line}: {name} is __naked with arguments: mark it ASM_ARGS (prototype and '
                  f'definition) or __z88dk_fastcall')
            fails += 1
# assembly that calls a C function with arguments pushes them as sccz80 does: the function must be ASM_ARGS
CALL = re.compile(r'\b(?:call|jp)\s+(?:\w+\s*,\s*)?_(\w+)')
PARAMS, ALIAS, LABELS = {}, {}, set()
for f in HEADERS + FILES:
    src = open(f, encoding='latin-1').read(); code = blank(src)
    for m in re.finditer(r'\b(\w+)\s*\(([^;{}()]*)\)[^;{}()]*[;{]', code):
        PARAMS.setdefault(m.group(1), m.group(2).strip())
    for m in re.finditer(r'^\s*#\s*define\s+(\w+)\s+(\w+)\s*$', code, re.M):
        ALIAS[m.group(2)] = m.group(1)                    # tcp_esp01.c: #define tcp_open command_open
    for blk in re.finditer(r'__asm\b(.*?)__endasm', src, re.S):
        LABELS.update(re.findall(r'^\s*_(\w+):', blk.group(1), re.M))
FAST = set()                                              # the one argument in HL: nothing pushed
for f in HEADERS + FILES:
    FAST.update(re.findall(r'\b(\w+)\s*\([^;{}()]*\)[^;{}()]*?\b__z88dk_fastcall\b', blank(open(f, encoding='latin-1').read())))
for f in FILES:
    src = open(f, encoding='latin-1').read()
    for blk in re.finditer(r'__asm\b(.*?)__endasm', src, re.S):
        for m in CALL.finditer(re.sub(r';[^\n]*', '', blk.group(1))):
            name = m.group(1); c_name = name if name in PARAMS else ALIAS.get(name, name)   # (game.h: #define TONE plat_tone)
            line = src.count('\n', 0, blk.start(1) + m.start()) + 1
            if name in LABELS: continue
            if c_name not in PARAMS:
                print(f'{os.path.relpath(f, ROOT)}:{line}: the assembly calls {name}, which has no prototype here: '
                      f'declare it (ASM_ARGS when it takes arguments)')
                fails += 1
            elif PARAMS[c_name] not in ('', 'void') and c_name not in marked and c_name not in FAST:
                print(f'{os.path.relpath(f, ROOT)}:{line}: the assembly calls {name}, which takes arguments: declare it ASM_ARGS')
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
