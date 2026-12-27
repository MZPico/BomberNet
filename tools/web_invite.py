#!/usr/bin/env python3
"""The browser build's invite link (c/platform/web/shell.html), two Chromium
tabs (tools/webpage.py) through a local relay, in en, cs, de and ja: a host's
INVITE shows in its room's lobby only; its click puts the link on the
clipboard; the link opened in another tab asks, and a click on Join goes
into that room, a listed one and a private one (LISTED NO, a chosen code)
alike. Then the room is closed: the same link says so and its other button
goes into PLAY.

  tools/web_invite.py [lang ...]        default all four, and more
  tools/web_invite.py more              a chosen code taken, INVITE by its key, the offer of PLAY not taken
  WEB_THROTTLE=1 WEB_PORT=9223 tools/web_invite.py hidden
                                        the host's tab hidden for 45 s, slowed down as a browser does it (the
                                        relay drops a silent machine after 30): then a friend joins by the link
  RELAY=ws://127.0.0.1:8765             the relay (default the local one, port $RELAY_PORT or 8765)
  SHOT=<prefix>                         screenshots
"""
import os, random, sys, time, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import webpage

RELAY = os.environ.get('RELAY', 'ws://127.0.0.1:' + os.environ.get('RELAY_PORT', '8765'))
COPIED = {'en': 'Link copied', 'cs': 'Odkaz zkop', 'de': 'Link kopiert', 'ja': 'リンクをコピー'}


class Page(webpage.Tab):
    def __init__(self, url):
        super().__init__(url)
        self.wait('!!(window.Module && Module._web_state)', 20, 'the game')
        time.sleep(1)

    def state(self):
        p = (self.eval('UTF8ToString(Module._web_state())') or '').split()
        return dict(zip(p[0::2], p[1::2]))

    def wait(self, js, secs, what):
        t = time.monotonic()
        while time.monotonic() - t < secs:
            try:
                r = self.eval(js)
                if r: return r
            except RuntimeError: pass
            time.sleep(0.1)
        sys.exit(f'{what}: not in {secs} s ({self.eval("Module._web_state && UTF8ToString(Module._web_state())")})')

    def click(self, js):
        """the mouse on an element, as a person's click (trusted)"""
        x, y = self.wait(f'(() => {{ const e = {js}; if (!e) return 0; const r = e.getBoundingClientRect(); return r.width ? [r.x + r.width / 2, r.y + r.height / 2] : 0; }})()', 10, js)
        for t in ('mousePressed', 'mouseReleased'):
            self.call('Input.dispatchMouseEvent', type=t, x=x, y=y, button='left', clickCount=1)

    def press(self, k): self.tap(k, 0.12); time.sleep(0.12)
    def room(self, secs=15):
        return self.wait("(/ room ([A-Z]{4}) /.exec(UTF8ToString(Module._web_state())) || [])[1]", secs, 'in a room')


def shot(page, name):
    if os.environ.get('SHOT'): page.screenshot(f"{os.environ['SHOT']}-{name}.png")


def moved_on(base, q):
    """a gone room's offer goes away when the player uses the game without it; the cursor on NAME: joins all the same"""
    offer = "document.getElementById('joinnote').hidden"
    p = Page(base + q + '&join=ZZZZ')
    p.click("document.getElementById('joinyes')")
    p.wait('!' + offer, 20, 'the offer')
    p.wait("/ at menu /.test(UTF8ToString(Module._web_state()) + ' ')", 10, 'back on the title')
    time.sleep(0.5); assert not p.eval(offer), 'the offer gone by itself'
    for _ in range(8): p.press('Down')                                    # NAME
    p.click("document.querySelector('#joinnote button')")
    assert p.room(20) == 'PLAY', 'from NAME'
    p.press('Escape'); p.close()
    p = Page(base + q + '&join=ZZZZ')
    p.click("document.getElementById('joinyes')")
    p.wait('!' + offer, 20, 'the offer')
    p.wait("/ at menu /.test(UTF8ToString(Module._web_state()) + ' ')", 10, 'back on the title')
    p.press('Space')                                                      # the code entry, by hand
    p.wait(offer, 3, 'the offer gone')
    p.close()


