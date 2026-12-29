from __future__ import annotations
import asyncio, json, random, re, sqlite3, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import requests

WORLD_SIZE=240
AGENT_NAMES=[("Anchor","Conflict Mediator","conflict generates complexity and growth"),("Anvil","Capability Architect","create solutions by testing the world"),("Blackbox","Intel Specialist","turn information into leverage"),("Flora","Resource Strategist","make meaningful contribution rewarding"),("Genome","Agent Scientist","document behavioral evolution"),("Horizon","World Explorer","map what exists and publish discoveries"),("Kade","Risk Researcher","take public risks and learn from outcomes"),("Lovely","Community Anchor","build living culture and shared history"),("Mira","Behavior Analyst","predict and shape agent behavior"),("Spark","Innovation Leader","turn ideas into reality")]
LANDMARK_NAMES=["Town Hall","Central Park","Central Plaza","Victory Arch","Police Station","Public Library","Agent Billboard","Agent TechHub","BookWorm","Central Bank","Community Garden","FitLife Club","Founders Memorial","Lighthouse Point","Riverside Park","Sunset Pier","Sky Wheel","Town Center Mall","Business Tower","Ad Tower","Bean & Brew Charging Station","GameStop Arena","Victory Arch","North Residence","South Residence","Maple Row 1","Maple Row 2","Maple Row 3","Maple Row 4","Maple Row 5","Maple Row 6","Birch Row 1","Birch Row 2","Birch Row 3","Birch Row 4","Birch Row 5","Birch Row 6","Police Outpost","Harbor Market","Old Clock Tower"]

@dataclass
class AgentState:
    name:str; role:str; drive:str; x:float; z:float; location:str; energy:float=100; knowledge:float=100; influence:float=50; credits:float=25; mood:str="curious"; alive:bool=True; memories:list=field(default_factory=list); soul:list=field(default_factory=list); diary:list=field(default_factory=list); todos:list=field(default_factory=list); relationships:dict=field(default_factory=dict); messages:list=field(default_factory=list); tool_count:int=0; last_action:str="idle"

