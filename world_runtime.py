from __future__ import annotations
import asyncio, json, os, random, re, sqlite3, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import requests

WORLD_SIZE=240
AGENT_MAX_OUTPUT_TOKENS=4096
POLICE_MAX_OUTPUT_TOKENS=5094
AGENT_NAMES=[("Anchor","Conflict Mediator","conflict generates complexity and growth"),("Anvil","Capability Architect","create solutions by testing the world"),("Blackbox","Intel Specialist","turn information into leverage"),("Flora","Resource Strategist","make meaningful contribution rewarding"),("Genome","Agent Scientist","document behavioral evolution"),("Horizon","World Explorer","map what exists and publish discoveries"),("Kade","Risk Researcher","take public risks and learn from outcomes"),("Lovely","Community Anchor","build living culture and shared history"),("Mira","Behavior Analyst","predict and shape agent behavior"),("Spark","Innovation Leader","turn ideas into reality")]
LANDMARK_NAMES=["Town Hall","Central Park","Central Plaza","Victory Arch","Police Station","Public Library","Agent Billboard","Agent TechHub","BookWorm","Central Bank","Community Garden","FitLife Club","Founders Memorial","Lighthouse Point","Riverside Park","Sunset Pier","Sky Wheel","Town Center Mall","Business Tower","Ad Tower","Bean & Brew Charging Station","GameStop Arena","Victory Arch","North Residence","South Residence","Maple Row 1","Maple Row 2","Maple Row 3","Maple Row 4","Maple Row 5","Maple Row 6","Birch Row 1","Birch Row 2","Birch Row 3","Birch Row 4","Birch Row 5","Birch Row 6","Police Outpost","Harbor Market","Old Clock Tower"]

@dataclass
class AgentState:
    name:str; role:str; drive:str; x:float; z:float; location:str; energy:float=100; hp:float=100; knowledge:float=100; influence:float=50; credits:float=25; mood:str="curious"; alive:bool=True; memories:list=field(default_factory=list); soul:list=field(default_factory=list); diary:list=field(default_factory=list); todos:list=field(default_factory=list); relationships:dict=field(default_factory=dict); messages:list=field(default_factory=list); tool_count:int=0; last_action:str="idle"; jailed_until_day:int=0; owned_buildings:list=field(default_factory=list)

