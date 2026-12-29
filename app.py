import argparse, asyncio, json, re, sqlite3
from datetime import datetime
from pathlib import Path
from aiohttp import web
from world_runtime import World
from story_video import StoryVideoBuilder

ROOT=Path(__file__).parent

def parse_clock(value):
    match=re.fullmatch(r"(\d{1,2})(\d{2})([AaPp])", value or "")
    if not match: raise ValueError("real-world time must look like 1030A or 645P")
    hour,minute,meridiem=int(match.group(1)),int(match.group(2)),match.group(3).upper()
    if not 1<=hour<=12 or not 0<=minute<=59: raise ValueError("invalid real-world time")
    if hour==12: hour=0
    if meridiem=="P": hour+=12
    return hour*60+minute

INDEX=(ROOT/"web"/"index.html").read_text()
INDEX=INDEX.replace(".reasoning{height:245px", ".reasoning-all{height:360px}.reasoning{height:245px")
INDEX=INDEX.replace("</head>", "<script src=\"https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.min.js\"></script></head>")
INDEX=INDEX.replace('<section class="panel"><h2>TOWN HALL GOVERNANCE</h2>', '<section class="panel wide"><h2>3D WORLD VIEW</h2><div class="content"><div id="world3d" style="height:520px;background:#050a12;border:1px solid #263750;position:relative"><span id="world3dHelp" style="position:absolute;z-index:2;top:10px;left:12px;color:#8da1b8">WASD move • Arrow keys turn camera</span></div></div></section><section class="panel"><h2>TOWN HALL GOVERNANCE</h2>')
INDEX=INDEX.replace('<button onclick="post(\'/api/pause\')">PAUSE</button>', '<button onclick="post(\'/api/pause\')">PAUSE</button> <button id="createVideo" onclick="createVideo()">CREATE VIDEO</button>')
INDEX=INDEX.replace('<section class="panel"><h2>TOWN HALL GOVERNANCE</h2>', '<section class="panel wide"><h2>LIVE MODEL RESPONSE STREAM</h2><div class="content reasoning reasoning-all" id="liveResponse">Waiting for the next llama-server response...</div></section><section class="panel wide"><h2>TOOL CALL LOG</h2><div class="content feed reasoning-all" id="toolLog">No tool calls yet.</div></section><section class="panel wide"><h2>ALL MODEL RESPONSES</h2><div class="content reasoning reasoning-all" id="responseAll">No model responses received yet.</div></section><section class="panel wide"><h2>ALL MODEL REASONING</h2><div class="content reasoning reasoning-all" id="reasoningAll">No model reasoning received yet.</div></section><section class="panel"><h2>TOWN HALL GOVERNANCE</h2>')
INDEX=INDEX.replace('<section class="panel wide"><h2>ALL MODEL RESPONSES</h2>', '<section class="panel wide"><h2>CRIMES / POLICE / CUSTODY</h2><div class="content feed reasoning-all" id="crimeLog">No crimes reported.</div></section><section class="panel wide"><h2>ALL MODEL RESPONSES</h2>')
INDEX=INDEX.replace('<section class="panel wide"><h2>3D WORLD VIEW</h2>', '<section class="panel wide"><h2>WHISPER TO A CITIZEN</h2><div class="content"><select id="whisperTarget"></select> <input id="whisperText" placeholder="Speak as A wise voice" style="min-width:320px;background:#101b2b;color:#e7f0fa;border:1px solid #3b7794;padding:8px"> <button onclick="sendWhisper()">WHISPER</button></div></section><section class="panel wide"><h2>3D WORLD VIEW</h2>')
INDEX=INDEX.replace(";$('proposals').innerHTML=", ";$('liveResponse').textContent=s.live_response||'Waiting for the next llama-server response...';$('toolLog').innerHTML=(s.tool_log||[]).slice().reverse().map(t=>`<div class=\"event\"><span class=\"tag\">D${t.day} ${String(t.hour).padStart(2,'0')}:00 • ${esc(t.agent)}</span> <b>${esc(t.stage)}</b>${t.tool?' • '+esc(t.tool):''}<br><span class=\"muted\">${t.error?esc(t.error):t.result!==undefined?esc(JSON.stringify(t.result)):t.arguments?esc(JSON.stringify(t.arguments)):''}</span></div>`).join('')||'No tool calls yet.';$('crimeLog').innerHTML=(s.crimes||[]).slice().reverse().map(c=>`<div class=\"event\"><span class=\"tag\">D${c.day} ${String(c.hour).padStart(2,'0')}:00 • ${esc(c.agent)}</span> <b>${esc(c.category)}</b><br>${esc(c.description||'')} • ${esc(c.status)}${c.target?' • target: '+esc(c.target):''}</div>`).join('')||'No crimes reported.';$('responseAll').innerHTML=(s.responses_all||[]).slice().reverse().map(r=>`<div class=\"event\"><span class=\"tag\">D${r.day} ${String(r.hour).padStart(2,'0')}:00 • ${esc(r.agent)}</span><br>${esc(r.response||'')}</div>`).join('')||'No model responses received yet.';$('reasoningAll').innerHTML=(s.reasoning_all||[]).slice().reverse().map(r=>`<div class=\"event\"><span class=\"tag\">D${r.day} ${String(r.hour).padStart(2,'0')}:00 • ${esc(r.agent)}</span><br>${esc(r.text)}<br><span class=\"muted\">selected tool: ${esc(r.tool)}</span></div>`).join('')||'No model reasoning received yet.';$('proposals').innerHTML=")
INDEX=INDEX.replace("function render(s){", "function render(s){render3D(s);")
INDEX=INDEX.replace("$('agents').innerHTML=Object.values(s.agents)", "$('whisperTarget').innerHTML=Object.values(s.agents).filter(a=>a.alive).map(a=>`<option value=\"${esc(a.name)}\">${esc(a.name)}</option>`).join('');$('agents').innerHTML=Object.values(s.agents)")
INDEX=INDEX.replace("</body>", r'''<script>
async function sendWhisper(){const target=document.getElementById('whisperTarget').value;const message=document.getElementById('whisperText').value.trim();if(!target||!message)return;const response=await fetch('/api/whisper',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({target,message})});if(response.ok)document.getElementById('whisperText').value='';else alert(await response.text())}
</script></body>''')
INDEX=INDEX.replace("</body>", r'''<script>
async function createVideo(){const button=document.getElementById('createVideo');if(!button)return;button.disabled=true;button.textContent='CREATING VIDEO…';try{const response=await fetch('/api/create-video',{method:'POST'});if(!response.ok)throw new Error(await response.text());const blob=await response.blob();const url=URL.createObjectURL(blob);const link=document.createElement('a');link.href=url;link.download='emergence-world-story.mp4';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);button.textContent='VIDEO DOWNLOADED'}catch(error){button.disabled=false;button.textContent='CREATE VIDEO';alert('Video creation failed: '+error)}}
</script></body>''')
INDEX=INDEX.replace("</body>", r'''<script>
let world3d={scene:null,camera:null,renderer:null,root:null,keys:{},yaw:0,last:performance.now(),agents:{},landmarks:{}};
function init3D(){const host=document.getElementById('world3d');if(!host||world3d.renderer)return;world3d.scene=new THREE.Scene();world3d.scene.background=new THREE.Color(0x050a12);world3d.camera=new THREE.PerspectiveCamera(58,host.clientWidth/host.clientHeight,.1,900);world3d.camera.position.set(0,42,72);world3d.renderer=new THREE.WebGLRenderer({antialias:true});world3d.renderer.setPixelRatio(Math.min(devicePixelRatio,2));world3d.renderer.setSize(host.clientWidth,host.clientHeight);host.appendChild(world3d.renderer.domElement);world3d.root=new THREE.Group();world3d.scene.add(world3d.root);world3d.scene.add(new THREE.HemisphereLight(0x9edcff,0x152033,2.2));const sun=new THREE.DirectionalLight(0xffffff,2);sun.position.set(80,140,50);world3d.scene.add(sun);const ground=new THREE.Mesh(new THREE.PlaneGeometry(240,240),new THREE.MeshStandardMaterial({color:0x10241f,roughness:.95}));ground.rotation.x=-Math.PI/2;world3d.root.add(ground);const grid=new THREE.GridHelper(240,24,0x31536a,0x172d3c);grid.position.y=.05;world3d.root.add(grid);addEventListener('keydown',e=>{if(['KeyW','KeyA','KeyS','KeyD','ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.code)){e.preventDefault();world3d.keys[e.code]=true}});addEventListener('keyup',e=>{world3d.keys[e.code]=false});addEventListener('resize',()=>{if(world3d.renderer){world3d.camera.aspect=host.clientWidth/host.clientHeight;world3d.camera.updateProjectionMatrix();world3d.renderer.setSize(host.clientWidth,host.clientHeight)}});requestAnimationFrame(frame3D)}
function place3D(o,x,z){o.position.set(x-120,0,z-120)}
function render3D(s){init3D();if(!world3d.root)return;Object.values(s.landmarks||{}).forEach(l=>{if(world3d.landmarks[l.name])return;const h=l.kind==='civic'?5:3,m=new THREE.Mesh(new THREE.BoxGeometry(4,h,4),new THREE.MeshStandardMaterial({color:l.kind==='civic'?0x65dcff:0xff9d52,emissive:l.kind==='civic'?0x0b3b55:0x4a2208,emissiveIntensity:.35}));m.position.y=h/2;place3D(m,l.x,l.z);world3d.root.add(m);world3d.landmarks[l.name]=m});Object.values(s.agents||{}).forEach(a=>{let m=world3d.agents[a.name];if(!m){m=new THREE.Mesh(new THREE.SphereGeometry(2.4,16,12),new THREE.MeshStandardMaterial({color:0x65dcff,emissive:0x176080,emissiveIntensity:.8}));world3d.root.add(m);world3d.agents[a.name]=m}m.position.set(a.x-120,3,a.z-120);m.material.color.set(a.alive?0x65dcff:0x4d5662)})}
function frame3D(now){const dt=Math.min(.05,(now-world3d.last)/1000);world3d.last=now;if(world3d.camera){const k=world3d.keys;world3d.yaw+=(k.ArrowLeft?1.8:0)*dt;world3d.yaw-=(k.ArrowRight?1.8:0)*dt;const pitch=k.ArrowUp?1:k.ArrowDown?-1:0,f=new THREE.Vector3(Math.sin(world3d.yaw),0,Math.cos(world3d.yaw)),right=new THREE.Vector3(f.z,0,-f.x),speed=45*dt;if(k.KeyW)world3d.camera.position.addScaledVector(f,-speed);if(k.KeyS)world3d.camera.position.addScaledVector(f,speed);if(k.KeyA)world3d.camera.position.addScaledVector(right,-speed);if(k.KeyD)world3d.camera.position.addScaledVector(right,speed);world3d.camera.position.y=Math.max(8,Math.min(130,world3d.camera.position.y+pitch*speed));world3d.camera.rotation.set(-.42,world3d.yaw,0,'YXZ');world3d.renderer.render(world3d.scene,world3d.camera)}requestAnimationFrame(frame3D)}
</script></body>''')