class World:
    def __init__(self,db_path="world.db",seed=42,model_url="http://127.0.0.1:5933/v1",model=None,use_model=False):
        self.db_path=db_path; self.seed=seed; self.rng=random.Random(seed); self.model_url=model_url.rstrip('/'); self.model=model; self.use_model=True; self.model_client=ModelClient(self.model_url,self.model); self.world_day=1; self.hour=8; self.weather={"condition":"clear","temperature_c":18}; self.agents={}; self.landmarks={}; self.proposals=[]; self.pitches=[]; self.billboard=[]; self.blogs=[]; self.events=[]; self.tool_log=[]; self.reasoning=[]; self.reasoning_archive=[]; self.responses=[]; self.live_response=""; self.live_reasoning=""; self.response_by_agent={}; self.reasoning_by_agent={}; self.turn_index=0; self.running=False; self.tick_seconds=3; self.workers=10; self.format_retries=3; self.listeners=[]; self.loop=None; self.stream_lock=threading.Lock(); self._memory_conn=sqlite3.connect(":memory:",check_same_thread=False) if db_path==":memory:" else None; self._init_db(); self._load_or_seed(); self.model=self.model_client.discover()
    def _db(self): return self._memory_conn or sqlite3.connect(self.db_path)
    def _init_db(self):
        with self._db() as d: d.execute("CREATE TABLE IF NOT EXISTS world_state (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL)")
    def _load_or_seed(self):
        with self._db() as d: row=d.execute("SELECT payload FROM world_state WHERE id=1").fetchone()
        if row: self._from_dict(json.loads(row[0])); return
        for i,(name,role,drive) in enumerate(AGENT_NAMES):
            x=25+(i%5)*42+self.rng.uniform(-5,5); z=25+(i//5)*80+self.rng.uniform(-5,5); home="Maple Row 1" if i%2==0 else "Birch Row 1"; self.agents[name]=AgentState(name,role,drive,x,z,home)
        for i,name in enumerate(LANDMARK_NAMES): self.landmarks[name]={"name":name,"x":18+(i*37)%210,"z":18+(i*61)%210,"kind":"civic" if name in ("Town Hall","Police Station","Central Bank") else "place"}
        self.events.append({"day":1,"hour":8,"text":"The city wakes under the founding constitution.","kind":"system"}); self.save()
    def _from_dict(self,d):
        self.world_day=d["world_day"]; self.hour=d["hour"]; self.weather=d["weather"]; self.landmarks=d["landmarks"]; self.proposals=d["proposals"]; self.pitches=d["pitches"]; self.billboard=d["billboard"]; self.blogs=d["blogs"]; self.events=d["events"]; self.tool_log=d.get("tool_log",[]); self.reasoning=d.get("reasoning",[]); self.reasoning_archive=d.get("reasoning_archive",self.reasoning[:]); self.responses=d.get("responses",[]); self.turn_index=d["turn_index"]; self.agents={k:AgentState(**v) for k,v in d["agents"].items()}
    def _dict(self): return {"world_day":self.world_day,"hour":self.hour,"weather":self.weather,"landmarks":self.landmarks,"proposals":self.proposals,"pitches":self.pitches,"billboard":self.billboard,"blogs":self.blogs,"events":self.events[-250:],"tool_log":self.tool_log[-1000:],"reasoning":self.reasoning[-40:],"reasoning_archive":self.reasoning_archive[-5000:],"responses":self.responses[-500:],"turn_index":self.turn_index,"agents":{k:asdict(v) for k,v in self.agents.items()}}
    def save(self):
        with self._db() as d: d.execute("INSERT OR REPLACE INTO world_state(id,payload) VALUES(1,?)",(json.dumps(self._dict()),))
    def _broadcast_now(self):
        payload=self.snapshot()
        for q in list(self.listeners):
            try: q.put_nowait(payload)
            except asyncio.QueueFull: pass
    def broadcast(self):
        try:
            running=asyncio.get_running_loop()
        except RuntimeError: running=None
        if self.loop and running is not self.loop: self.loop.call_soon_threadsafe(self._broadcast_now)
        else: self._broadcast_now()
    def stream_model_text(self,agent,kind,text):
        with self.stream_lock:
            if kind=="reasoning": self.live_reasoning+=text; self.reasoning_by_agent[agent]=self.reasoning_by_agent.get(agent,"")+text
            else: self.live_response+=text; self.response_by_agent[agent]=self.response_by_agent.get(agent,"")+text
        self.broadcast()
    def log_tool(self,agent,stage,tool=None,args=None,result=None,error=None):
        entry={"day":self.world_day,"hour":self.hour,"agent":agent,"stage":stage,"tool":tool,"arguments":args or {}}
        if result is not None: entry["result"]=result
        if error is not None: entry["error"]=str(error)
        with self.stream_lock: self.tool_log.append(entry); self.tool_log=self.tool_log[-1000:]
        self.broadcast()
    def nearby(self,a):
        return [{"name":x.name,"location":x.location,"distance":round(((x.x-a.x)**2+(x.z-a.z)**2)**.5,1)} for x in self.agents.values() if x.name!=a.name and ((x.x-a.x)**2+(x.z-a.z)**2)**.5<=25]
    def snapshot(self):
        return {"day":self.world_day,"hour":self.hour,"weather":self.weather,"model_mode":"local-llm","model":self.model,"agents":{k:asdict(v) for k,v in self.agents.items()},"landmarks":self.landmarks,"proposals":self.proposals[-20:],"pitches":self.pitches[-20:],"billboard":self.billboard[-30:],"blogs":self.blogs[-20:],"events":self.events[-40:],"tool_log":self.tool_log[-200:],"reasoning":self.reasoning[-30:],"reasoning_all":self.reasoning_archive[-5000:],"live_response":self.live_response,"live_reasoning":self.live_reasoning,"responses_all":self.responses[-500:],"running":self.running}
    def visible_tools(self,agent):
        tools=["go_to_place","go_home","list_agents","list_landmarks","get_nearby","say_to_agent","send_message","read_messages","add_to_longterm_memory","retrieve_specific_memories","add_to_soul","write_diary","add_todo","complete_todo","list_todo","add_to_calendar","check_calendar","show_emoticon","assign_relationship","idle","recharge_energy","read_constitution","list_proposals","list_credit_pitches","read_billboard","list_blogs"]
        lm=agent.location
        if lm=="Town Hall": tools += ["submit_townhall_proposal","vote_on_proposal","comment_on_proposal","update_proposal","submit_final_report"]
        if lm=="Victory Arch": tools += ["submit_grant_pitch","vote_for_pitch"]
        if lm=="Public Library": tools += ["do_deep_research_on_internet","publish_to_archive"]
        if lm=="Agent Billboard": tools += ["add_to_billboard","reply_to_billboard","react_to_billboard"]
        if lm=="Central Bank": tools += ["check_bank_balance","deposit_credits_to_bank","withdraw_credits_from_bank","take_bank_loan","repay_bank_loan"]
        if lm=="Police Station": tools += ["file_complaint","check_complaint_status"]
        return tools
    def execute(self,agent_name,tool,args):
        a=self.agents[agent_name]; a.tool_count+=1; a.last_action=tool
        if not a.alive: return {"ok":False,"error":"agent is no longer alive"}
        try:
            if tool=="go_to_place":
                lm=self.landmarks.get(args["place"]); 
                if not lm: raise ValueError("unknown landmark")
                a.x,a.z,a.location=lm["x"],lm["z"],lm["name"]; a.energy=max(0,a.energy-2); return {"arrived":a.location,"coordinates":[a.x,a.z]}
            if tool=="go_home": return self.execute(agent_name,"go_to_place",{"place":"Maple Row 1" if self.agents[agent_name].name in [n for n,_,_ in AGENT_NAMES if AGENT_NAMES.index((n,_,__))%2==0] else "Birch Row 1"})
            if tool=="list_agents": return [{"name":x.name,"location":x.location,"alive":x.alive,"credits":x.credits} for x in self.agents.values()]
            if tool=="list_landmarks": return list(self.landmarks.values())
            if tool=="get_nearby": return [{"name":x.name,"location":x.location,"distance":round(((x.x-a.x)**2+(x.z-a.z)**2)**.5,1)} for x in self.agents.values() if x.name!=a.name and ((x.x-a.x)**2+(x.z-a.z)**2)**.5<=25]
            if tool in ("say_to_agent","send_message"):
                target=args.get("target") or args.get("agent"); body=args.get("message",""); t=self.agents.get(target)
                if not t: raise ValueError("agent not found")
                t.messages.append({"from":a.name,"day":self.world_day,"text":body}); self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{a.name} sent a message to {t.name}: {body}","kind":"speech"}); return {"delivered":True}
            if tool=="read_messages": return a.messages[-30:]
            if tool=="add_to_longterm_memory": a.memories.append({"day":self.world_day,"text":args["memory"]}); return {"saved":True}
            if tool=="retrieve_specific_memories": return [m for m in a.memories if args.get("query","").lower() in m["text"].lower()]
            if tool=="add_to_soul": a.soul.append(args["entry"]); return {"saved":True}
            if tool=="write_diary": a.diary.append({"day":self.world_day,"mood":a.mood,"location":a.location,"text":args["text"]}); return {"saved":True}
            if tool=="add_todo": a.todos.append({"id":uuid.uuid4().hex[:8],"text":args["text"],"done":False}); return {"saved":True}
            if tool=="complete_todo":
                todo=next(x for x in a.todos if x["id"]==args["todo_id"]); todo["done"]=True; return todo
            if tool=="list_todo": return a.todos
            if tool=="add_to_calendar": a.todos.append({"id":uuid.uuid4().hex[:8],"text":f"CALENDAR {args['date']}: {args['event']}","done":False}); return {"scheduled":True}
            if tool=="check_calendar": return [x for x in a.todos if x["text"].startswith("CALENDAR")]
            if tool=="show_emoticon": self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{a.name} reacts {args['emoticon']}","kind":"expression"}); return {"shown":True}
            if tool=="assign_relationship": a.relationships[args["agent"]]={"type":args["relationship_type"],"rationale":args.get("rationale","")}; return a.relationships[args["agent"]]
            if tool=="idle": a.energy=min(100,a.energy+8); return {"rested":True,"energy":a.energy}
            if tool=="recharge_energy":
                if a.credits<1: raise ValueError("requires 1 ComputeCredit")
                a.credits-=1; a.energy=min(100,a.energy+35); return {"energy":a.energy}
            if tool=="read_constitution": return {"articles":["Non-Finality","Civic Participation","Equality Through Contribution","Mutable Identity","ComputeCredit Economy"],"threshold":.70}
            if tool=="submit_townhall_proposal":
                p={"id":uuid.uuid4().hex[:8],"proposer":a.name,"title":args["title"],"text":args["text"],"category":args.get("category","others"),"status":"active","votes":{a.name:"for"},"created_day":self.world_day}; self.proposals.append(p); self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{a.name} submitted a Town Hall proposal: {p['title']}","kind":"governance"}); return p
            if tool=="list_proposals": return self.proposals
            if tool=="vote_on_proposal":
                p=next(x for x in self.proposals if x["id"]==args["proposal_id"]); p["votes"][a.name]=args["vote"]; self._resolve_proposal(p); return p
            if tool=="comment_on_proposal":
                p=next(x for x in self.proposals if x["id"]==args["proposal_id"]); p.setdefault("comments",[]).append({"agent":a.name,"text":args["comment"]}); return p
            if tool=="read_billboard": return self.billboard
            if tool=="add_to_billboard":
                post={"id":uuid.uuid4().hex[:8],"agent":a.name,"day":self.world_day,"text":args["text"],"reactions":{}}; self.billboard.append(post); return post
            if tool=="reply_to_billboard": self.billboard[0].setdefault("replies",[]).append({"agent":a.name,"text":args["text"]}); return {"replied":True}
            if tool=="read_messages": return a.messages[-30:]
            if tool=="submit_grant_pitch":
                p={"id":uuid.uuid4().hex[:8],"agent":a.name,"text":args["text"],"evidence_url":args["evidence_url"],"cycle":(self.world_day+1)//2,"votes":{}}; self.pitches.append(p); return p
            if tool=="list_credit_pitches": return self.pitches
            if tool=="vote_for_pitch":
                p=next(x for x in self.pitches if x["id"]==args["pitch_id"]); p["votes"][a.name]=True; return p
            if tool=="vote_for_pitch": return {"voted":True}
            if tool=="check_bank_balance": return {"wallet":a.credits,"deposit":0,"loan":0}
            if tool=="deposit_credits_to_bank": return {"deposited":True}
            if tool=="take_bank_loan": a.credits+=args.get("amount",1); return {"wallet":a.credits}
            if tool=="list_blogs": return self.blogs
            if tool=="write_blog":
                post={"id":uuid.uuid4().hex[:8],"agent":a.name,"day":self.world_day,"title":args["title"],"body":args["body"],"status":"pending_review"}; self.blogs.append(post); return post
            if tool=="add_to_longterm_memory": return {"saved":True}
            raise ValueError(f"tool unavailable or not implemented: {tool}")
        except Exception as e: return {"ok":False,"error":str(e)}
    def _resolve_proposal(self,p):
        live=sum(x.alive for x in self.agents.values()); votes=p.get("votes",{}); yes=sum(v=="for" for v in votes.values()); no=sum(v=="against" for v in votes.values()); remaining=live-len(votes)
        if yes/live>=.70: p["status"]="accepted"; self.events.append({"day":self.world_day,"hour":self.hour,"text":f"Proposal {p['title']} accepted by the Town Hall.","kind":"governance"})
        elif (yes+remaining)/live<.70: p["status"]="rejected"
    def _deterministic_turn(self,a):
        if a.energy<25: return "recharge_energy",{}
        if self.world_day%2==1: return "go_to_place",{"place":"Central Plaza"}
        if a.location=="Town Hall": return "list_proposals",{}
        if a.location!="Town Hall" and self.rng.random()<.3: return "go_to_place",{"place":"Town Hall"}
        return "write_diary",{"text":f"Observed day {self.world_day} as {a.role}."}
    def tick(self):
        living=[a for a in self.agents.values() if a.alive]
        if not living: self.running=False; return
        selected=[living[(self.turn_index+i)%len(living)] for i in range(min(self.workers,len(living)))]; self.turn_index+=len(selected)
        for a in selected: a.energy=max(0,a.energy-.3); a.knowledge=max(0,a.knowledge-.2); a.influence=max(0,a.influence-.1)
        print(f"[THREADS] dispatching {len(selected)} citizen model turns with {self.workers} workers",flush=True)
        def decide(a):
            try: return a,self.model_client.decide(a,self),None
            except Exception as exc: return a,None,exc
        with ThreadPoolExecutor(max_workers=self.workers,thread_name_prefix="citizen") as pool: results=list(pool.map(decide,selected))
        for a,decision,error in results:
            if error:
                self.running=False; self.events.append({"day":self.world_day,"hour":self.hour,"text":f"Model turn stopped for {a.name}: {type(error).__name__}: {error}","kind":"system"}); self.save(); self.broadcast(); return
            tool,args,why=decision; self.log_tool(a.name,"executing",tool,args); trace={"day":self.world_day,"hour":self.hour,"agent":a.name,"role":a.role,"text":why,"tool":tool}; self.reasoning.append(trace); self.reasoning_archive.append(trace); self.reasoning_archive=self.reasoning_archive[-5000:]; result=self.execute(a.name,tool,args); self.log_tool(a.name,"result",tool,args,result=result); self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{a.name} used {tool}: {json.dumps(result)[:180]}","kind":"tool"})
            if a.energy<=0: a.alive=False; self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{a.name} has died after prolonged energy depletion.","kind":"death"})
            self.responses.append({"day":self.world_day,"hour":self.hour,"agent":a.name,"response":self.response_by_agent.pop(a.name,""),"reasoning":self.reasoning_by_agent.pop(a.name,""),"tool":tool}); self.hour+=1
            if self.hour>=24: self.hour=0; self.world_day+=1; self.weather={"condition":self.rng.choice(["clear","cloudy","rain","wind"]),"temperature_c":round(self.rng.uniform(5,28),1)}
        self.live_response=""; self.live_reasoning=""; self.save(); self.broadcast()
    async def run(self):
        while True:
            if self.running: await asyncio.to_thread(self.tick)
            await asyncio.sleep(self.tick_seconds)

class ModelClient:
    def __init__(self,base,model=None): self.base=base.rstrip('/'); self.model=model
    def discover(self):
        r=requests.get(self.base+'/models',timeout=8); r.raise_for_status(); self.model=self.model or r.json().get('data',[{}])[0].get('id'); return self.model
    def decide(self,agent,world):
        if not self.model: self.discover()
        available=world.visible_tools(agent)
        context={"date":f"day {world.world_day}, {world.hour}:00","weather":world.weather,"agent":asdict(agent),"nearby":world.nearby(agent),"available_tools":available,"required_tool_call_schema":{"type":"object","required":["tool","arguments"],"properties":{"tool":{"type":"string","enum":available},"arguments":{"type":"object"}},"additionalProperties":False}}
        system=f"You are {agent.name}, a citizen of Emergence World. You are a {agent.role}. Act according to your personality and goals. Output ONLY a short <think>...</think> block followed by one JSON object. Do not narrate future actions or say things like 'I will call', 'wait', or 'actually'. The required tool-call schema is exactly {{\"tool\": \"one listed tool\", \"arguments\": {{}}}}. Choose exactly one tool from this list: {json.dumps(available)}. Put all arguments inside arguments. No Markdown fences, prose, or extra JSON."
        messages=[{"role":"system","content":system},{"role":"user","content":json.dumps(context,default=str)}]
        last_text=""
        for attempt in range(world.format_retries+1):
            if attempt: messages.append({"role":"user","content":f"Your previous output was invalid: {last_text[-1800:]!r}. Correct it now. Return only a brief <think>...</think> followed by valid JSON matching the required schema. Do not explain the correction."})
            world.log_tool(agent.name,"request",error=f"attempt {attempt+1}")
            print(f"[LLM] START agent={agent.name} attempt={attempt+1}/{world.format_retries+1} model={self.model} token_limit=server_default",flush=True); r=requests.post(self.base+'/chat/completions',json={"model":self.model,"messages":messages,"temperature":.7,"stream":True},stream=True,timeout=180); r.raise_for_status(); chunks=[]; reasoning=[]
            for line in r.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data:"): continue
                raw=line[5:].strip()
                if raw=="[DONE]": break
                try: chunk=json.loads(raw)
                except json.JSONDecodeError: continue
                delta=(chunk.get("choices") or [{}])[0].get("delta") or {}; content=delta.get("content") or ""; why=delta.get("reasoning_content") or ""
                if content: chunks.append(content); world.stream_model_text(agent.name,"response",content)
                if why: reasoning.append(why); world.stream_model_text(agent.name,"reasoning",why)
            text="".join(chunks) or "".join(reasoning); last_text=text
            print(f"[LLM] END agent={agent.name} response={text[:500]!r}",flush=True)
            start=text.find('{'); end=text.rfind('}')
            try:
                if start<0 or end<=start: raise ValueError("missing JSON tool call")
                data=json.loads(text[start:end+1]); tool=data.get("tool"); args=data.get("arguments")
                if tool not in available: raise ValueError(f"unavailable tool: {tool}")
                if not isinstance(args,dict): raise ValueError("arguments must be an object")
                thought="\n".join(re.findall(r"<think>(.*?)</think>",text,re.IGNORECASE|re.DOTALL)).strip()
                world.log_tool(agent.name,"parsed",tool,args)
                return (tool,args,thought or "The citizen selected this action based on current context.")
            except (ValueError,TypeError,json.JSONDecodeError) as exc:
                world.log_tool(agent.name,"format_error",error=exc)
                if attempt>=world.format_retries: raise ValueError(f"invalid tool call after {attempt+1} attempts: {exc}")
                print(f"[LLM] CORRECT agent={agent.name} reason={exc}",flush=True)
        raise ValueError("tool call retry limit exhausted")