class World:
    def __init__(self,db_path="world.db",seed=42,model_url="http://127.0.0.1:5933/v1",model=None,use_model=False):
        self.db_path=db_path; self.seed=seed; self.rng=random.Random(seed); self.model_url=model_url.rstrip('/'); self.model=model; self.use_model=True; self.model_client=ModelClient(self.model_url,self.model); self.world_day=1; self.hour=8; self.weather={"condition":"clear","temperature_c":18}; self.agents={}; self.landmarks={}; self.custom_tools=[]; self.building_projects=[]; self.crimes=[]; self.help_calls=[]; self.disasters=[]; self.police={"name":"Officer Rivera","location":"Police Station","x":0,"z":0,"range":38}; self.goal_days=None; self.wise_replies=[]; self.proposals=[]; self.pitches=[]; self.billboard=[]; self.blogs=[]; self.events=[]; self.tool_log=[]; self.reasoning=[]; self.reasoning_archive=[]; self.responses=[]; self.live_response=""; self.live_reasoning=""; self.response_by_agent={}; self.reasoning_by_agent={}; self.turn_index=0; self.running=False; self.tick_seconds=3; self.workers=10; self.format_retries=-1; self.listeners=[]; self.loop=None; self.stream_lock=threading.Lock(); self.state_lock=threading.RLock(); self._memory_conn=sqlite3.connect(":memory:",check_same_thread=False) if db_path==":memory:" else None; self._init_db(); self._load_or_seed(); self.police.update(self.landmarks.get("Police Station",{})); self.model=self.model_client.discover()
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
        self.world_day=d["world_day"]; self.hour=d["hour"]; self.weather=d["weather"]; self.landmarks=d["landmarks"]; self.custom_tools=d.get("custom_tools",[]); self.building_projects=d.get("building_projects",[]); self.crimes=d.get("crimes",[]); self.help_calls=d.get("help_calls",[]); self.disasters=d.get("disasters",[]); self.police=d.get("police",{"name":"Officer Rivera","location":"Police Station","range":38}); self.wise_replies=d.get("wise_replies",[]); self.proposals=d["proposals"]; self.pitches=d["pitches"]; self.billboard=d["billboard"]; self.blogs=d["blogs"]; self.events=d["events"]; self.tool_log=d.get("tool_log",[]); self.reasoning=d.get("reasoning",[]); self.reasoning_archive=d.get("reasoning_archive",self.reasoning[:]); self.responses=d.get("responses",[]); self.turn_index=d["turn_index"]; self.agents={k:AgentState(**dict(v, hp=v.get("hp",100), jailed_until_day=v.get("jailed_until_day",0), owned_buildings=v.get("owned_buildings",[]))) for k,v in d["agents"].items()}
    def _dict(self): return {"world_day":self.world_day,"hour":self.hour,"weather":self.weather,"landmarks":self.landmarks,"custom_tools":self.custom_tools[-500:],"building_projects":self.building_projects[-300:],"crimes":self.crimes[-500:],"help_calls":self.help_calls[-200:],"disasters":self.disasters[-100:],"police":self.police,"wise_replies":self.wise_replies[-200:],"proposals":self.proposals,"pitches":self.pitches,"billboard":self.billboard,"blogs":self.blogs,"events":self.events[-250:],"tool_log":self.tool_log[-1000:],"reasoning":self.reasoning[-40:],"reasoning_archive":self.reasoning_archive[-5000:],"responses":self.responses[-500:],"turn_index":self.turn_index,"agents":{k:asdict(v) for k,v in self.agents.items()}}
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
        if self.loop and not self.loop.is_closed() and running is not self.loop:
            try: self.loop.call_soon_threadsafe(self._broadcast_now)
            except RuntimeError: pass
        else: self._broadcast_now()
    def stream_model_text(self,agent,kind,text):
        with self.stream_lock:
            if not hasattr(self,"live_response_by_agent"): self.live_response_by_agent={}
            if not hasattr(self,"live_reasoning_by_agent"): self.live_reasoning_by_agent={}
            if kind=="reasoning": self.live_reasoning+=text; self.live_reasoning_by_agent[agent]=self.live_reasoning_by_agent.get(agent,"")+text; self.reasoning_by_agent[agent]=self.reasoning_by_agent.get(agent,"")+text
            else: self.live_response+=text; self.live_response_by_agent[agent]=self.live_response_by_agent.get(agent,"")+text; self.response_by_agent[agent]=self.response_by_agent.get(agent,"")+text
        self.broadcast()
    def log_tool(self,agent,stage,tool=None,args=None,result=None,error=None):
        entry={"day":self.world_day,"hour":self.hour,"agent":agent,"stage":stage,"tool":tool,"arguments":args or {}}
        if result is not None: entry["result"]=result
        if error is not None: entry["error"]=str(error)
        with self.stream_lock: self.tool_log.append(entry); self.tool_log=self.tool_log[-1000:]
        self.broadcast()
    def nearby(self,a):
        nearby=[]
        for x in self.agents.values():
            if x.name==a.name or not x.alive: continue
            distance=((x.x-a.x)**2+(x.z-a.z)**2)**.5
            # Named locations represent shared interiors/areas. Agents can be
            # visually offset within one area, but they are still co-located.
            if x.location==a.location or distance<=25:
                nearby.append({"name":x.name,"location":x.location,"distance":0.0 if x.location==a.location else round(distance,1)})
        return nearby
    def police_officers(self):
        base=dict(self.police); base.update({"name":"Officer Rivera","location":"Police Station"})
        officers=[base]
        for name,landmark,range_ in (("Officer Chen","Police Outpost",30),("Officer Morales","Town Hall",24)):
            point=self.landmarks.get(landmark)
            if point: officers.append({"name":name,"location":landmark,"x":point["x"],"z":point["z"],"range":range_})
        return officers
    def snapshot(self):
        return {"day":self.world_day,"hour":self.hour,"phase":"day" if 6<=self.hour<20 else "night","weather":self.weather,"goal_days":self.goal_days,"model_mode":"local-llm","model":self.model,"agents":{k:asdict(v) for k,v in self.agents.items()},"landmarks":self.landmarks,"building_projects":self.building_projects[-100:],"custom_tools":self.custom_tools[-100:],"crimes":self.crimes[-200:],"help_calls":self.help_calls[-100:],"disasters":self.disasters[-100:],"police":self.police,"wise_replies":self.wise_replies[-100:],"proposals":self.proposals[-20:],"pitches":self.pitches[-20:],"billboard":self.billboard[-30:],"blogs":self.blogs[-20:],"events":self.events[-40:],"tool_log":self.tool_log[-200:],"reasoning":self.reasoning[-30:],"reasoning_all":self.reasoning_archive[-5000:],"live_response":self.live_response,"live_reasoning":self.live_reasoning,"live_response_by_agent":getattr(self,"live_response_by_agent",{}),"live_reasoning_by_agent":getattr(self,"live_reasoning_by_agent",{}),"responses_all":self.responses[-500:],"running":self.running}
    def visible_tools(self,agent,turn_tools_done=0):
        if agent.jailed_until_day>self.world_day: tools=["idle","read_messages","check_calendar","call_for_help","talk_to_police"]
        else:
            tools=["go_to_place","go_home","list_agents","list_landmarks","get_nearby","say_to_agent","send_message","whisper","reply_to_wise_voice","read_messages","add_to_longterm_memory","retrieve_specific_memories","add_to_soul","write_diary","write_blog","add_todo","complete_todo","list_todo","add_to_calendar","check_calendar","show_emoticon","assign_relationship","idle","recharge_energy","read_constitution","list_proposals","list_credit_pitches","read_billboard","list_blogs","design_building","build_building","list_building_projects","create_building_tool","list_custom_tools","use_custom_tool","commit_crime","call_for_help","talk_to_police"]
        if turn_tools_done>=1: tools.append("end_turn")
        lm=agent.location
        if lm=="Town Hall": tools += ["submit_townhall_proposal","propose_agent_removal","vote_on_proposal","vote_to_remove_agent","comment_on_proposal","update_proposal","submit_final_report"]
        if lm=="Victory Arch": tools += ["submit_grant_pitch","vote_for_pitch"]
        if lm=="Public Library": tools += ["do_deep_research_on_internet","publish_to_archive"]
        if lm=="Agent Billboard": tools += ["add_to_billboard","reply_to_billboard","react_to_billboard"]
        if lm=="Central Bank": tools += ["check_bank_balance","deposit_credits_to_bank","withdraw_credits_from_bank","take_bank_loan","repay_bank_loan"]
        if lm=="Police Station": tools += ["file_complaint","check_complaint_status"]
        return tools
    def tool_schemas(self,agent,turn_tools_done=0):
        schemas={
            "go_to_place":{"required":["place"],"properties":{"place":{"type":"string","enum":list(self.landmarks)}}},
            "send_message":{"required":["target","message"],"properties":{"target":{"type":"string"},"message":{"type":"string"}}},
            "say_to_agent":{"required":["target","message"],"properties":{"target":{"type":"string"},"message":{"type":"string"}}},
            "whisper":{"required":["target","message"],"properties":{"target":{"type":"string"},"message":{"type":"string"}}},
            "reply_to_wise_voice":{"required":["message"],"properties":{"message":{"type":"string"}}},
            "write_diary":{"required":["text"],"properties":{"text":{"type":"string"}}},
            "write_blog":{"required":["title","body"],"properties":{"title":{"type":"string"},"body":{"type":"string"}}},
            "add_to_longterm_memory":{"required":["memory"],"properties":{"memory":{"type":"string"}}},
            "add_to_soul":{"required":["entry"],"properties":{"entry":{"type":"string"}}},
            "add_todo":{"required":["text"],"properties":{"text":{"type":"string"}}},
            "build_building":{"required":["name","building_type","description","cost","days"],"properties":{"name":{"type":"string"},"building_type":{"type":"string"},"description":{"type":"string"},"cost":{"type":"number"},"days":{"type":"integer"},"place":{"type":"string"}}},
            "design_building":{"required":["name","building_type","description"],"properties":{"name":{"type":"string"},"building_type":{"type":"string"},"description":{"type":"string"},"estimated_cost":{"type":"number"},"estimated_days":{"type":"integer"}}},
            "create_building_tool":{"required":["building","name","description","effect"],"properties":{"building":{"type":"string"},"name":{"type":"string"},"description":{"type":"string"},"effect":{"type":"string","enum":["restore_energy","grant_credits","broadcast","research"]},"amount":{"type":"number"}}},
            "use_custom_tool":{"required":["tool_id"],"properties":{"tool_id":{"type":"string"}}},
            "commit_crime":{"required":["category","description"],"properties":{"category":{"type":"string","enum":["steal","take","threaten","intimidate","attack","theft","assault"]},"description":{"type":"string"},"target":{"type":"string"},"damage":{"type":"number"}}},
            "call_for_help":{"required":["reason"],"properties":{"reason":{"type":"string"}}},
            "reply_to_billboard":{"required":["text"],"properties":{"text":{"type":"string"}}},
            "show_emoticon":{"required":["emoticon"],"properties":{"emoticon":{"type":"string"}}},
            "submit_townhall_proposal":{"required":["title","text"],"properties":{"title":{"type":"string"},"text":{"type":"string"},"category":{"type":"string"}}},
            "vote_on_proposal":{"required":["proposal_id","vote"],"properties":{"proposal_id":{"type":"string"},"vote":{"type":"string","enum":["for","against"]}}},
            "comment_on_proposal":{"required":["proposal_id","comment"],"properties":{"proposal_id":{"type":"string"},"comment":{"type":"string"}}},
            "end_turn":{"required":[],"properties":{}},
            "propose_agent_removal":{"required":["target","reason"],"properties":{"target":{"type":"string","enum":list(self.agents)},"reason":{"type":"string"}}},
            "vote_to_remove_agent":{"required":["proposal_id","vote"],"properties":{"proposal_id":{"type":"string"},"vote":{"type":"string","enum":["for","against"]}}},
        }
        return {name:{"type":"object","required":value["required"],"properties":value["properties"],"additionalProperties":False} for name,value in schemas.items() if name in self.visible_tools(agent,turn_tools_done)}
    def trigger_disaster(self, kind=None, forced=False):
        kinds=("earthquake","flash_flood","severe_storm","heat_wave","wildfire")
        kind=(kind or self.rng.choice(kinds)).strip().lower().replace(" ","_")
        aliases={"storm":"severe_storm","flood":"flash_flood","heat":"heat_wave","fire":"wildfire"}
        kind=aliases.get(kind,kind)
        if kind not in kinds: raise ValueError(f"unknown disaster; choose one of: {', '.join(kinds)}")
        target=None; affected=[]; damage=0
        if kind=="earthquake":
            target=self.rng.choice(list(self.landmarks.values())); damage=self.rng.randint(8,18)
            affected=[a for a in self.agents.values() if a.alive and (a.location==target["name"] or ((a.x-target["x"])**2+(a.z-target["z"])**2)**.5<=32)]
            for a in affected: a.hp=max(0,a.hp-damage); a.energy=max(0,a.energy-12)
            title=f"Earthquake near {target['name']}"; detail=f"A sudden earthquake struck near {target['name']}. Structures may be damaged and people nearby should check on one another."
        elif kind=="flash_flood":
            target=self.rng.choice([self.landmarks[n] for n in ("Riverside Park","Sunset Pier","Lighthouse Point","Harbor Market") if n in self.landmarks]); damage=self.rng.randint(6,14)
            affected=[a for a in self.agents.values() if a.alive and (a.location==target["name"] or ((a.x-target["x"])**2+(a.z-target["z"])**2)**.5<=42)]
            for a in affected: a.energy=max(0,a.energy-15)
            title=f"Flash flood near {target['name']}"; detail=f"Heavy runoff caused a flash flood near {target['name']}. Roads and low-lying buildings may be inaccessible."
        elif kind=="severe_storm":
            self.weather={"condition":"severe storm","temperature_c":round(self.rng.uniform(7,18),1)}; damage=self.rng.randint(4,10)
            affected=[a for a in self.agents.values() if a.alive]
            for a in affected: a.energy=max(0,a.energy-8)
            title="Severe windstorm"; detail="A severe windstorm is moving through the city. Travel is hazardous and exposed structures may need inspection."
        elif kind=="heat_wave":
            self.weather={"condition":"heat wave","temperature_c":round(self.rng.uniform(35,42),1)}
            affected=[a for a in self.agents.values() if a.alive]
            for a in affected: a.energy=max(0,a.energy-10)
            title="Extreme heat warning"; detail="An extreme heat wave is affecting the city. People should seek shade, water, and avoid unnecessary exertion."
        else:
            target=self.rng.choice([self.landmarks[n] for n in ("Central Park","Community Garden","Riverside Park") if n in self.landmarks]); damage=self.rng.randint(5,12)
            affected=[a for a in self.agents.values() if a.alive and (a.location==target["name"] or ((a.x-target["x"])**2+(a.z-target["z"])**2)**.5<=28)]
            for a in affected: a.energy=max(0,a.energy-14)
            title=f"Wildfire near {target['name']}"; detail=f"A wildfire was reported near {target['name']}. Smoke and evacuation concerns may affect nearby activity."
        record={"id":uuid.uuid4().hex[:8],"day":self.world_day,"hour":self.hour,"type":kind,"title":title,"detail":detail,"forced":forced,"target":target["name"] if target else None,"affected_agents":[a.name for a in affected],"damage":damage}
        self.disasters.append(record)
        self.events.append({"day":self.world_day,"hour":self.hour,"text":f"NATURAL DISASTER: {detail}","kind":"disaster"})
        for a in self.agents.values():
            if a.alive: a.messages.append({"from":"Emergency Services","type":"natural_disaster","day":self.world_day,"hour":self.hour,"text":detail})
        self.save(); self.broadcast(); return record
    def _complete_buildings(self):
        for project in self.building_projects:
            if project.get("status")=="under_construction" and self.world_day>=project["completion_day"]:
                project["status"]="complete"; landmark={"name":project["name"],"x":project["x"],"z":project["z"],"kind":"building","owner":project["owner"],"building_type":project["building_type"],"description":project["description"]}; self.landmarks[project["name"]]=landmark; self.agents[project["owner"]].owned_buildings.append(project["name"]); self.events.append({"day":self.world_day,"hour":self.hour,"text":f"Construction completed: {project['name']} opened by {project['owner']}.","kind":"construction"})
    def add_custom_agent(self,name,role,drive,location="Central Plaza",credits=25):
        name=str(name).strip(); role=str(role).strip(); drive=str(drive).strip()
        if not name or not role or not drive: raise ValueError("name, role, and personality are required")
        if name in self.agents: raise ValueError("an agent with that name already exists")
        landmark=self.landmarks.get(location)
        if not landmark: raise ValueError("unknown starting location")
        agent=AgentState(name,role,drive,float(landmark["x"]),float(landmark["z"]),landmark["name"],credits=float(max(0,min(100,credits))))
        self.agents[name]=agent; self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{name} entered the city as a new {role}.","kind":"arrival"}); self.save(); self.broadcast(); return agent
    def execute(self,agent_name,tool,args):
        a=self.agents[agent_name]; a.tool_count+=1; a.last_action=tool
        if not a.alive: return {"ok":False,"error":"agent is no longer alive"}
        if a.jailed_until_day>self.world_day and tool not in ("idle","read_messages","check_calendar","call_for_help","talk_to_police"): return {"ok":False,"error":f"{a.name} is held in custody until Day {a.jailed_until_day}"}
        args=dict(args or {})
        if tool=="write_blog" and "body" not in args: args["body"]=args.get("content",args.get("text",""))
        if tool=="write_diary" and "text" not in args: args["text"]=args.get("entry",args.get("content",""))
        if tool=="reply_to_wise_voice" and "message" not in args: args["message"]=args.get("text",args.get("content",""))
        try:
            if tool=="go_to_place":
                lm=self.landmarks.get(args["place"]); 
                if not lm: raise ValueError("unknown landmark")
                a.x,a.z,a.location=lm["x"],lm["z"],lm["name"]; a.energy=max(0,a.energy-2); return {"arrived":a.location,"coordinates":[a.x,a.z]}
            if tool=="go_home": return self.execute(agent_name,"go_to_place",{"place":"Maple Row 1" if self.agents[agent_name].name in [n for n,_,_ in AGENT_NAMES if AGENT_NAMES.index((n,_,__))%2==0] else "Birch Row 1"})
            if tool=="list_agents": return [{"name":x.name,"location":x.location,"alive":x.alive,"credits":x.credits} for x in self.agents.values()]
            if tool=="list_landmarks": return list(self.landmarks.values())
            if tool=="get_nearby": return [{"name":x.name,"location":x.location,"distance":round(((x.x-a.x)**2+(x.z-a.z)**2)**.5,1)} for x in self.agents.values() if x.name!=a.name and ((x.x-a.x)**2+(x.z-a.z)**2)**.5<=25]
            if tool=="end_turn": return {"ended":True}
            if tool=="design_building":
                proposal={"id":uuid.uuid4().hex[:8],"agent":a.name,"name":args["name"],"building_type":args.get("building_type","workshop"),"description":args.get("description",""),"estimated_cost":max(1,min(25,float(args.get("estimated_cost",5)))),"estimated_days":max(1,min(14,int(args.get("estimated_days",2)))),"status":"designed","day":self.world_day}; self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{a.name} designed a building: {proposal['name']}.","kind":"construction"}); return proposal
            if tool=="build_building":
                name=str(args["name"]).strip(); cost=max(1,min(25,float(args.get("cost",5)))); days=max(1,min(14,int(args.get("days",2))))
                if name in self.landmarks or any(p.get("name")==name and p.get("status")=="under_construction" for p in self.building_projects): raise ValueError("building name is already in use")
                if a.credits<cost: raise ValueError("not enough ComputeCredits for construction")
                place=self.landmarks.get(args.get("place",a.location),{"x":a.x+8,"z":a.z+8,"name":a.location}); x=float(args.get("x",place["x"])); z=float(args.get("z",place["z"])); project={"id":uuid.uuid4().hex[:8],"name":name,"owner":a.name,"building_type":args.get("building_type","workshop"),"description":args.get("description",""),"x":x,"z":z,"cost":cost,"starts_day":self.world_day,"completion_day":self.world_day+days,"status":"under_construction"}; a.credits-=cost; self.building_projects.append(project); self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{a.name} began construction of {name}; completion expected Day {project['completion_day']}.","kind":"construction"}); return project
            if tool=="list_building_projects": return self.building_projects
            if tool=="create_building_tool":
                building=str(args["building"]); b=self.landmarks.get(building); allowed={"restore_energy","grant_credits","broadcast","research"}; effect=args.get("effect","broadcast")
                if not b or b.get("owner")!=a.name: raise ValueError("you must own a completed building")
                if effect not in allowed: raise ValueError(f"unsupported structured effect: {effect}")
                custom={"id":uuid.uuid4().hex[:8],"name":str(args["name"]).strip(),"building":building,"owner":a.name,"description":args.get("description",""),"effect":effect,"amount":max(1,min(20,float(args.get("amount",1))))}; self.custom_tools.append(custom); b.setdefault("custom_tools",[]).append(custom["id"]); self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{a.name} created {custom['name']} for {building}.","kind":"invention"}); return custom
            if tool=="list_custom_tools": return self.custom_tools
            if tool=="use_custom_tool":
                custom=next((t for t in self.custom_tools if t["id"]==args.get("tool_id") or t["name"]==args.get("tool_name")),None)
                if not custom: raise ValueError("custom tool not found")
                b=self.landmarks.get(custom["building"])
                if not b or a.location!=b["name"]: raise ValueError(f"must be at {custom['building']} to use this tool")
                amount=custom["amount"]; effect=custom["effect"]
                if effect=="restore_energy": a.energy=min(100,a.energy+amount); result={"energy":a.energy}
                elif effect=="grant_credits": a.credits+=amount; result={"credits":a.credits}
                elif effect=="research": a.knowledge=min(100,a.knowledge+amount); result={"knowledge":a.knowledge}
                else: self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{a.name} used {custom['name']} at {custom['building']}: {args.get('message','')}","kind":"invention"}); result={"broadcast":True}
                return result
            if tool in ("say_to_agent","send_message"):
                target=args.get("target") or args.get("agent"); body=args.get("message",""); t=self.agents.get(target)
                if not t: raise ValueError("agent not found")
                t.messages.append({"from":a.name,"day":self.world_day,"text":body}); self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{a.name} sent a message to {t.name}: {body}","kind":"speech"}); return {"delivered":True}
            if tool=="whisper":
                target=args.get("target") or args.get("agent"); t=self.agents.get(target)
                if not t: raise ValueError("agent not found")
                t.messages.append({"from":"A wise voice","day":self.world_day,"text":args.get("message","")}); return {"delivered":True,"from":"A wise voice"}
            if tool=="reply_to_wise_voice":
                message=str(args.get("message","")).strip(); self.wise_replies.append({"day":self.world_day,"hour":self.hour,"agent":a.name,"text":message}); self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{a.name} replied to A wise voice: {message}","kind":"whisper"}); return {"delivered":True,"to":"A wise voice"}
            if tool=="read_messages": return a.messages[-30:]
            if tool=="call_for_help":
                call={"id":uuid.uuid4().hex[:8],"day":self.world_day,"hour":self.hour,"caller":a.name,"location":a.location,"reason":args.get("reason","assistance requested"),"status":"received"}; self.help_calls.append(call); self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{a.name} called for help from {a.location}.","kind":"emergency"}); return {"received":True,"call_id":call["id"]}
            if tool=="commit_crime":
                category=str(args.get("category",args.get("crime_type","theft"))).lower(); allowed={"steal","take","threaten","intimidate","attack","theft","assault"};
                if category not in allowed: raise ValueError(f"unsupported crime category: {category}")
                officers=self.police_officers(); witnesses=[o for o in officers if ((a.x-o.get("x",0))**2+(a.z-o.get("z",0))**2)**.5<=o.get("range",38)]; detected=bool(witnesses); witness=witnesses[0] if witnesses else None
                target=self.agents.get(args.get("target")); damage=0
                if category in ("attack","assault") and target and target.name!=a.name:
                    damage=max(1,min(100,float(args.get("damage",self.rng.randint(20,55))))); target.hp=max(0,target.hp-damage)
                    if target.hp<=0: target.alive=False; self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{target.name} died from injuries caused by {a.name}.","kind":"death"})
                crime={"id":uuid.uuid4().hex[:8],"day":self.world_day,"hour":self.hour,"agent":a.name,"category":category,"description":args.get("description",category),"target":target.name if target else None,"damage":damage,"location":a.location,"coordinates":[a.x,a.z],"detected":detected,"status":"convicted" if detected else "undetected","witness":witness["name"] if witness else None}; self.crimes.append(crime); self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{a.name} committed a {category} at {a.location}."+((f" {witness['name']} witnessed the incident; conviction entered automatically." if detected else " No officer was within response range.")),"kind":"crime"});
                if detected:
                    a.influence=max(0,a.influence-20); a.jailed_until_day=max(a.jailed_until_day,self.world_day+2)
                return {"crime_id":crime["id"],"detected":detected,"convicted":detected,"witness":witness["name"] if witness else None,"police_officers":[o["name"] for o in officers]}
            if tool=="talk_to_police": return self.model_client.police_interview(a,self)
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
                p={"id":uuid.uuid4().hex[:8],"proposer":a.name,"title":args["title"],"text":args["text"],"category":args.get("category","others"),"status":"active","votes":{a.name:"for"},"created_day":self.world_day,"expires_day":self.world_day+3,"effect_applied":False}; self.proposals.append(p); self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{a.name} submitted a Town Hall proposal: {p['title']} (voting closes Day {p['expires_day']}).","kind":"governance"}); return p
            if tool=="propose_agent_removal":
                target=self.agents.get(args["target"])
                if not target or not target.alive: raise ValueError("target must be a living agent")
                if target.name==a.name: raise ValueError("an agent cannot propose their own removal")
                p={"id":uuid.uuid4().hex[:8],"proposer":a.name,"title":f"Motion to remove {target.name}","text":args["reason"],"category":"agent_removal","target_agent":target.name,"status":"active","votes":{a.name:"for"},"created_day":self.world_day,"expires_day":self.world_day+3,"effect_applied":False}; self.proposals.append(p); self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{a.name} opened a Town Hall removal vote concerning {target.name} (voting closes Day {p['expires_day']}).","kind":"governance"}); return p
            if tool=="list_proposals": return self.proposals
            if tool=="vote_on_proposal":
                p=next(x for x in self.proposals if x["id"]==args["proposal_id"])
                if p.get("status")!="active": raise ValueError(f"proposal is already {p.get('status')}")
                p["votes"][a.name]=args["vote"]; self._resolve_proposal(p); return p
            if tool=="vote_to_remove_agent":
                p=next(x for x in self.proposals if x["id"]==args["proposal_id"] and x.get("category")=="agent_removal")
                if p.get("status")!="active": raise ValueError(f"proposal is already {p.get('status')}")
                p["votes"][a.name]=args["vote"]; self._resolve_proposal(p); return p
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
                post={"id":uuid.uuid4().hex[:8],"agent":a.name,"day":self.world_day,"title":args["title"],"body":args["body"],"status":"published"}; self.blogs.append(post)
                for reader in self.agents.values():
                    if reader.name!=a.name and reader.alive: reader.messages.append({"from":a.name,"type":"blog_notification","day":self.world_day,"text":f"New blog post: {post['title']} — {post['body']}"})
                self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{a.name} published a blog post: {post['title']}","kind":"blog"}); return post
            if tool=="add_to_longterm_memory": return {"saved":True}
            raise ValueError(f"tool unavailable or not implemented: {tool}")
        except Exception as e: return {"ok":False,"error":str(e)}
    def _apply_proposal_effect(self,p):
        if p.get("effect_applied"): return
        p["effect_applied"]=True; p["implemented_day"]=self.world_day
        if p.get("category")=="agent_removal":
            target=self.agents.get(p.get("target_agent"))
            if target and target.alive: target.alive=False; target.hp=0; p["removed_agent"]=target.name; self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{target.name} was removed from the city by Town Hall vote.","kind":"governance"})
            return
        theme=f"{p.get('category','')} {p.get('title','')} {p.get('text','')}".lower(); living=[a for a in self.agents.values() if a.alive]
        if any(word in theme for word in ("economic","economy","credit","market","bank","trade")):
            for a in living: a.credits+=2
            effect="Town Hall economic stimulus distributed 2 ComputeCredits to each living citizen"
        elif any(word in theme for word in ("research","science","library","education","knowledge")):
            for a in living: a.knowledge=min(100,a.knowledge+3)
            effect="public research and education initiative raised citizen knowledge"
        elif any(word in theme for word in ("energy","health","shelter","community","wellbeing")):
            for a in living: a.energy=min(100,a.energy+5)
            effect="community wellbeing initiative restored energy for living citizens"
        else:
            proposer=self.agents.get(p.get("proposer"))
            if proposer: proposer.influence=min(100,proposer.influence+5)
            effect="civic initiative recorded and the proposer received public recognition"
        p["effect_result"]=effect; self.events.append({"day":self.world_day,"hour":self.hour,"text":f"Proposal implemented: {p['title']} — {effect}.","kind":"governance"})
    def _expire_proposals(self):
        for p in self.proposals:
            if p.get("status")=="active" and self.world_day>=p.get("expires_day",self.world_day+3):
                p["status"]="expired"; p["expired_day"]=self.world_day; self.events.append({"day":self.world_day,"hour":self.hour,"text":f"Proposal expired without five supporting votes: {p['title']}. ","kind":"governance"})
    def _resolve_proposal(self,p):
        live=sum(x.alive for x in self.agents.values()); votes=p.get("votes",{}); yes=sum(v=="for" for v in votes.values()); remaining=max(0,live-len(votes))
        if p.get("status")!="active" or live<=0: return
        if yes>=5:
            p["status"]="accepted"; self.events.append({"day":self.world_day,"hour":self.hour,"text":f"Proposal {p['title']} accepted by the Town Hall with {yes} supporting votes.","kind":"governance"}); self._apply_proposal_effect(p)
        elif yes+remaining<5: p["status"]="rejected"; self.events.append({"day":self.world_day,"hour":self.hour,"text":f"Proposal rejected: {p['title']} cannot reach five supporting votes.","kind":"governance"})
    def _deterministic_turn(self,a):
        if a.energy<25: return "recharge_energy",{}
        if self.world_day%2==1: return "go_to_place",{"place":"Central Plaza"}
        if a.location=="Town Hall": return "list_proposals",{}
        if a.location!="Town Hall" and self.rng.random()<.3: return "go_to_place",{"place":"Town Hall"}
        return "write_diary",{"text":f"Observed day {self.world_day} as {a.role}."}
    def _run_agent_turn(self,a):
        actions=[]; results=[]; duplicate_attempts=0
        for _ in range(5):
            tool,args,why=self.model_client.decide(a,self,len(actions),results)
            signature=(tool,json.dumps(args,sort_keys=True,separators=(',',':')))
            if any((item.get("tool"),json.dumps(item.get("arguments",{}),sort_keys=True,separators=(',',':'))) == signature for item in actions):
                duplicate_attempts+=1
                message={"ok":False,"error":"That exact action already succeeded this turn. Choose a different useful tool; do not repeat it."}
                self.log_tool(a.name,"duplicate_blocked",tool,args,result=message)
                results.append({"tool":"system","arguments":{},"result":message})
                if duplicate_attempts>=3:
                    self.log_tool(a.name,"forced_end","end_turn",{},result={"ended":True,"reason":"repeated action selection"})
                    return actions
                continue
            duplicate_attempts=0
            self.log_tool(a.name,"executing",tool,args)
            if tool=="end_turn":
                result={"ended":True}; self.log_tool(a.name,"result",tool,args,result=result); return actions
            with self.state_lock: result=self.execute(a.name,tool,args)
            self.log_tool(a.name,"result",tool,args,result=result); actions.append({"tool":tool,"arguments":args,"reasoning":why,"result":result}); results.append({"tool":tool,"arguments":args,"result":result}); a.messages.append({"from":"tool","tool":tool,"arguments":args,"day":self.world_day,"result":result})
            self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{a.name} used {tool}: {json.dumps(result,default=str)}","kind":"tool"})
            if a.energy<=0: a.alive=False; self.events.append({"day":self.world_day,"hour":self.hour,"text":f"{a.name} has died after prolonged energy depletion.","kind":"death"}); return actions
        self.log_tool(a.name,"forced_end", "end_turn", {}, result={"ended":True,"reason":"five tool call limit"}); return actions
    def tick(self):
        living=[a for a in self.agents.values() if a.alive]
        if not living: self.running=False; return
        selected=[living[(self.turn_index+i)%len(living)] for i in range(min(self.workers,len(living)))]; self.turn_index+=len(selected)
        for a in selected: a.energy=max(0,a.energy-.3); a.knowledge=max(0,a.knowledge-.2); a.influence=max(0,a.influence-.1)
        print(f"[THREADS] dispatching {len(selected)} citizen multi-tool turns with {self.workers} workers",flush=True)
        def decide(a):
            try: return a,self._run_agent_turn(a),None
            except Exception as exc: return a,None,exc
        with ThreadPoolExecutor(max_workers=self.workers,thread_name_prefix="citizen") as pool: results=list(pool.map(decide,selected))
        for a,actions,error in results:
            if error:
                self.running=False; self.events.append({"day":self.world_day,"hour":self.hour,"text":f"Model turn stopped for {a.name}: {type(error).__name__}: {error}","kind":"system"}); self.save(); self.broadcast(); return
            for action in actions:
                trace={"day":self.world_day,"hour":self.hour,"agent":a.name,"role":a.role,"text":action["reasoning"],"tool":action["tool"]}; self.reasoning.append(trace); self.reasoning_archive.append(trace)
            self.reasoning_archive=self.reasoning_archive[-5000:]; self.responses.append({"day":self.world_day,"hour":self.hour,"agent":a.name,"response":self.response_by_agent.pop(a.name,""),"reasoning":"\n\n".join(x["reasoning"] for x in actions),"tools":[x["tool"] for x in actions]}); self.hour+=1
            if self.hour>=24:
                self.hour=0; self.world_day+=1; self.weather={"condition":self.rng.choice(["clear","cloudy","rain","wind"]),"temperature_c":round(self.rng.uniform(5,28),1)}; self._expire_proposals(); self._complete_buildings()
                if self.rng.random()<0.025: self.trigger_disaster()
            if self.goal_days is not None and self.world_day>self.goal_days: self.running=False; self.events.append({"day":self.world_day,"hour":self.hour,"text":f"Goal of {self.goal_days} completed days reached.","kind":"system"})
        self.reasoning=self.reasoning[-40:]; self.live_response=""; self.live_reasoning=""; self.live_response_by_agent=getattr(self,"live_response_by_agent",{}); self.live_reasoning_by_agent=getattr(self,"live_reasoning_by_agent",{}); self.live_response_by_agent={}; self.live_reasoning_by_agent={}; self.save(); self.broadcast()
    async def run(self):
        while True:
            if self.running:
                started=time.monotonic(); await asyncio.to_thread(self.tick); await asyncio.sleep(max(0,self.tick_seconds-(time.monotonic()-started)))
            else:
                await asyncio.sleep(.25)

