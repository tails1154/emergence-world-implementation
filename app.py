import argparse, asyncio, json, os, re, secrets, sqlite3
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
INDEX=INDEX.replace("</head>", "<script src=\"https://cdn.tailwindcss.com\"></script><style>#dashboardGrid{display:block!important;margin-top:12px}.tab-pane{display:none;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.tab-pane.active{display:grid}.tab-pane>.wide{grid-column:1/-1}.tab-button{border:1px solid #263750;background:#0d1624;color:#8da1b8;border-radius:8px;padding:9px 16px;cursor:pointer}.tab-button.active{border-color:#65dcff;background:#12334a;color:#dff6ff;box-shadow:0 0 18px #65dcff33}@media(max-width:900px){.tab-pane{grid-template-columns:1fr}}</style></head>")
INDEX=INDEX.replace('<div class="grid">', '<nav id="worldTabs" class="flex flex-wrap gap-2 mt-3" aria-label="World dashboard tabs"><button class="tab-button active" data-tab="overview">OVERVIEW</button><button class="tab-button" data-tab="operations">OPERATIONS</button><button class="tab-button" data-tab="intelligence">INTELLIGENCE</button><button class="tab-button" data-tab="society">SOCIETY</button><button class="tab-button" data-tab="media">MEDIA</button></nav><div class="grid" id="dashboardGrid">')
INDEX=INDEX.replace("</body></html>", "<script>(function(){const grid=document.getElementById('dashboardGrid');if(!grid)return;const groups={overview:[],operations:[],intelligence:[],society:[],media:[]};const classify=t=>/MAP|CITIZENS|WORLD FEED/.test(t)?'overview':/CUSTOM AGENT|WHISPER|AGENT STATUS|OPERATIONS/.test(t)?'operations':/MODEL|REASONING|RESPONSE|TOOL CALL/.test(t)?'intelligence':/TOWN HALL|ECONOMY|PITCH|BILLBOARD|BLOG|DIAR|CRIME|POLICE|CUSTODY/.test(t)?'society':/VIDEO|MEDIA/.test(t)?'media':'overview';[...grid.children].forEach(p=>groups[classify((p.querySelector('h2')?.textContent||'').toUpperCase())].push(p));Object.entries(groups).forEach(([n,ps])=>{const pane=document.createElement('div');pane.id='tab-'+n;pane.className='tab-pane '+(n==='overview'?'active':'');ps.forEach(p=>pane.appendChild(p));grid.appendChild(pane)});[...grid.children].filter(x=>x.classList.contains('panel')).forEach(x=>x.remove());document.querySelectorAll('#worldTabs .tab-button').forEach(b=>b.addEventListener('click',()=>{document.querySelectorAll('#worldTabs .tab-button').forEach(x=>x.classList.toggle('active',x===b));document.querySelectorAll('#dashboardGrid .tab-pane').forEach(p=>p.classList.toggle('active',p.id==='tab-'+b.dataset.tab))}))})()</script></body></html>")
INDEX=INDEX.replace(".reasoning{height:245px", ".reasoning-all{height:360px}.reasoning{height:245px")
INDEX=INDEX.replace("</head>", "<style>.map{background-color:#0a1420;background-image:linear-gradient(90deg,transparent 0 11%,#24445b66 11.2% 11.7%,transparent 11.9% 32%,#24445b66 32.2% 32.7%,transparent 32.9% 55%,#24445b66 55.2% 55.7%,transparent 55.9% 78%,#24445b66 78.2% 78.7%,transparent 78.9%),linear-gradient(0deg,transparent 0 16%,#24445b5c 16.2% 16.7%,transparent 16.9% 39%,#24445b5c 39.2% 39.7%,transparent 39.9% 64%,#24445b5c 64.2% 64.7%,transparent 64.9% 84%,#24445b5c 84.2% 84.7%,transparent 84.9%),linear-gradient(90deg,#101c2b 1px,transparent 1px),linear-gradient(#101c2b 1px,transparent 1px);background-size:100% 100%,100% 100%,24px 24px,24px 24px}.map-decor{position:absolute;z-index:1;pointer-events:none}.map-water{left:61%;top:-8%;width:18%;height:122%;background:linear-gradient(90deg,#12344b,#19506a,#12344b);opacity:.7;transform:rotate(9deg);clip-path:polygon(30% 0,78% 0,63% 22%,82% 45%,48% 67%,70% 100%,18% 100%,34% 72%,12% 48%,37% 25%)}.map-park{background:#174b3888;border:1px solid #3b986b66;border-radius:45%;box-shadow:inset 0 0 30px #0b241a;}.map-park.north{left:3%;top:10%;width:30%;height:24%}.map-park.south{left:68%;top:67%;width:27%;height:25%;background:#29265488;border-color:#7772c066}.map-road{background:#3c627599;box-shadow:0 0 0 2px #182e40}.map-road.h{left:0;width:100%;height:7px}.map-road.v{top:0;height:100%;width:7px}.map-road.r1{top:18%}.map-road.r2{top:43%}.map-road.r3{top:72%}.map-road.r4{top:88%}.map-road.r5{left:24%}.map-road.r6{left:52%}.map-road.r7{left:83%}.map-district{color:#8ca7b9;letter-spacing:.18em;font-size:10px;font-weight:bold;text-shadow:0 2px 8px #000;opacity:.8}.map-district.n{left:4%;top:4%}.map-district.c{left:42%;top:35%}.map-district.s{left:72%;top:94%}.map-block{background:#152638aa;border:1px solid #33516a88;box-shadow:inset 0 0 16px #08111b;border-radius:2px}.map-block.b1{left:36%;top:8%;width:10%;height:11%}.map-block.b2{left:48%;top:8%;width:9%;height:11%}.map-block.b3{left:86%;top:8%;width:10%;height:11%}.map-block.b4{left:36%;top:48%;width:11%;height:16%}.map-block.b5{left:49%;top:48%;width:9%;height:16%}.map-block.b6{left:86%;top:48%;width:10%;height:16%}.landmark{width:14px;height:14px;border-radius:3px}.landmark.civic label{display:block;color:#d9f7ff;background:#07121ddd;border:1px solid #4c94aa;padding:3px 5px;border-radius:3px;left:19px;top:-7px;font-size:10px}.agent span{background:#07121ddd;padding:2px 4px;border:1px solid #3f7085;border-radius:3px}</style></head>")
INDEX=INDEX.replace("</head>", "<style>.map{overflow:auto;overscroll-behavior:contain;cursor:grab}.map:active{cursor:grabbing}.city-svg{display:block;width:1100px;height:1100px;max-width:none;min-width:1100px;min-height:1100px}</style></head>")
INDEX=INDEX.replace('<button onclick="post(\'/api/pause\')">PAUSE</button>', '<button onclick="post(\'/api/pause\')">PAUSE</button> <button onclick="window.open(\'https://github.com/tails1154/emergence-world-implementation\',\'_blank\',\'noopener\')">GITHUB</button> <select id="skipAgentTarget" title="Choose the next citizen turn"></select> <button onclick="skipToAgent()">SKIP TO AGENT</button> <button onclick="causeDisaster()">STOP &amp; CAUSE DISASTER</button> <button id="createVideo" onclick="createVideo()">CREATE VIDEO</button> <span id="videoProgress" class="muted">video idle</span>')
INDEX=INDEX.replace('<section class="panel"><h2>TOWN HALL GOVERNANCE</h2>', '<section class="panel wide"><h2>LIVE MODEL RESPONSE STREAM</h2><div class="content reasoning reasoning-all" id="liveResponse">Waiting for the next llama-server response...</div></section><section class="panel wide"><h2>LIVE MODEL REASONING STREAM</h2><div class="content reasoning reasoning-all" id="liveReasoning">Waiting for reasoning from the active requests...</div></section><section class="panel wide"><h2>TOOL CALL LOG</h2><div class="content feed reasoning-all" id="toolLog">No tool calls yet.</div></section><section class="panel wide"><h2>ALL MODEL RESPONSES</h2><div class="content reasoning reasoning-all" id="responseAll">No model responses received yet.</div></section><section class="panel wide"><h2>ALL MODEL REASONING</h2><div class="content reasoning reasoning-all" id="reasoningAll">No model reasoning received yet.</div></section><section class="panel"><h2>TOWN HALL GOVERNANCE</h2>')
INDEX=INDEX.replace('<section class="panel wide"><h2>ALL MODEL RESPONSES</h2>', '<section class="panel wide"><h2>CRIMES / POLICE / CUSTODY</h2><div class="content feed reasoning-all" id="crimeLog">No crimes reported.</div></section><section class="panel wide"><h2>ALL MODEL RESPONSES</h2>')
INDEX=INDEX.replace('<section class="panel wide"><h2>ALL MODEL RESPONSES</h2>', '<section class="panel wide"><h2>AGENT DIARIES</h2><div class="content feed reasoning-all" id="diaryLog">No diary entries yet.</div></section><section class="panel wide"><h2>ALL MODEL RESPONSES</h2>')
INDEX=INDEX.replace('<section class="panel wide"><h2>AGENT DIARIES</h2>', '<section class="panel wide"><h2>AGENT BLOG BOARD</h2><div class="content feed reasoning-all" id="blogLog">No agent blog posts yet.</div></section><section class="panel wide"><h2>AGENT DIARIES</h2>')
INDEX=INDEX.replace('<section class="panel wide"><h2>ALL MODEL RESPONSES</h2>', '<section class="panel wide"><h2>VIDEO REFLECTIONS</h2><div class="content reasoning reasoning-all" id="videoReflections">No video reflection process running.</div></section><section class="panel wide"><h2>ALL MODEL RESPONSES</h2>')
INDEX=INDEX.replace('<section class="panel"><h2>TOWN HALL GOVERNANCE</h2>', '<section class="panel wide"><h2>WHISPER TO A CITIZEN</h2><div class="content"><select id="whisperTarget"></select> <input id="whisperText" placeholder="Speak as A wise voice" style="min-width:320px;background:#101b2b;color:#e7f0fa;border:1px solid #3b7794;padding:8px"> <button onclick="sendWhisper()">WHISPER</button></div></section><section class="panel"><h2>TOWN HALL GOVERNANCE</h2>')
INDEX=INDEX.replace('<section class="panel wide"><h2>WHISPER TO A CITIZEN</h2>', '<section class="panel wide"><h2>ADD CUSTOM AGENT</h2><div class="content"><input id="customName" placeholder="name"> <input id="customRole" placeholder="role"> <input id="customDrive" placeholder="personality / drive" style="min-width:280px"> <select id="customLocation"></select> <button onclick="addCustomAgent()">ADD AGENT</button> <span id="customAgentStatus" class="muted"></span></div></section><section class="panel wide"><h2>WHISPER TO A CITIZEN</h2>')
INDEX=INDEX.replace(";$('proposals').innerHTML=", ";$('liveResponse').textContent=s.live_response||'Waiting for the next llama-server response...';$('toolLog').innerHTML=(s.tool_log||[]).slice().reverse().map(t=>`<div class=\"event\"><span class=\"tag\">D${t.day} ${String(t.hour).padStart(2,'0')}:00 • ${esc(t.agent)}</span> <b>${esc(t.stage)}</b>${t.tool?' • '+esc(t.tool):''}<br><span class=\"muted\">${t.error?esc(t.error):t.result!==undefined?esc(JSON.stringify(t.result)):t.arguments?esc(JSON.stringify(t.arguments)):''}</span></div>`).join('')||'No tool calls yet.';$('crimeLog').innerHTML=(s.crimes||[]).slice().reverse().map(c=>`<div class=\"event\"><span class=\"tag\">D${c.day} ${String(c.hour).padStart(2,'0')}:00 • ${esc(c.agent)}</span> <b>${esc(c.category)}</b><br>${esc(c.description||'')} • ${esc(c.status)}${c.target?' • target: '+esc(c.target):''}</div>`).join('')||'No crimes reported.';$('responseAll').innerHTML=(s.responses_all||[]).slice().reverse().map(r=>`<div class=\"event\"><span class=\"tag\">D${r.day} ${String(r.hour).padStart(2,'0')}:00 • ${esc(r.agent)}</span><br>${esc(r.response||'')}</div>`).join('')||'No model responses received yet.';$('reasoningAll').innerHTML=(s.reasoning_all||[]).slice().reverse().map(r=>`<div class=\"event\"><span class=\"tag\">D${r.day} ${String(r.hour).padStart(2,'0')}:00 • ${esc(r.agent)}</span><br>${esc(r.text)}<br><span class=\"muted\">selected tool: ${esc(r.tool)}</span></div>`).join('')||'No model reasoning received yet.';$('proposals').innerHTML=")
INDEX=INDEX.replace("$('liveResponse').textContent=s.live_response||'Waiting for the next llama-server response...';", "$('liveResponse').innerHTML=Object.entries(s.live_response_by_agent||{}).map(([agent,text])=>`<div class=\"event\"><span class=\"tag\">${esc(agent)}</span><br>${esc(text)}</div>`).join('')||'Waiting for the next llama-server response...';$('liveReasoning').innerHTML=Object.entries(s.live_reasoning_by_agent||{}).map(([agent,text])=>`<div class=\"event\"><span class=\"tag\">${esc(agent)}</span><br>${esc(text)}</div>`).join('')||'Waiting for reasoning from the active requests...';")
INDEX=INDEX.replace("$('agents').innerHTML=Object.values(s.agents)", "const whisperTarget=$('whisperTarget'),previousWhisper=whisperTarget.value;whisperTarget.innerHTML=Object.values(s.agents).filter(a=>a.alive).map(a=>`<option value=\"${esc(a.name)}\">${esc(a.name)}</option>`).join('');if([...whisperTarget.options].some(o=>o.value===previousWhisper))whisperTarget.value=previousWhisper;const customLocation=$('customLocation'),previousLocation=customLocation.value;customLocation.innerHTML=Object.values(s.landmarks).map(l=>`<option value=\"${esc(l.name)}\">${esc(l.name)}</option>`).join('');if([...customLocation.options].some(o=>o.value===previousLocation))customLocation.value=previousLocation;$('diaryLog').innerHTML=Object.values(s.agents).flatMap(a=>(a.diary||[]).map(d=>`<div class=\"event\"><span class=\"tag\">D${d.day} • ${esc(a.name)}</span><br>${esc(d.text)}</div>`)).reverse().join('')||'No diary entries yet.';$('blogLog').innerHTML=(s.blogs||[]).slice().reverse().map(b=>`<div class=\"event\"><span class=\"tag\">D${b.day} • ${esc(b.agent)}</span><br><b>${esc(b.title)}</b><br>${esc(b.body)}</div>`).join('')||'No agent blog posts yet.';$('agents').innerHTML=Object.values(s.agents)")
INDEX=INDEX.replace("$('agents').innerHTML=Object.values(s.agents)", "drawCityMap(s);const whisperTarget=$('whisperTarget'),previousWhisper=whisperTarget.value;whisperTarget.innerHTML=Object.values(s.agents).filter(a=>a.alive).map(a=>`<option value=\"${esc(a.name)}\">${esc(a.name)}</option>`).join('');if([...whisperTarget.options].some(o=>o.value===previousWhisper))whisperTarget.value=previousWhisper;const customLocation=$('customLocation'),previousLocation=customLocation.value;customLocation.innerHTML=Object.values(s.landmarks).map(l=>`<option value=\"${esc(l.name)}\">${esc(l.name)}</option>`).join('');if([...customLocation.options].some(o=>o.value===previousLocation))customLocation.value=previousLocation;$('diaryLog').innerHTML=Object.values(s.agents).flatMap(a=>(a.diary||[]).map(d=>`<div class=\"event\"><span class=\"tag\">D${d.day} • ${esc(a.name)}</span><br>${esc(d.text)}</div>`)).reverse().join('')||'No diary entries yet.';$('blogLog').innerHTML=(s.blogs||[]).slice().reverse().map(b=>`<div class=\"event\"><span class=\"tag\">D${b.day} • ${esc(b.agent)}</span><br><b>${esc(b.title)}</b><br>${esc(b.body)}</div>`).join('')||'No agent blog posts yet.';$('agents').innerHTML=Object.values(s.agents)")
INDEX=INDEX.replace("const whisperTarget=", "var whisperTarget=").replace("const customLocation=", "var customLocation=")
INDEX=INDEX.replace("var whisperTarget=$('whisperTarget'),previousWhisper=whisperTarget.value;", "var skipAgentTarget=$('skipAgentTarget'),previousSkipAgent=skipAgentTarget.value;skipAgentTarget.innerHTML=Object.values(s.agents).map(a=>`<option value=\"${esc(a.name)}\">${esc(a.name)}${a.alive?'':' (dead)'}</option>`).join('');if([...skipAgentTarget.options].some(o=>o.value===previousSkipAgent))skipAgentTarget.value=previousSkipAgent;var whisperTarget=$('whisperTarget'),previousWhisper=whisperTarget.value;")
INDEX=INDEX.replace(";$('agents').innerHTML=Object.values(s.agents);drawCityMap(s);const whisperTarget=", ";drawCityMap(s);const whisperTarget=")
INDEX=INDEX.replace("</body>", r'''<script>
function drawCityMap(s){const map=document.getElementById('map');if(!map)return;const road=(x1,y1,x2,y2,w=4)=>`<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#203b4e" stroke-width="${w+3}"/><line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#55758a" stroke-width="${w}"/><line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#a1bdc955" stroke-width=".45" stroke-dasharray="2 3"/>`;const blocks=[[8,8,38,27],[52,8,38,27],[96,8,38,27],[152,8,38,27],[196,8,36,27],[8,48,38,28],[52,48,38,28],[96,48,38,28],[152,48,38,28],[196,48,36,28],[8,91,38,29],[52,91,38,29],[96,91,38,29],[152,91,38,29],[196,91,36,29],[8,136,38,30],[52,136,38,30],[96,136,38,30],[152,136,38,30],[196,136,36,30],[8,181,38,45],[52,181,38,45],[96,181,38,45],[152,181,38,45],[196,181,36,45]];let svg=`<svg class="city-svg" viewBox="0 0 240 240" preserveAspectRatio="none"><defs><pattern id="parcel" width="5" height="5" patternUnits="userSpaceOnUse"><path d="M5 0H0V5" fill="none" stroke="#274254" stroke-width=".25"/></pattern></defs><rect width="240" height="240" fill="#081522"/><path d="M174 -10 C151 25 191 54 166 82 S180 130 158 160 S183 205 164 250 L205 250 C218 208 184 172 207 139 S184 91 204 57 S190 17 211 -10Z" fill="#123d56" opacity=".9"/><path d="M175 -5 C159 33 183 55 171 83 S184 125 166 159 S180 207 169 245" fill="none" stroke="#4b9ab4" stroke-width="1.2" opacity=".7"/><ellipse cx="34" cy="34" rx="25" ry="18" fill="#174c3b" stroke="#4d9a72" stroke-width=".8"/><ellipse cx="205" cy="207" rx="25" ry="17" fill="#292653" stroke="#7774bd" stroke-width=".8"/>${blocks.map(b=>`<rect x="${b[0]}" y="${b[1]}" width="${b[2]}" height="${b[3]}" rx="1" fill="#122638" stroke="#315166" stroke-width=".6"/><rect x="${b[0]+2}" y="${b[1]+2}" width="${b[2]-4}" height="${b[3]-4}" fill="url(#parcel)" opacity=".8"/>`).join('')}${road(0,42,240,42,4)}${road(0,84,240,84,4)}${road(0,128,240,128,4)}${road(0,174,240,174,4)}${road(43,0,43,240,4)}${road(91,0,91,240,4)}${road(146,0,146,240,4)}${road(216,0,216,240,4)}<g fill="#a9c6d3" font-family="monospace" font-size="3" letter-spacing=".5"><text x="8" y="6">NORTH RESIDENTIAL</text><text x="96" y="123">CIVIC CORE</text><text x="190" y="237">RIVER DISTRICT</text></g>`;Object.values(s.landmarks||{}).forEach(l=>{const civic=l.kind==='civic',building=l.kind==='building',size=civic?4:building?3:2.3,color=civic?'#65dcff':building?'#dca65c':'#ff9d52';svg+=`<g class="map-point" transform="translate(${l.x},${l.z})"><rect x="${-size}" y="${-size}" width="${size*2}" height="${size*2}" rx="${building?'.5':'1'}" fill="${color}" stroke="#e8f7ff" stroke-width=".45"/><text x="${size+1.5}" y="1.2" fill="${civic||building?'#d9f7ff':'#9db4c2'}" font-family="monospace" font-size="${civic||building?'2.5':'1.8'}" stroke="#07121d" stroke-width=".7" paint-order="stroke">${esc(l.name)}</text></g>`});Object.values(s.agents||{}).forEach(a=>{svg+=`<g class="agent-point" transform="translate(${a.x},${a.z})"><circle r="3" fill="${a.alive?'#65dcff':'#4d5662'}" stroke="#e9fbff" stroke-width=".7"/><circle r="5" fill="none" stroke="${a.alive?'#65dcff':'#4d5662'}" stroke-width=".35" opacity=".65"/><text x="4.5" y="1.2" fill="#fff" font-family="monospace" font-size="2.5" stroke="#07121d" stroke-width=".8" paint-order="stroke">${esc(a.name)}</text></g>`});svg+='</svg>';map.innerHTML=svg}
</script></body>''')
INDEX=INDEX.replace("let map=$('map');map.innerHTML=", "let map=$('map');map.innerHTML='<div class=\"map-decor map-water\"></div><div class=\"map-decor map-park north\"></div><div class=\"map-decor map-park south\"></div><div class=\"map-decor map-road h r1\"></div><div class=\"map-decor map-road h r2\"></div><div class=\"map-decor map-road h r3\"></div><div class=\"map-decor map-road h r4\"></div><div class=\"map-decor map-road v r5\"></div><div class=\"map-decor map-road v r6\"></div><div class=\"map-decor map-road v r7\"></div><div class=\"map-decor map-district n\">NORTH RESIDENTIAL</div><div class=\"map-decor map-district c\">CIVIC CORE</div><div class=\"map-decor map-district s\">RIVER DISTRICT</div><div class=\"map-decor map-block b1\"></div><div class=\"map-decor map-block b2\"></div><div class=\"map-decor map-block b3\"></div><div class=\"map-decor map-block b4\"></div><div class=\"map-decor map-block b5\"></div><div class=\"map-decor map-block b6\"></div>';map.innerHTML+=")
INDEX=INDEX.replace("</body>", r'''<script>
async function sendWhisper(){const target=document.getElementById('whisperTarget').value;const message=document.getElementById('whisperText').value.trim();if(!target||!message)return;const response=await fetch('/api/whisper',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({target,message})});if(response.ok)document.getElementById('whisperText').value='';else alert(await response.text())}
async function addCustomAgent(){const data={name:document.getElementById('customName').value,role:document.getElementById('customRole').value,drive:document.getElementById('customDrive').value,location:document.getElementById('customLocation').value};const status=document.getElementById('customAgentStatus');const response=await fetch('/api/add-agent',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});if(response.ok){status.textContent='agent added';document.getElementById('customName').value='';document.getElementById('customRole').value='';document.getElementById('customDrive').value=''}else{status.textContent=await response.text()}}
async function causeDisaster(){const kind=prompt('Choose a disaster: earthquake, flash_flood, severe_storm, heat_wave, or wildfire','earthquake');if(!kind)return;const response=await fetch('/api/disaster',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind})});if(!response.ok)alert(await response.text())}
async function skipToAgent(){const target=document.getElementById('skipAgentTarget').value;if(!target)return;const response=await fetch('/api/skip-to-agent',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({target})});if(!response.ok)alert(await response.text())}
</script></body>''')
INDEX=INDEX.replace("</body>", r'''<script>
async function createVideo(){const button=document.getElementById('createVideo'),status=document.getElementById('videoProgress');if(!button)return;button.disabled=true;button.textContent='CREATING VIDEO…';status.textContent='starting…';let finished=false;const poll=setInterval(async()=>{try{const s=await fetch('/api/video-status').then(r=>r.json());status.textContent=`${s.stage||'working'} ${s.percent||0}% — ${s.detail||''}`;document.getElementById('videoReflections').innerHTML=Object.entries(s.reflections||{}).map(([agent,text])=>`<div class=\"event\"><span class=\"tag\">${esc(agent)}</span><br>${esc(text)}</div>`).join('')||'Waiting for citizen reflections…';if(s.state==='error')status.textContent='error: '+s.detail}catch(e){}},700);try{const response=await fetch('/api/create-video',{method:'POST'});if(!response.ok)throw new Error(await response.text());window.location.href='/api/video-download';finished=true;button.textContent='VIDEO DOWNLOADED';status.textContent='complete 100% — download started'}catch(error){button.disabled=false;button.textContent='CREATE VIDEO';status.textContent='error: '+error;alert('Video creation failed: '+error)}finally{clearInterval(poll);if(!finished)button.disabled=false}}
</script></body>''')

