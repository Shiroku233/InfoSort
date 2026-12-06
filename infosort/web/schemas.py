"""API 请求体。字段与前端 ``frontend/src/types.ts`` 一一对应。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

StyleName = Literal["brief", "standard", "digest"]


class ImportPreviewRequest(BaseModel):
    path: str


class ImportRequest(BaseModel):
    path: str
    selected: list[int] | None = None


class EstimateRequest(BaseModel):
    item_ids: list[str] = Field(min_length=1)
    style: StyleName = "standard"
    t1: bool = False


class RunRequest(EstimateRequest):
    theme: str | None = None
    confirm: bool = False


class SettingsRequest(BaseModel):
    output_dir: str | None = None
    t1_enabled: bool | None = None
    export_write_file: bool | None = None


class AsrTaskRequest(BaseModel):
    item_id: str
    force: bool = False


class FramesTaskRequest(BaseModel):
    item_id: str
    count: int | None = Field(default=None, ge=0, le=12)


class RawRequest(BaseModel):
    item_ids: list[str] = Field(min_length=1)
    style: StyleName = "standard"
    t1: bool = True
    include_frames: bool = False


class ProcessRequest(BaseModel):
    include_transcript: bool = True


class ExportRequest(BaseModel):
    kind: Literal["raw", "processed"]


class ZipItem(BaseModel):
    item_id: str
    kind: Literal["raw", "processed"] = "raw"


class ZipRequest(BaseModel):
    items: list[ZipItem] = Field(min_length=1)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    item_id: str
    kind: Literal["raw", "processed"] = "processed"
    messages: list[ChatMessage] = Field(default_factory=list, max_length=20)
    quote: str = ""


class AISettingsRequest(BaseModel):
    base_url: str = ""
    model: str = ""
    api_key: str | None = None
    max_tokens: int | None = Field(default=None, ge=0, le=32000)


class InstallRequest(BaseModel):
    component: Literal["yt-dlp", "ffmpeg", "whisper", "ollama", "ollama-model"]