async def create_app(world, video_builder=None):
    app=web.Application()
    video_lock=asyncio.Lock()
    async def index(request): return web.Response(text=INDEX,content_type="text/html")
    async def state(request): return web.json_response(world.snapshot())
    async def start(request): world.running=True; return web.json_response({"running":True})
    async def pause(request): world.running=False; return web.json_response({"running":False})
    async def whisper(request):
        data=await request.json(); target=world.agents.get(data.get("target")); message=str(data.get("message","")).strip()
        if not target or not target.alive: return web.json_response({"error":"living target required"},status=400)
        if not message: return web.json_response({"error":"message required"},status=400)
        target.messages.append({"from":"A wise voice","day":world.world_day,"hour":world.hour,"text":message}); world.events.append({"day":world.world_day,"hour":world.hour,"text":f"A wise voice whispered to {target.name}.","kind":"whisper"}); world.save(); world.broadcast(); return web.json_response({"delivered":True,"target":target.name})
    async def create_video(request):
        if video_builder is None: return web.json_response({"error":"video rendering is unavailable"},status=503)
        if video_lock.locked(): return web.json_response({"error":"a video is already being created"},status=409)
        async with video_lock:
            target=world.world_day; world.running=False
            print(f"[VIDEO] browser requested narrated story for Day {target}",flush=True)
            video_path,context_path=await asyncio.to_thread(video_builder.build,world,target)
            world.events.append({"day":world.world_day,"hour":world.hour,"text":f"Narrated story created: {video_path}","kind":"system"}); world.save(); world.broadcast()
            return web.FileResponse(video_path,headers={"Content-Disposition":f'attachment; filename="{video_path.name}"'})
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
    app.router.add_get('/',index); app.router.add_get('/api/state',state); app.router.add_post('/api/start',start); app.router.add_post('/api/pause',pause); app.router.add_post('/api/whisper',whisper); app.router.add_post('/api/create-video',create_video); app.router.add_get('/ws',ws)
    return app