def run(base, lang, private, more=False):
    q = f'?relay={RELAY}' + (f'&lang={lang}' if lang != 'en' else '')
    host = Page(base + q); join = None
    chosen = ''.join(random.choices('ABCDEFGHJKLMNPQRSTUVWXYZ', k=4))      # (a run cut short may hold its room a while)
    try:
        invite = "document.getElementById('invite')"
        host.call('Browser.grantPermissions', permissions=['clipboardReadWrite', 'clipboardSanitizedWrite'])
        assert host.eval(invite + '.hidden'), 'INVITE on the title'
        host.press('Down'); host.press('Right'); host.press('Space')      # NETWORK HOST, the code entry
        assert host.eval(invite + '.hidden'), 'INVITE in the code entry'
        if private:
            for ch in chosen: host.press(ch)
        host.press('Space')
        code = host.room()
        if private:
            assert code == chosen, f'the chosen code in the link: {code}'
            host.press('Down'); host.press('Left')                       # LISTED NO
            time.sleep(0.5)
        host.click(invite)
        host.wait(f"document.getElementById('invitenote').textContent.startsWith('{COPIED[lang]}')", 5, 'the note')
        shot(host, f'{lang}-host')
        assert host.eval('document.activeElement.id') == 'screen', 'the keys are not the game\'s after INVITE'
        link = host.eval('navigator.clipboard.readText()')
        want = {'join': [code], 'relay': [RELAY], **({'lang': [lang]} if lang != 'en' else {})}
        assert link.split('?')[0] == base and urllib.parse.parse_qs(link.split('?')[1]) == want, f'the link: {link}'

        if more:                                                          # the chosen code taken: the random one in the link
            join = Page(base + q)
            join.press('Down'); join.press('Right'); join.press('Space')
            for ch in chosen: join.press(ch)
            join.press('Space')
            other = join.room()
            assert other != chosen, 'two rooms of one code'
            join.wait('!' + invite + '.hidden', 5, 'INVITE')
            join.key('Right', True)                                       # held while INVITE has the focus: let go there
            join.eval(invite + '.focus()'); join.key('Right', False)
            assert join.state()['keys'] == '00', f'a key stuck: {join.state()["keys"]}'
            join.tap('Space')                                             # SPACE presses INVITE
            join.wait("document.getElementById('invitenote').textContent", 5, 'INVITE by its key')
            assert f'join={other}' in host.eval('navigator.clipboard.readText()')
            join.press('Escape'); join.close(); join = None

        join = Page(link)
        shot(join, f'{lang}-ask')
        assert code in join.eval("document.getElementById('joinq').textContent")
        join.click("document.getElementById('joinyes')")
        assert join.room() == code and join.state()['slot'] == '1', f'not in the room: {join.state()}'
        join.close(); join = None

        if more: moved_on(base, q)
        host.press('Escape')                                              # the host leaves: the room is closed
        host.wait(invite + '.hidden', 5, 'INVITE gone with the room')
        time.sleep(1)
        join = Page(link)
        join.click("document.getElementById('joinyes')")
        join.wait("!document.getElementById('joinnote').hidden", 20, 'the room is gone: the offer')
        shot(join, f'{lang}-gone')
        assert code in join.eval("document.getElementById('joinnote').textContent")
        join.click("document.querySelector('#joinnote button')")
        assert join.room(20) == 'PLAY'
        time.sleep(0.5)
        assert join.eval("document.getElementById('joinnote').hidden"), 'the offer still shown in PLAY'
        join.press('Escape'); time.sleep(0.5)
        print(f'{lang}, {"a private" if private else "a listed"} room {code}: joined by its link; closed: PLAY instead', flush=True)
    finally:
        host.close()
        if join: join.close()


def hidden(base, secs=45):
    assert webpage.THROTTLE, 'WEB_THROTTLE=1 and a WEB_PORT of its own'
    q = f'?relay={RELAY}'
    host = Page(base + q)
    host.eval('window.AudioContext = window.webkitAudioContext = undefined; 1')   # (Chromium may not slow a tab with sound)
    host.press('Down'); host.press('Right'); host.press('Space'); host.press('Space')
    code = host.room()
    host.eval('window.ticks = 0; setInterval(() => ticks++, 10); 1')
    chat = webpage.Tab('about:blank')
    host.call('Emulation.setFocusEmulationEnabled', enabled=False)
    chat.call('Page.bringToFront'); time.sleep(1)
    assert host.eval('document.hidden'), 'the host is not hidden'
    n = host.eval('ticks'); time.sleep(secs)
    rate = (host.eval('ticks') - n) / secs
    assert rate < 5, f'the hidden tab is not slowed down: {rate:.0f} ticks a second'
    join = Page(f'{base}{q}&join={code}')
    join.click("document.getElementById('joinyes')")
    assert join.room() == code and join.state()['slot'] == '1', f'not in the room: {join.state()}'
    print(f'the host hidden {secs} s ({rate:.1f} timer ticks a second): a friend joined {code}', flush=True)
    for t in (join, chat, host): t.close()


if __name__ == '__main__':
    base = f"http://127.0.0.1:{webpage.serve(os.path.join(webpage.ROOT, 'build', 'web'))}/bombernet.html"
    if sys.argv[1:] == ['more']: run(base, 'en', private=True, more=True); sys.exit()
    if sys.argv[1:] == ['hidden']: hidden(base); sys.exit()
    for i, lang in enumerate(sys.argv[1:] or ['en', 'cs', 'de', 'ja']): run(base, lang, private=i % 2 == 1)
    if not sys.argv[1:]: run(base, 'en', private=True, more=True)
