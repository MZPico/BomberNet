#!/usr/bin/env python3
"""A link with a delay, for a test: a TCP proxy that listens on 127.0.0.1:argv[1] and forwards to 127.0.0.1:argv[2],
every chunk argv[3] ms late each way, their order kept (tools/lockstep_zx.py LINK_MS: a relay on the same machine
answers within a lobby frame, which no real link does)."""
import asyncio, sys
LP, RP, D = int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3]) / 1000
async def pipe(r, w):
    q = asyncio.Queue()
    async def out():
        while True:
            t, d = await q.get()
            dt = t - asyncio.get_running_loop().time()
            if dt > 0: await asyncio.sleep(dt)
            if d is None: break
            w.write(d); await w.drain()
        try: w.close()
        except Exception: pass
    task = asyncio.create_task(out())
    try:
        while True:
            d = await r.read(65536)
            q.put_nowait((asyncio.get_running_loop().time() + D, d or None))
            if not d: break
    except Exception:
        q.put_nowait((0, None))
    await task
async def handle(r, w):
    import socket
    w.get_extra_info('socket').setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    r2, w2 = await asyncio.open_connection('127.0.0.1', RP)
    w2.get_extra_info('socket').setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    await asyncio.gather(pipe(r, w2), pipe(r2, w))
async def main():
    s = await asyncio.start_server(handle, '127.0.0.1', LP)
    async with s: await s.serve_forever()
asyncio.run(main())