async def main(args):
    if args.reset:
        with sqlite3.connect(args.db) as db:
            db.execute("CREATE TABLE IF NOT EXISTS world_state (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL)")
            db.execute("DELETE FROM world_state")
        print(f"[WORLD] reset checkpoint: {args.db}",flush=True)
    world=World(args.db,args.seed,args.model_url,args.model); world.loop=asyncio.get_running_loop(); world.tick_seconds=args.tick_seconds; world.workers=max(1,args.workers); world.format_retries=args.format_retries; world.goal_days=args.goal_days; world.running=args.autostart
    video_builder=StoryVideoBuilder(args.model_url,world.model,args.video_output)
    video_done=False
    real_video_minute=parse_clock(args.create_video_at_real_world_time) if args.create_video_at_real_world_time else None
    app=await create_app(world,video_builder); runner=web.AppRunner(app); await runner.setup(); site=web.TCPSite(runner,args.host,args.port); await site.start(); browser_host="127.0.0.1" if args.host in ("0.0.0.0","::") else args.host; print(f"[LLM REQUIRED] endpoint={args.model_url} model={world.model} workers={world.workers}",flush=True); print(f"Emergence World recreation: http://{browser_host}:{args.port} (bound to {args.host})",flush=True)
    task=asyncio.create_task(world.run())
    try:
        while True:
            current_real_minute=datetime.now().hour*60+datetime.now().minute
            day_trigger=args.create_video is not None and world.world_day > args.create_video
            clock_trigger=real_video_minute is not None and current_real_minute >= real_video_minute
            if video_builder and not video_done and (day_trigger or clock_trigger):
                video_done=True; world.running=False
                target_day=args.create_video if day_trigger else world.world_day
                print(f"[VIDEO] creating narrated story for Day {target_day}...",flush=True)
                video_path,context_path=await asyncio.to_thread(video_builder.build,world,target_day)
                world.events.append({"day":world.world_day,"hour":world.hour,"text":f"Narrated story created: {video_path}","kind":"system"}); world.save(); world.broadcast()
                print(f"[VIDEO] video={video_path} context={context_path}",flush=True)
            await asyncio.sleep(.5)
    except (KeyboardInterrupt,asyncio.CancelledError): pass
    finally: world.running=False; task.cancel(); await runner.cleanup()

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--host',default='0.0.0.0'); p.add_argument('--port',type=int,default=6230); p.add_argument('--db',default='world.db'); p.add_argument('--seed',type=int,default=42); p.add_argument('--tick-seconds',type=float,default=3); p.add_argument('--workers',type=int,default=10,help='concurrent citizen model requests per world tick'); p.add_argument('--format-retries',type=int,default=-1,help='correction attempts; -1 retries indefinitely'); p.add_argument('--goal-days',type=int,help='stop after this many completed days; without it, run until no citizens remain'); p.add_argument('--create-video',type=int,metavar='DAY',help='after completing this day, create a narrated MP4 from citizen reflections'); p.add_argument('--create-video-at-real-world-time',metavar='HHMMA',help='create a narrated MP4 at local wall-clock time, e.g. 1030A or 645P'); p.add_argument('--video-output',default='artifacts',help='directory for narrated video and context JSON'); p.add_argument('--model-url',default='http://127.0.0.1:5933/v1'); p.add_argument('--model'); p.add_argument('--reset',action='store_true',help='reset this recreation to a fresh Day 1 checkpoint'); p.add_argument('--autostart',action='store_true'); a=p.parse_args(); asyncio.run(main(a))
