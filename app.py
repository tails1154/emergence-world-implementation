import argparse, asyncio, json, sqlite3
from pathlib import Path
from aiohttp import web
from world_runtime import World

ROOT=Path(__file__).parent
INDEX=(ROOT/"web"/"index.html").read_text()
INDEX=INDEX.replace(".reasoning{height:245px", ".reasoning-all{height:360px}.reasoning{height:245px")
INDEX=INDEX.replace('<section class="panel"><h2>TOWN HALL GOVERNANCE</h2>', '<section class="panel wide"><h2>LIVE MODEL RESPONSE STREAM</h2><div class="content reasoning reasoning-all" id="liveResponse">Waiting for the next llama-server response...</div></section><section class="panel wide"><h2>TOOL CALL LOG</h2><div class="content feed reasoning-all" id="toolLog">No tool calls yet.</div></section><section class="panel wide"><h2>ALL MODEL RESPONSES</h2><div class="content reasoning reasoning-all" id="responseAll">No model responses received yet.</div></section><section class="panel wide"><h2>ALL MODEL REASONING</h2><div class="content reasoning reasoning-all" id="reasoningAll">No model reasoning received yet.</div></section><section class="panel"><h2>TOWN HALL GOVERNANCE</h2>')
INDEX=INDEX.replace(";$('proposals').innerHTML=", ";$('liveResponse').textContent=s.live_response||'Waiting for the next llama-server response...';$('toolLog').innerHTML=(s.tool_log||[]).slice().reverse().map(t=>`<div class=\"event\"><span class=\"tag\">D${t.day} ${String(t.hour).padStart(2,'0')}:00 • ${esc(t.agent)}</span> <b>${esc(t.stage)}</b>${t.tool?' • '+esc(t.tool):''}<br><span class=\"muted\">${t.error?esc(t.error):t.result!==undefined?esc(JSON.stringify(t.result)):t.arguments?esc(JSON.stringify(t.arguments)):''}</span></div>`).join('')||'No tool calls yet.';$('responseAll').innerHTML=(s.responses_all||[]).slice().reverse().map(r=>`<div class=\"event\"><span class=\"tag\">D${r.day} ${String(r.hour).padStart(2,'0')}:00 • ${esc(r.agent)}</span><br>${esc(r.response||'')}</div>`).join('')||'No model responses received yet.';$('reasoningAll').innerHTML=(s.reasoning_all||[]).slice().reverse().map(r=>`<div class=\"event\"><span class=\"tag\">D${r.day} ${String(r.hour).padStart(2,'0')}:00 • ${esc(r.agent)}</span><br>${esc(r.text)}<br><span class=\"muted\">selected tool: ${esc(r.tool)}</span></div>`).join('')||'No model reasoning received yet.';$('proposals').innerHTML=")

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
    if args.reset:
        with sqlite3.connect(args.db) as db:
            db.execute("CREATE TABLE IF NOT EXISTS world_state (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL)")
            db.execute("DELETE FROM world_state")
        print(f"[WORLD] reset checkpoint: {args.db}",flush=True)
    world=World(args.db,args.seed,args.model_url,args.model); world.loop=asyncio.get_running_loop(); world.tick_seconds=args.tick_seconds; world.workers=max(1,args.workers); world.format_retries=max(0,args.format_retries); world.running=args.autostart
    app=await create_app(world); runner=web.AppRunner(app); await runner.setup(); site=web.TCPSite(runner,args.host,args.port); await site.start(); browser_host="127.0.0.1" if args.host in ("0.0.0.0","::") else args.host; print(f"[LLM REQUIRED] endpoint={args.model_url} model={world.model} workers={world.workers}",flush=True); print(f"Emergence World recreation: http://{browser_host}:{args.port} (bound to {args.host})",flush=True)
    task=asyncio.create_task(world.run())
    try:
        while True: await asyncio.sleep(.5)
    except (KeyboardInterrupt,asyncio.CancelledError): pass
    finally: world.running=False; task.cancel(); await runner.cleanup()

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--host',default='0.0.0.0'); p.add_argument('--port',type=int,default=6230); p.add_argument('--db',default='world.db'); p.add_argument('--seed',type=int,default=42); p.add_argument('--tick-seconds',type=float,default=3); p.add_argument('--workers',type=int,default=10,help='concurrent citizen model requests per world tick'); p.add_argument('--format-retries',type=int,default=3,help='correction attempts after malformed tool JSON'); p.add_argument('--model-url',default='http://127.0.0.1:5933/v1'); p.add_argument('--model'); p.add_argument('--reset',action='store_true',help='reset this recreation to a fresh Day 1 checkpoint'); p.add_argument('--autostart',action='store_true'); a=p.parse_args(); asyncio.run(main(a))