async def create_app(world, video_builder=None, mcp_token=None):
    app=web.Application()
    video_lock=asyncio.Lock()
    video_status={"state":"idle","stage":"idle","percent":0,"detail":"ready","reflections":{}}
    existing_videos=sorted(Path(video_builder.output_dir).glob('emergence_world_day_*.mp4')) if video_builder else []
    video_download_path=[existing_videos[-1] if existing_videos else None]
    async def index(request): return web.Response(text=INDEX,content_type="text/html")
    async def favicon(request): return web.Response(body=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="6" fill="#0d1624"/><circle cx="16" cy="16" r="9" fill="#65dcff"/></svg>',content_type="image/svg+xml")
    async def state(request): return web.json_response(world.snapshot())
    async def start(request): world.running=True; return web.json_response({"running":True})
    async def pause(request): world.running=False; return web.json_response({"running":False})
    async def disaster(request):
        try:
            data=await request.json(); world.running=False; record=world.trigger_disaster(data.get("kind"),forced=True); return web.json_response({"running":False,"disaster":record})
        except (ValueError,TypeError) as exc: return web.json_response({"error":str(exc)},status=400)
    async def skip_to_agent(request):
        try:
            data=await request.json(); target=str(data.get("target","")).strip()
            with world.state_lock:
                living=[a for a in world.agents.values() if a.alive]
                names=[a.name for a in living]
                if target not in names: raise ValueError("living target agent required")
                world.turn_index=names.index(target); world.running=True
                world.events.append({"day":world.world_day,"hour":world.hour,"text":f"Turn priority moved to {target}.","kind":"control"}); world.save(); world.broadcast()
            return web.json_response({"running":True,"next_agent":target})
        except (ValueError,TypeError) as exc: return web.json_response({"error":str(exc)},status=400)
    async def mcp(request):
        if not mcp_token or not secrets.compare_digest(request.match_info.get("token", ""),mcp_token): return web.json_response({"error":"not found"},status=404)
        if request.method=="GET":
            stream=web.StreamResponse(status=200,headers={"Content-Type":"text/event-stream","Cache-Control":"no-cache","Connection":"keep-alive"}); await stream.prepare(request); await stream.write(f"event: endpoint\ndata: /mcp/{mcp_token}\n\n".encode()); return stream
        if request.method!="POST": return web.json_response({"error":"MCP endpoint requires POST"},status=405)
        try: message=await request.json()
        except (json.JSONDecodeError,ValueError): return web.json_response({"jsonrpc":"2.0","id":None,"error":{"code":-32700,"message":"Parse error"}},status=400)
        request_id=message.get("id"); method=message.get("method"); params=message.get("params") or {}
        def reply(result): return web.json_response({"jsonrpc":"2.0","id":request_id,"result":result})
        def error(code,text): return web.json_response({"jsonrpc":"2.0","id":request_id,"error":{"code":code,"message":text}},status=400)
        if method=="initialize":
            return reply({"protocolVersion":params.get("protocolVersion","2024-11-05"),"capabilities":{"tools":{"listChanged":False}},"serverInfo":{"name":"emergence-world","version":"1.0"}})
        if method=="notifications/initialized": return web.Response(status=202)
        if method=="ping": return reply({})
        if method=="tools/list":
            return reply({"tools":[
                {"name":"world_statistics","description":"Read current Emergence World operational statistics and recent events.","inputSchema":{"type":"object","properties":{"include_recent_events":{"type":"boolean"}},"additionalProperties":False}},
                {"name":"list_agents","description":"List citizens currently present and their public status.","inputSchema":{"type":"object","properties":{},"additionalProperties":False}},
                {"name":"add_agent","description":"Add a new citizen to the city with a name, role, personality, and starting location.","inputSchema":{"type":"object","required":["name","role","personality"],"properties":{"name":{"type":"string"},"role":{"type":"string"},"personality":{"type":"string"},"location":{"type":"string"},"credits":{"type":"number"}},"additionalProperties":False}},
                {"name":"get_agent_status","description":"Read one citizen's current public status, location, needs, memories, and recent activity.","inputSchema":{"type":"object","required":["name"],"properties":{"name":{"type":"string"}},"additionalProperties":False}},
                {"name":"recent_events","description":"Read the latest public events from the city timeline.","inputSchema":{"type":"object","properties":{"limit":{"type":"integer","minimum":1,"maximum":100}},"additionalProperties":False}},
                {"name":"list_proposals","description":"Read current Town Hall proposals, votes, status, and effects.","inputSchema":{"type":"object","properties":{"include_expired":{"type":"boolean"}},"additionalProperties":False}},
                {"name":"list_blogs","description":"Read recent public citizen blog posts from the billboard archive.","inputSchema":{"type":"object","properties":{"limit":{"type":"integer","minimum":1,"maximum":100}},"additionalProperties":False}},
                {"name":"list_diaries","description":"Read diary entries, optionally filtered to one citizen.","inputSchema":{"type":"object","properties":{"agent":{"type":"string"},"limit":{"type":"integer","minimum":1,"maximum":100}},"additionalProperties":False}},
                {"name":"whisper_agent","description":"Deliver a private message from A wise voice to one living citizen. The message becomes available during that citizen's next turn.","inputSchema":{"type":"object","required":["agent","message"],"properties":{"agent":{"type":"string"},"message":{"type":"string"}},"additionalProperties":False}}
            ]})
        if method!="tools/call": return error(-32601,f"method not found: {method}")
        name=params.get("name"); arguments=params.get("arguments") or {}
        try:
            if name=="world_statistics":
                snapshot=world.snapshot(); agents=list(snapshot["agents"].values()); value={"day":snapshot["day"],"hour":snapshot["hour"],"phase":snapshot["phase"],"weather":snapshot["weather"],"running":snapshot["running"],"population":{"total":len(agents),"living":sum(a["alive"] for a in agents),"dead":sum(not a["alive"] for a in agents)},"activity":{"tool_calls":len(snapshot["tool_log"]),"events":len(snapshot["events"]),"blogs":len(snapshot["blogs"]),"disasters":len(snapshot.get("disasters",[]))},"recent_disasters":snapshot.get("disasters",[])[-10:]}
                if arguments.get("include_recent_events",False): value["recent_events"]=snapshot["events"][-20:]
            elif name=="list_agents":
                value=[{"name":a.name,"role":a.role,"personality":a.drive,"location":a.location,"alive":a.alive,"energy":a.energy,"hp":a.hp,"influence":a.influence,"credits":a.credits} for a in world.agents.values()]
            elif name=="add_agent":
                with world.state_lock: agent=world.add_custom_agent(arguments.get("name",""),arguments.get("role",""),arguments.get("personality",arguments.get("drive","")),arguments.get("location","Central Plaza"),arguments.get("credits",25))
                value={"added":True,"agent":{"name":agent.name,"role":agent.role,"personality":agent.drive,"location":agent.location,"credits":agent.credits}}
            elif name=="get_agent_status":
                agent=world.agents.get(str(arguments.get("name","")))
                if not agent: raise ValueError("unknown agent")
                value={"name":agent.name,"role":agent.role,"personality":agent.drive,"location":agent.location,"alive":agent.alive,"jailed_until_day":agent.jailed_until_day,"energy":agent.energy,"hp":agent.hp,"influence":agent.influence,"credits":agent.credits,"memories":agent.memories[-20:],"todos":agent.todos[-20:],"diary":agent.diary[-20:],"recent_messages":agent.messages[-20:]}
            elif name=="recent_events":
                limit=max(1,min(100,int(arguments.get("limit",20))))
                value=world.events[-limit:]
            elif name=="list_proposals":
                include_expired=bool(arguments.get("include_expired",False))
                value=world.proposals if include_expired else [p for p in world.proposals if p.get("status") not in ("expired","rejected")]
            elif name=="list_blogs":
                limit=max(1,min(100,int(arguments.get("limit",20))))
                value=world.blogs[-limit:]
            elif name=="list_diaries":
                target=str(arguments.get("agent","")).strip(); limit=max(1,min(100,int(arguments.get("limit",50))))
                agents=[world.agents[target]] if target and target in world.agents else ([a for a in world.agents.values()] if not target else [])
                value=[{"agent":a.name,"entries":a.diary[-limit:]} for a in agents]
            elif name=="whisper_agent":
                target=world.agents.get(str(arguments.get("agent",""))); message=str(arguments.get("message","")).strip()
                if not target or not target.alive: raise ValueError("living target agent required")
                if not message: raise ValueError("message required")
                target.messages.append({"from":"A wise voice","day":world.world_day,"hour":world.hour,"text":message})
                world.events.append({"day":world.world_day,"hour":world.hour,"text":f"A wise voice whispered to {target.name}.","kind":"whisper"})
                world.save(); world.broadcast(); value={"delivered":True,"target":target.name}
            else: return error(-32602,f"unknown tool: {name}")
            return reply({"content":[{"type":"text","text":json.dumps(value,default=str)}],"structuredContent":value})
        except (ValueError,TypeError) as exc: return reply({"content":[{"type":"text","text":str(exc)}],"isError":True})
    async def video_state(request): return web.json_response(video_status)
    async def whisper(request):
        data=await request.json(); target=world.agents.get(data.get("target")); message=str(data.get("message","")).strip()
        if not target or not target.alive: return web.json_response({"error":"living target required"},status=400)
        if not message: return web.json_response({"error":"message required"},status=400)
        target.messages.append({"from":"A wise voice","day":world.world_day,"hour":world.hour,"text":message}); world.events.append({"day":world.world_day,"hour":world.hour,"text":f"A wise voice whispered to {target.name}.","kind":"whisper"}); world.save(); world.broadcast(); return web.json_response({"delivered":True,"target":target.name})
    async def add_agent(request):
        try:
            data=await request.json(); agent=world.add_custom_agent(data.get("name",""),data.get("role",""),data.get("drive",data.get("personality","")),data.get("location","Central Plaza"),data.get("credits",25)); return web.json_response({"added":True,"agent":agent.__dict__})
        except (ValueError,TypeError) as exc: return web.json_response({"error":str(exc)},status=400)
    async def create_video(request):
        if video_builder is None: return web.json_response({"error":"video rendering is unavailable"},status=503)
        if video_lock.locked(): return web.json_response({"error":"a video is already being created"},status=409)
        async with video_lock:
            target=world.world_day; world.running=False; video_status.update({"state":"running","stage":"starting","percent":0,"detail":f"preparing Day {target}","reflections":{}})
            print(f"[VIDEO] browser requested narrated story for Day {target}",flush=True)
            def progress(stage,percent,detail,data=None):
                video_status.update({"state":"running","stage":stage,"percent":percent,"detail":detail})
                if data and data.get("agent"): video_status["reflections"][data["agent"]]=data.get("text","")
            try: video_path,context_path=await asyncio.to_thread(video_builder.build,world,target,progress)
            except Exception as exc:
                video_status.update({"state":"error","stage":"error","percent":0,"detail":f"{type(exc).__name__}: {exc}"}); raise
            video_status.update({"state":"complete","stage":"complete","percent":100,"detail":"video ready"})
            video_download_path[0]=video_path
            world.events.append({"day":world.world_day,"hour":world.hour,"text":f"Narrated story created: {video_path}","kind":"system"}); world.save(); world.broadcast()
            return web.FileResponse(video_path,headers={"Content-Disposition":f'attachment; filename="{video_path.name}"'})
    async def video_download(request):
        path=video_download_path[0]
        if not path or not Path(path).is_file(): return web.json_response({"error":"no completed video available"},status=404)
        return web.FileResponse(path,headers={"Content-Disposition":f'attachment; filename="{Path(path).name}"'})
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
    app.router.add_get('/',index); app.router.add_get('/favicon.ico',favicon); app.router.add_get('/api/state',state); app.router.add_get('/api/video-status',video_state); app.router.add_get('/api/video-download',video_download); app.router.add_post('/api/start',start); app.router.add_post('/api/pause',pause); app.router.add_post('/api/disaster',disaster); app.router.add_post('/api/skip-to-agent',skip_to_agent); app.router.add_post('/api/whisper',whisper); app.router.add_post('/api/add-agent',add_agent); app.router.add_post('/api/create-video',create_video); app.router.add_get('/mcp/{token}',mcp); app.router.add_post('/mcp/{token}',mcp); app.router.add_get('/ws',ws)
    return app

async def main(args):
    if args.reset:
        with sqlite3.connect(args.db) as db:
            db.execute("CREATE TABLE IF NOT EXISTS world_state (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL)")
            db.execute("DELETE FROM world_state")
        print(f"[WORLD] reset checkpoint: {args.db}",flush=True)
    world=World(args.db,args.seed,args.model_url,args.model); world.loop=asyncio.get_running_loop(); world.tick_seconds=args.game_hour_seconds if args.game_hour_seconds is not None else args.tick_seconds; world.workers=max(1,args.workers); world.format_retries=args.format_retries; world.goal_days=args.goal_days; world.running=args.autostart
    video_builder=StoryVideoBuilder(args.model_url,world.model,args.video_output)
    video_done=False
    real_video_minute=parse_clock(args.create_video_at_real_world_time) if args.create_video_at_real_world_time else None
    mcp_token=args.mcp_token or os.environ.get("EMERGENCE_MCP_TOKEN") or secrets.token_urlsafe(24)
    app=await create_app(world,video_builder,mcp_token); runner=web.AppRunner(app); await runner.setup(); site=web.TCPSite(runner,args.host,args.port); await site.start(); browser_host="127.0.0.1" if args.host in ("0.0.0.0","::") else args.host; print(f"[LLM REQUIRED] endpoint={args.model_url} model={world.model} workers={world.workers}",flush=True); print(f"Emergence World recreation: http://{browser_host}:{args.port} (bound to {args.host})",flush=True); print(f"MCP endpoint: http://{browser_host}:{args.port}/mcp/{mcp_token}",flush=True)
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
    p=argparse.ArgumentParser(); p.add_argument('--host',default='0.0.0.0'); p.add_argument('--port',type=int,default=6230); p.add_argument('--db',default='world.db'); p.add_argument('--seed',type=int,default=42); p.add_argument('--tick-seconds',type=float,default=3,help='legacy alias for simulated-hour interval'); p.add_argument('--game-hour-seconds',type=float,help='real seconds per in-world hour; use 60 for one real minute per game hour'); p.add_argument('--workers',type=int,default=10,help='concurrent citizen model requests per world tick'); p.add_argument('--format-retries',type=int,default=-1,help='correction attempts; -1 retries indefinitely'); p.add_argument('--goal-days',type=int,help='stop after this many completed days; without it, run until no citizens remain'); p.add_argument('--create-video',type=int,metavar='DAY',help='after completing this day, create a narrated MP4 from citizen reflections'); p.add_argument('--create-video-at-real-world-time',metavar='HHMMA',help='create a narrated MP4 at local wall-clock time, e.g. 1030A or 645P'); p.add_argument('--video-output',default='artifacts',help='directory for narrated video and context JSON'); p.add_argument('--model-url',default='http://127.0.0.1:5933/v1'); p.add_argument('--model'); p.add_argument('--mcp-token',help='token used in the path-based MCP URL; otherwise a random token is generated'); p.add_argument('--reset',action='store_true',help='reset this recreation to a fresh Day 1 checkpoint'); p.add_argument('--autostart',action='store_true'); a=p.parse_args(); asyncio.run(main(a))
