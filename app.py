import argparse, asyncio, json
from pathlib import Path
from aiohttp import web
from world_runtime import World

ROOT=Path(__file__).parent
INDEX=(ROOT/"web"/"index.html").read_text()

async def create_app(world):
    app=web.Application()
    async def index(request): return web.Response(text=INDEX,content_type="text/html")
    async def state(request): return web.json_response(world.snapshot())
    async def start(request): world.running=True; return web.json_response({"running":True})
    async def pause(request): world.running=False; return web.json_response({"running":False})
    async def ws(request):
        socket=web.WebSocketResponse(heartbeat=20); await socket.prepare(request); q=asyncio.Queue(maxsize=2); world.listeners.append(q)
        try:
            await socket.send_json(world.snapshot())
            while True: await socket.send_json(await q.get())
        except (asyncio.CancelledError,ConnectionResetError,RuntimeError): pass
        finally:
            if q in world.listeners: world.listeners.remove(q)
            await socket.close()
        return socket
    app.router.add_get('/',index); app.router.add_get('/api/state',state); app.router.add_post('/api/start',start); app.router.add_post('/api/pause',pause); app.router.add_get('/ws',ws)
    return app

async def main(args):
    world=World(args.db,args.seed,args.model_url,args.model,args.llm); world.tick_seconds=args.tick_seconds; world.running=args.autostart
    app=await create_app(world); runner=web.AppRunner(app); await runner.setup(); site=web.TCPSite(runner,args.host,args.port); await site.start(); print(f"Emergence World recreation: http://{args.host}:{args.port}")
    task=asyncio.create_task(world.run())
    try:
        while True:
            if task.done():
                world.running=False; task=asyncio.create_task(world.run())
            await asyncio.sleep(.5)
    except (KeyboardInterrupt,asyncio.CancelledError): pass
    finally: world.running=False; task.cancel(); await runner.cleanup()

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--host',default='0.0.0.0'); p.add_argument('--port',type=int,default=6230); p.add_argument('--db',default='world.db'); p.add_argument('--seed',type=int,default=42); p.add_argument('--tick-seconds',type=float,default=3); p.add_argument('--model-url',default='http://127.0.0.1:5933/v1'); p.add_argument('--model'); p.add_argument('--llm',action='store_true',help='drive citizen turns with the OpenAI-compatible local model'); p.add_argument('--autostart',action='store_true'); a=p.parse_args(); asyncio.run(main(a))
