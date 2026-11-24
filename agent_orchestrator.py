"""
Agent Orchestrator: Autonomous Multi-Agent Reel Generator.
Runs Researcher -> Scriptwriter -> Audio Director -> Compositor at 60 FPS GPU.
"""
import os
import argparse
from agents.researcher import ResearcherAgent
from agents.scriptwriter import ScriptwriterAgent
from agents.audio_director import AudioDirectorAgent
from agents.compositor import CompositorAgent

def run_pipeline(topic: str, output_path: str = "output/rclone_viral_reel.mp4", fps: int = 60):
    print(f"🚀 [Orchestrator] Starting Autonomous Video Generation for: '{topic}'")
    work_dir = os.path.dirname(os.path.abspath(__file__))
    artifacts_dir = os.path.join(work_dir, "artifacts")
    os.makedirs(artifacts_dir, exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

    # 1. Researcher Agent
    print("🔍 [Agent 1: Researcher] Analyzing repository technical capabilities & killer value props...")
    researcher = ResearcherAgent()
    research_data = researcher.research(topic)

    # 2. Scriptwriter Agent
    print("✍️ [Agent 2: Scriptwriter] Crafting 6-beat viral narrative with visual choreography...")
    scriptwriter = ScriptwriterAgent()
    script = scriptwriter.write_script(research_data)
    print(f"   -> Hook: \"{script.hook}\" ({len(script.beats)} beats)")

    # 3. Audio Director Agent
    print("🎙️ [Agent 3: Audio Director] Synthesizing broadcast neural speech & Foley soundscape...")
    audio_director = AudioDirectorAgent(output_dir=artifacts_dir)
    beat_audio_data = audio_director.generate_audio_for_beats(script)
    master_audio = os.path.join(artifacts_dir, "master_narration.mp3")
    total_duration = sum(item["duration"] for item in beat_audio_data)
    print(f"   -> Master Audio ready: {total_duration:.1f}s across {len(beat_audio_data)} beats.")

    # 4. Compositor & Visual Engine Agent
    print(f"🎨 [Agent 4: Compositor & Visual Engine] Launching GPU hardware-accelerated rendering at {fps} FPS...")
    compositor = CompositorAgent(output_file=output_path, width=1080, height=1920, fps=fps)
    compositor.assemble_video(beat_audio_data, master_audio)

    print(f"\n🎉 [Pipeline Complete] High Quality Reel ready at: {output_path}")
    return output_path

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Autonomous AI Agent Video Generator")
    parser.add_argument("--topic", type=str, default="https://github.com/rclone/rclone.git", help="Topic or Product")
    parser.add_argument("--out", type=str, default="output/rclone_viral_reel.mp4", help="Output file path")
    parser.add_argument("--fps", type=int, default=60, help="Frames per second (e.g. 60)")
    args = parser.parse_args()

    run_pipeline(args.topic, args.out, fps=args.fps)
