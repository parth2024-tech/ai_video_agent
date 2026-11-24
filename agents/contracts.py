from pydantic import BaseModel, Field
from typing import List, Optional

class WordTiming(BaseModel):
    word: str
    start: float  # in seconds
    end: float    # in seconds

class Beat(BaseModel):
    id: int
    narration: str
    highlight_word: str
    camera_mode: str = "HERO_ISOMETRIC" # HERO_ISOMETRIC, KEYBOARD_MACRO, SCREEN_FOCUS, WIDE_DESK
    screen_title: str
    screen_subtitle: str
    avatar_pose: str = "pointing"        # pointing, explaining, shrug, heart
    show_waveform: bool = True
    waveform_color: str = "#00f0ff"

class VideoScript(BaseModel):
    topic: str
    hook: str
    beats: List[Beat]
    cta: str
    voice_name: str = "en-US-ChristopherNeural"

class RenderConfig(BaseModel):
    width: int = 1080
    height: int = 1920
    fps: int = 30
    duration: float = 0.0