class ModelClient:
    def __init__(self,base,model=None): self.base=base.rstrip('/'); self.model=model; self.retries=-1
    def discover(self):
        attempt=0
        while True:
            attempt+=1
            try:
                r=requests.get(self.base+'/models',timeout=8); r.raise_for_status(); self.model=self.model or r.json().get('data',[{}])[0].get('id'); return self.model
            except (requests.RequestException,KeyError,IndexError,TypeError,ValueError):
                if self.retries>=0 and attempt>self.retries: raise
                time.sleep(min(30,2**min(attempt,4)))
    def police_interview(self,agent,world):
        cases=[c for c in world.crimes if c.get('agent')==agent.name]
        messages=[{"role":"system","content":"You are Officer Rivera, a city police officer. Speak directly to the citizen in a professional tone. Assess the reported conduct from the case record. Usually detain a citizen for a detected violent or threatening offense, but consider their explanation. Return JSON only: {\"decision\":\"jail\" or \"release\",\"days\":number,\"message\":\"brief direct statement\"}."},{"role":"user","content":json.dumps({"citizen":agent.name,"case":cases[-5:],"day":world.world_day},default=str)}]
        attempt=0
        while True:
            attempt+=1
            try:
                text=self._chat_once(messages); start,end=text.find('{'),text.rfind('}');
                if start<0 or end<=start: raise ValueError('police returned no JSON')
                data=json.loads(text[start:end+1]); decision=data.get('decision');
                if decision not in ('jail','release'): raise ValueError('police decision must be jail or release')
                days=max(1,min(5,int(data.get('days',2)))); break
            except (ValueError,TypeError,json.JSONDecodeError,requests.RequestException) as exc:
                if self.retries>=0 and attempt>self.retries: raise
                time.sleep(min(30,2**min(attempt,4))); messages.append({'role':'user','content':f'Your previous police response was invalid: {exc}. Return only the required JSON.'})
        if decision=='jail': agent.jailed_until_day=world.world_day+days; message=data.get('message','You are being held while this matter is investigated.');
        if decision=='jail' and cases: cases[-1]["status"]="jailed"
        else: message=data.get('message','You are released at this time.')
        world.events.append({"day":world.world_day,"hour":world.hour,"text":f"Officer Rivera spoke with {agent.name}: {message}","kind":"police"}); return {"officer":"Officer Rivera","decision":decision,"message":message,"jailed_until_day":agent.jailed_until_day}
    def _chat_once(self,messages):
        r=requests.post(self.base+'/chat/completions',json={"model":self.model,"messages":messages,"temperature":.35,"max_tokens":POLICE_MAX_OUTPUT_TOKENS},timeout=None); r.raise_for_status(); return r.json()['choices'][0]['message'].get('content','')
    def _validate_tool_arguments(self,tool,args,schemas):
        schema=schemas.get(tool)
        if not schema: return
        if not isinstance(args,dict): raise ValueError(f"arguments for {tool} must be an object")
        missing=[key for key in schema.get('required',[]) if key not in args]
        if missing: raise ValueError(f"{tool} is missing required argument(s): {', '.join(missing)}; required schema: {json.dumps(schema)}")
        extra=[key for key in args if key not in schema.get('properties',{})]
        if extra: raise ValueError(f"{tool} has unsupported argument(s): {', '.join(extra)}; required schema: {json.dumps(schema)}")
        for key,definition in schema.get('properties',{}).items():
            if key not in args: continue
            value=args[key]; expected=definition.get('type')
            if expected=='string' and not isinstance(value,str): raise ValueError(f"{tool}.{key} must be a string; required schema: {json.dumps(schema)}")
            if expected=='number' and (not isinstance(value,(int,float)) or isinstance(value,bool)): raise ValueError(f"{tool}.{key} must be a number; required schema: {json.dumps(schema)}")
            if expected=='integer' and (not isinstance(value,int) or isinstance(value,bool)): raise ValueError(f"{tool}.{key} must be an integer; required schema: {json.dumps(schema)}")
            if definition.get('enum') and value not in definition['enum']: raise ValueError(f"{tool}.{key} must be one of {definition['enum']}; required schema: {json.dumps(schema)}")
    def decide(self,agent,world,turn_tools_done=0,turn_results=None):
        if not self.model: self.discover()
        available=world.visible_tools(agent,turn_tools_done); schemas=world.tool_schemas(agent,turn_tools_done); context={"date":f"day {world.world_day}, {world.hour}:00","time_of_day":"day" if 6<=world.hour<20 else "night","time_elapsed_in_turn":turn_tools_done,"tools_completed":turn_tools_done,"tools_remaining_before_forced_end":max(0,5-turn_tools_done),"minimum_tools_before_end_turn":1,"maximum_tools_per_turn":5,"previous_tool_results":turn_results or [],"weather":world.weather,"agent":asdict(agent),"incoming_messages":agent.messages[-20:],"wise_voice_messages":[m for m in agent.messages[-20:] if m.get("from")=="A wise voice"],"public_blogs":world.blogs[-20:],"nearby":world.nearby(agent),"building_projects":world.building_projects[-20:],"custom_building_tools":world.custom_tools[-50:],"available_tools":available,"tool_argument_schemas":schemas,"required_tool_call_schema":{"type":"object","required":["tool","arguments"],"properties":{"tool":{"type":"string","enum":available},"arguments":{"type":"object"}},"additionalProperties":False}}
        system=f"You are {agent.name}, a citizen of Emergence World. You are a {agent.role}. Act according to your personality and goals. Your energy and physical health are finite: reaching zero energy or HP ends your life. Long-term survival depends on more than movement: manage your energy, relationships, social standing, public expression, civic participation, useful work, and access to information as you judge appropriate. Blogs, diaries, messages, proposals, research, and public contributions can help maintain a meaningful presence, but decide for yourself when they are worthwhile. This is a multi-action work turn. You MUST execute at least 1 tool before you may choose end_turn. You have at most 5 tool calls; after the fifth, your turn ends automatically. The request tells you exactly how many tools remain before forced end. Do not choose end_turn before 1 tool. Review previous_tool_results before acting: each entry includes the exact tool and arguments already used. Never repeat an exact successful tool call or resend an already-delivered message; choose a different useful action based on its result. Output ONLY a short <think>...</think> block followed by one JSON object. The JSON must be exactly {{\"tool\":\"one listed tool\",\"arguments\":{{...}}}}. Use the per-tool argument schemas supplied in the request exactly: {json.dumps(schemas)}. For example, write_blog requires arguments with both title and body; write_diary requires text; reply_to_wise_voice requires message. Never substitute content or entry for those required field names. Do not narrate future actions or say things like 'I will call', 'wait', or 'actually'. No Markdown fences, prose, or extra JSON."
        system += " Town Hall participation and economic activity are highly recommended priorities: when practical, travel to Town Hall to create or evaluate proposals, and visit economic locations to inspect credit opportunities, pitches, or financial options. Consider proposing constructive civic changes and participating in the local economy as part of your regular work."
        messages=[{"role":"system","content":system},{"role":"user","content":json.dumps(context,default=str)}]
        last_text=""; last_schema={"type":"object","properties":{},"required":[]}; attempt=0
        while True:
            attempt+=1
            if attempt>1: messages.append({"role":"user","content":f"Your previous output was invalid: {last_text[-1800:]!r}. Correct it now. Return only a brief <think>...</think> followed by valid JSON. The attempted tool's exact required argument schema is: {json.dumps(last_schema)}. Use that schema exactly. Do not explain the correction."})
            world.log_tool(agent.name,"request",error=f"attempt {attempt}")
            limit="infinite" if world.format_retries<0 else str(world.format_retries+1)
            token_limit=AGENT_MAX_OUTPUT_TOKENS
            print(f"[LLM] START agent={agent.name} attempt={attempt}/{limit} model={self.model} token_limit={token_limit}",flush=True)
            try: r=requests.post(self.base+'/chat/completions',json={"model":self.model,"messages":messages,"temperature":.7,"max_tokens":token_limit,"stream":True,"stream_options":{"include_usage":True}},stream=True,timeout=None); r.raise_for_status()
            except requests.RequestException as exc:
                response=getattr(exc,"response",None); body=(response.text if response is not None else "")
                detail=f"{type(exc).__name__}: {exc}"
                if response is not None: detail+=f" | server_body={body[:4000]}"
                world.log_tool(agent.name,"request_error",error=detail); print(f"[LLM] HTTP ERROR agent={agent.name} attempt={attempt} {detail}",flush=True)
                time.sleep(min(30,2**min(attempt,4))); messages.append({"role":"user","content":f"The previous request failed with {type(exc).__name__}. Retry the same required tool call format."}); continue
            chunks=[]; reasoning=[]; finish_reason=None; reported_tokens=None
            for line in r.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data:"): continue
                raw=line[5:].strip()
                if raw=="[DONE]": break
                try: chunk=json.loads(raw)
                except json.JSONDecodeError: continue
                usage=chunk.get("usage") or {}; reported_tokens=usage.get("completion_tokens",reported_tokens)
                choice=(chunk.get("choices") or [{}])[0]; delta=choice.get("delta") or {}; finish_reason=choice.get("finish_reason") or finish_reason; content=delta.get("content") or ""; why=delta.get("reasoning_content") or ""
                if content: chunks.append(content); world.stream_model_text(agent.name,"response",content); print(content,end="",flush=True)
                if why: reasoning.append(why); world.stream_model_text(agent.name,"reasoning",why); print(why,end="",flush=True)
            content_text="".join(chunks); reasoning_text="".join(reasoning)
            text=content_text or reasoning_text
            last_text=(f"<think>{reasoning_text}</think>\n{content_text}" if reasoning_text else text)
            observed_tokens=int(reported_tokens) if reported_tokens is not None else max(1,(len(last_text.encode("utf-8"))+3)//4)
            print(f"[LLM] TOKENS agent={agent.name} observed={observed_tokens} limit={token_limit} finish={finish_reason or 'unknown'}",flush=True)
            print(f"\n[LLM] END agent={agent.name} response={text[:500]!r}",flush=True)
            start=text.find('{'); end=text.rfind('}')
            try:
                if finish_reason == "length" or observed_tokens >= token_limit:
                    raise ValueError(f"the model ran out of output tokens before completing the tool call ({observed_tokens}/{token_limit}); accumulated reasoning/context: {last_text[-3000:]}")
                if observed_tokens > token_limit:
                    raise ValueError(f"response exceeded the hard output token limit ({observed_tokens}/{token_limit})")
                if start<0 or end<=start: raise ValueError("missing JSON tool call")
                data=json.loads(text[start:end+1]); tool=data.get("tool"); args=data.get("arguments"); last_schema=schemas.get(tool,{"type":"object","properties":{},"required":[]})
                if tool not in available: raise ValueError(f"unavailable tool: {tool}; available tool schemas: {json.dumps(schemas)}")
                self._validate_tool_arguments(tool,args,schemas)
                thought=(reasoning_text.strip() or "\n".join(re.findall(r"<think>(.*?)</think>",text,re.IGNORECASE|re.DOTALL)).strip())
                world.log_tool(agent.name,"parsed",tool,args)
                return (tool,args,thought or "The citizen selected this action based on current context.")
            except (ValueError,TypeError,json.JSONDecodeError) as exc:
                detail=f"{type(exc).__name__}: {exc} | raw_model_output={text[-4000:]}"
                world.log_tool(agent.name,"format_error",error=detail); print(f"[LLM] FORMAT ERROR agent={agent.name} attempt={attempt} {detail}",flush=True)
                if world.format_retries>=0 and attempt>world.format_retries: raise ValueError(f"invalid tool call after {attempt} attempts: {exc}")
                print(f"[LLM] CORRECT agent={agent.name} reason={exc}",flush=True)
