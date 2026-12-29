#!/usr/bin/env python3
"""Two browser builds (two Chromium tabs, tools/webpage.py) play a network
match through the relay: the host's tab hosts, the joiner's tab types the
room code as a player would, both ready up; then they play untouched and
their state hashes (every 16th frame) are compared, and the pace measured.

  tools/web_match.py [seconds]          default 30
  RELAY=ws://127.0.0.1:8765             the relay (default the local one, port $RELAY_PORT or 8765); RELAY=page: the page's own choice
  WEB_URL=https://staging.mzpico.com/bombernet/   the page (default build/web served here); with RELAY=page
                                        an https page uses its own origin's relay
  LOCAL_HOST=2 LOCAL_JOIN=2             the players at each machine (the LOCAL row; default 1 each)
  MATCHES=2                             matches in a row in the room (default 1): each one played to its end
                                        after the first SECS (A drops bombs, B waits), hashes compared in each
  HIDE=1                                the host's tab hidden (its focus emulation off: the joiner's tab is in
                                        front) for 8 s in the lobby, which must keep it in the room, then in the
                                        match after SECS: the host must forfeit 5 s on, as with BREAK (plat_web.c,
                                        #118), back in the room's lobby, while the joiner plays on
  HIDE=lobby WEB_THROTTLE=1 WEB_PORT=9223   no match: the host's tab hidden for SECS (45: the relay drops a machine
                                        silent for 30 s) in its lobby, its timers slowed as a browser does it; then the joiner joins
"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import webpage

ROOT = webpage.ROOT
SECS = int(sys.argv[1]) if len(sys.argv) > 1 else 30
RELAY = os.environ.get('RELAY', 'ws://127.0.0.1:' + os.environ.get('RELAY_PORT', '8765'))


class Web:
    """one browser build in a tab; the same reading as the other machines' test logs"""
    def __init__(self, port, label):
        q = '?trace=1' + ('' if RELAY == 'page' else f'&relay={RELAY}') + (f"&runahead={os.environ['RUNAHEAD']}" if os.environ.get('RUNAHEAD') else '')
        self.label = label
        url = os.environ.get('WEB_URL') or f'http://127.0.0.1:{port}/bombernet.html'
        self.t = webpage.Tab(url + q)
        for _ in range(100):
            try:
                if self.t.eval('!!(window.Module && Module._web_state)'): break
            except RuntimeError: pass
            time.sleep(0.2)
        time.sleep(1)

    def state(self):
        s = self.t.eval('UTF8ToString(Module._web_state())') or ''
        p = s.split()
        return dict(zip(p[0::2], p[1::2]))

    def hashes(self):
        return {f - 1: '%04x' % h for f, h in (self.t.eval('Module.bombernetHashes || []') or [])}   # f - 1's hash

    def tap(self, k='Space'): self.t.tap(k); time.sleep(0.25)
    def hide(self, hidden):
        """a background tab (the other one in front) is hidden but for the focus emulation (webpage.Tab)"""
        self.t.call('Emulation.setFocusEmulationEnabled', enabled=not hidden)
        time.sleep(0.2)
        assert self.t.eval('document.hidden') == hidden, f'{self.label}: document.hidden is not {hidden}'

    def close(self): self.t.close()


def menu(m, net_steps, local, dm=False):
    """MODE (the first row) to DEATHMATCH for a host that plays matches out (dm); NETWORK (the second row)
    net_steps to the right: 1 HOST, 2 JOIN; then LOCAL (the third row in a network game)"""
    if dm: m.tap('Right')
    m.tap('Down')
    for _ in range(net_steps): m.tap('Right')
    m.tap('Down')
    for _ in range(local - 1): m.tap('Right')


def both_playing(host, join):
    return host.state().get('title') == '0' and join.state().get('title') == '0'


def start(host, join):
    """the host's SPACE (once the joiner is in); the relay counts down, then both play"""
    for _ in range(15):
        if host.state().get('title') != '0': host.tap()
        for _ in range(20):
            if both_playing(host, join): return
            time.sleep(0.3)
    hs, js = host.state(), join.state()
    sys.exit(f'the match did not start: host {hs} join {js}')


def finish(host, join, secs=120):
    """the match to its end: the host's player bombs itself (its fire also leaves the round's box), the joiner's
    pushes into its corner's wall (a key: not AWAY in the next match); until both are back in the room's lobby"""
    t = time.monotonic()
    join.tap('Right')
    while time.monotonic() - t < secs:
        if host.state().get('title') == '1' and join.state().get('title') == '1': return
        host.tap('Space'); time.sleep(0.6)
    sys.exit('the match did not end')


