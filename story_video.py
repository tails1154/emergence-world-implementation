from __future__ import annotations

import json
import re
import subprocess
import tempfile
import time
import os
import shutil
import textwrap
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests


class StoryVideoBuilder:
    """Turn accumulated citizen context into a narrated, local MP4 artifact."""

    def __init__(self, model_url: str, model: str, output_dir: str = "artifacts", retries: int = -1):
        self.base = model_url.rstrip("/")
        self.model = model
        self.output_dir = Path(output_dir)
        self.retries = retries

    def _chat(self, messages, temperature=0.55):
        attempt=0
        while True:
            attempt+=1
            try:
                response = requests.post(
                    self.base + "/chat/completions",
                    json={
                        "model": self.model,
                        "messages": messages,
                        "temperature": temperature,
                        "max_tokens": int(os.environ.get("VIDEO_MAX_TOKENS", "4096")),
                    },
                    timeout=None,
                )
                response.raise_for_status()
                return response.json()["choices"][0]["message"].get("content", "")
            except (requests.RequestException, KeyError, IndexError, TypeError, ValueError) as exc:
                if self.retries >= 0 and attempt > self.retries: raise
                time.sleep(min(30, 2 ** min(attempt, 4)))

    def _reflection(self, name, agent, responses, tool_log, events, target_day):
        context = {
            "citizen": agent,
            "days_completed": target_day,
            "your_decisions_and_reasoning": responses,
            "your_tool_calls": tool_log,
            "relevant_world_events": events,
        }
        messages = [
            {
                "role": "system",
                "content": (
                    f"You are {name}, writing a private first-person end-of-period account of your work in the city. "
                    "Reflect honestly on why you made each important decision, what information shaped it, what you misunderstood, "
                    "and what you now plan to do. Preserve uncertainty where it existed. Do not mention benchmarks, software, "
                    "prompts, hidden state, or an audience. Return 3-5 concise paragraphs of natural prose."
                ),
            },
            {"role": "user", "content": json.dumps(context, default=str)},
        ]
        return self._chat(messages)

    def _narration(self, reflections, timeline, target_day):
        prompt = {
            "days_completed": target_day,
            "citizen_reflections": reflections,
            "world_timeline": timeline,
            "crime_and_police_record": getattr(self, "crime_context", []),
        }
        messages = [
            {
                "role": "system",
                "content": (
                    "You are a documentary narrator assembling a dramatic but factual account of a living city. "
                    "Use the citizens' own reflections and the timeline. Do not invent events. Show contrasting perspectives, "
                    "causal chains, mistakes, discoveries, and unresolved tensions. Return valid JSON only in this shape: "
                    '{"title":"...","scenes":[{"heading":"...","narration":"..."}]}. '
                    "Create 6-12 scenes, with narration suitable for spoken audio and no markdown."
                ),
            },
            {"role": "user", "content": json.dumps(prompt, default=str)},
        ]
        attempt=0
        while True:
            attempt+=1; text = self._chat(messages, temperature=0.7)
            start, end = text.find("{"), text.rfind("}")
            try:
                if start<0 or end<=start: raise ValueError("narrator returned no JSON")
                data = json.loads(text[start : end + 1])
                if not data.get("scenes"): raise ValueError("narrator JSON has no scenes")
                return data
            except (json.JSONDecodeError, ValueError) as exc:
                if self.retries >= 0 and attempt > self.retries: raise
                messages.append({"role":"user","content":f"Your previous narration was invalid: {exc}. Return only valid JSON matching the required title/scenes schema."})

    def _render_scene(self, scene, index, workdir):
        text = str(scene.get("narration", "")).strip()
        heading = str(scene.get("heading", f"Scene {index + 1}")).strip()
        # Keep speech as continuous prose. Only the on-screen caption is wrapped.
        spoken = re.sub(r"\s+", " ", f"{heading}. {text}").strip()
        text_path = workdir / f"scene_{index:03d}.txt"
        audio_path = workdir / f"scene_{index:03d}.wav"
        video_path = workdir / f"scene_{index:03d}.mp4"
        caption_text = "\n\n".join(
            "\n".join(textwrap.wrap(paragraph, width=68, break_long_words=False, break_on_hyphens=False))
            for paragraph in (heading + "\n\n" + text).split("\n\n")
        )
        text_path.write_text(caption_text, encoding="utf-8")
        self._synthesize_audio(spoken, audio_path, workdir)
        font = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        vf = f"drawtext=fontfile={font}:textfile={text_path}:fontcolor=white:fontsize=30:line_spacing=12:x=100:y=120:box=1:boxcolor=0x071321cc:boxborderw=24"
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=0x08111d:s=1280x720:r=30", "-i", str(audio_path), "-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(video_path)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return video_path

    def _synthesize_audio(self, spoken: str, audio_path: Path, workdir: Path) -> None:
        """Create narration from unwrapped prose, preferring gTTS when enabled."""
        tts_mode = os.environ.get("VIDEO_TTS", "gtts").lower()
        if tts_mode == "gtts":
            try:
                from gtts import gTTS

                mp3_path = workdir / f"{audio_path.stem}.mp3"
                gTTS(text=spoken, lang=os.environ.get("GTTS_LANG", "en"), slow=False).save(str(mp3_path))
                subprocess.run(
                    ["ffmpeg", "-y", "-i", str(mp3_path), "-ar", "22050", "-ac", "1", str(audio_path)],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return
            except Exception as exc:
                print(f"[VIDEO] gTTS unavailable, using local fallback: {exc}", flush=True)

        piper_bin = shutil.which(os.environ.get("PIPER_BIN", "piper"))
        piper_model = os.environ.get("PIPER_MODEL")
        if piper_bin and piper_model and Path(piper_model).is_file():
            subprocess.run(
                [piper_bin, "--model", piper_model, "--output_file", str(audio_path)],
                input=spoken,
                text=True,
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            subprocess.run(
                ["espeak-ng", "-w", str(audio_path), spoken],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

    def build(self, world, target_day: int, progress=None):
        def emit(stage, percent, detail="", data=None):
            if progress: progress(stage, percent, detail, data)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        agents = list(world.agents.values())
        events = [e for e in world.events if e.get("day", 0) <= target_day]
        emit("reflecting", 0, f"0/{len(agents)} citizens reflected")
        completed = [0]
        def reflect(agent):
            result = agent.name, self._reflection(
                agent.name,
                {"name": agent.name, "role": agent.role, "memories": agent.memories, "diary": agent.diary, "todos": agent.todos, "location": agent.location, "energy": agent.energy},
                [r for r in world.responses if r.get("agent") == agent.name and r.get("day", 0) <= target_day],
                [t for t in world.tool_log if t.get("agent") == agent.name and t.get("day", 0) <= target_day],
                events,
                target_day,
            )
            completed[0] += 1
            emit("reflecting", int(completed[0] / max(1, len(agents)) * 55), f"{completed[0]}/{len(agents)} citizens reflected ({agent.name})", {"agent":agent.name,"text":result[1]})
            return result
        with ThreadPoolExecutor(max_workers=min(4, len(agents))) as pool:
            reflections = dict(pool.map(reflect, agents))
        self.crime_context = getattr(world, "crimes", []) + getattr(world, "help_calls", [])
        emit("narrating", 62, "weaving all citizen perspectives")
        story = self._narration(reflections, events, target_day)
        artifact = self.output_dir / f"emergence_world_day_{target_day}.json"
        artifact.write_text(json.dumps({"target_day": target_day, "reflections": reflections, "story": story}, indent=2), encoding="utf-8")
        with tempfile.TemporaryDirectory(prefix="emergence-video-") as temp:
            clips = []
            total = max(1, len(story["scenes"]))
            for i, scene in enumerate(story["scenes"]):
                clips.append(self._render_scene(scene, i, Path(temp)))
                emit("rendering", 65 + int((i + 1) / total * 30), f"rendered scene {i + 1}/{total}")
            concat = Path(temp) / "concat.txt"
            concat.write_text("\n".join(f"file '{p}'" for p in clips), encoding="utf-8")
            output = self.output_dir / f"emergence_world_day_{target_day}.mp4"
            emit("encoding", 97, "joining narrated scenes")
            subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(output)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        emit("complete", 100, output.name)
        return output, artifact