if __name__ == '__main__':
    port = webpage.serve(os.path.join(ROOT, 'build', 'web'))
    host, join = Web(port, 'host'), Web(port, 'join')
    lobby = os.environ.get('HIDE') == 'lobby'
    if lobby:
        if not webpage.THROTTLE: sys.exit('HIDE=lobby: WEB_THROTTLE=1 and a WEB_PORT of its own')
        host.t.eval('window.AudioContext = window.webkitAudioContext = undefined; 1')   # (Chromium may not slow a tab with sound)
    try:
        menu(host, 1, int(os.environ.get('LOCAL_HOST', 1)), dm=int(os.environ.get('MATCHES', 1)) > 1)   # (finish: a deathmatch;
                                                                # in co-op the joiner's player stood until an enemy came)
        host.tap('Space')                                      # the code entry
        host.tap('Space')                                      # blank: a room with a random code
        for _ in range(100):
            code = host.state().get('code', '').strip()
            if host.state().get('title') == '1' and len(code) == 4 and code.isalpha(): break
            time.sleep(0.2)
        print('host room', code, flush=True)
        if lobby:
            host.t.eval('window.ticks = 0; setInterval(() => ticks++, 10); 1')
            join.t.call('Page.bringToFront'); host.hide(True); time.sleep(1)
            n = host.t.eval('ticks'); time.sleep(SECS)
            rate = (host.t.eval('ticks') - n) / SECS
            if rate > 5: sys.exit(f'the hidden tab is not slowed down: {rate:.0f} timer ticks a second')
        menu(join, 2, int(os.environ.get('LOCAL_JOIN', 1))); join.tap('Space')   # join: the code entry (blank)
        time.sleep(0.5)
        for ch in code: join.tap(ch)
        join.tap('Space')
        for _ in range(50):
            if join.state().get('slot') == '1': break
            time.sleep(0.2)
        time.sleep(2)
        if lobby:
            st = join.state()
            ok = st.get('slot') == '1' and st.get('code', '').strip() == code and join.t.eval('!!Module.bombernetWs')
            print(f'the host hidden {SECS} s in its lobby ({rate:.1f} timer ticks a second): the joiner '
                  + ('is in the room' if ok else f'is NOT in the room: {st}'), flush=True)
            sys.exit(0 if ok else 1)
        bad = 0
        if os.environ.get('HIDE'):                    # hidden in the lobby: nothing happens
            host.hide(True); time.sleep(8); host.hide(False)
            if host.state().get('code', '').strip() != code or host.state().get('title') != '1':
                sys.exit(f'the host left the room with its tab hidden in the lobby: {host.state()}')
            print('hidden 8 s in the lobby: still in the room', flush=True)
        for match in range(int(os.environ.get('MATCHES', 1))):
            h0, j0 = len(host.hashes()), len(join.hashes())
            start(host, join)
            hs, js = host.state(), join.state()
            print(f'match {match + 1}: delay host {hs["delay"]} join {js["delay"]}', flush=True)
            t0, f0 = time.monotonic(), int(hs['frame'])
            time.sleep(SECS)
            hs, js = host.state(), join.state()
            fps = (int(hs['frame']) - f0) / (time.monotonic() - t0)
            if os.environ.get('HIDE'):                # hidden in the match: a forfeit 5 s on, as BREAK's
                host.hide(True); th = time.monotonic()
                while host.state().get('title') != '1' and time.monotonic() - th < 20: time.sleep(0.1)
                gone = time.monotonic() - th
                host.hide(False)
                time.sleep(1)
                st, js2 = host.state(), join.state()
                print(f'hidden in the match: the host forfeited after {gone:.1f} s (in the room {st.get("code")}, '
                      f'in its lobby: {st.get("title") == "1"}); the joiner plays on: {js2.get("title") == "0"}', flush=True)
                if not 4.5 <= gone <= 10 or st.get('code', '').strip() != code or st.get('title') != '1' or js2.get('title') != '0': bad = 1
            if match + 1 < int(os.environ.get('MATCHES', 1)):
                finish(host, join)
                for _ in range(100):                    # the relay's result in the lobby: a win, never a void
                    if host.state().get('result', '0') != '0': break
                    time.sleep(0.1)
                print(f'match {match + 1} result: {"a win" if host.state().get("result") == "1" else "VOID OR RESULTS DIFFER" if host.state().get("result") == "2" else "none"}', flush=True)
                if host.state().get('result') != '1': bad = 1
            hl, jl = host.t.eval('Module.bombernetHashes || []') or [], join.t.eval('Module.bombernetHashes || []') or []
            hh = {f - 1: '%04x' % h for f, h in hl[h0:]}   # this match's (f - 1's hash)
            jh = {f - 1: '%04x' % h for f, h in jl[j0:]}
            common = sorted(set(hh) & set(jh))
            mism = [f for f in common if hh[f] != jh[f]]
            print(f'host frame {hs["frame"]} abort {hs["abort"]} delay {hs["delay"]} lead {hs.get("lead", "-")}, join frame {js["frame"]} abort {js["abort"]} lead {js.get("lead", "-")} '
                  f'delay {js["delay"]}; {len(common)} hashed frames compared, {len(mism)} mismatches'
                  + (f' (first at {mism[0]})' if mism else '') + f'; {fps:.1f} frames a second', flush=True)
            if mism or hs['abort'] != '0' or js['abort'] != '0' or not common: bad = 1
        host.t.screenshot(os.path.join(ROOT, 'build', 'web', 'match_host.png'))
        sys.exit(bad)
    finally:
        host.close(); join.close()
