from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator
from .languages import CODES, supported


class Connection(BaseModel):
    provider: Literal["Ollama", "LM Studio", "OpenAI compatible", "llama.cpp"]
    url: str


class Settings(Connection):
    target: str = "Albanian"
    check_target = field_validator("target")(supported)

    @model_validator(mode="after")
    def validate_style(self):
        if self.style == "Kosovo" and self.target != "Albanian":
            raise ValueError("Kosovo style is for Albanian only.")
        return self

    @property
    def code(self):
        return CODES[self.target]

    model: str = ""
    verifier: str = ""
    mode: Literal["Fast", "Balanced", "High quality", "Google GTX"] = "Balanced"
    style: Literal["Standard", "Kosovo", "Formal", "Conversational"] = "Standard"
    temperature: float = Field(0.15, ge=0, le=2)
    context: int = Field(4096, ge=512, le=524288)
    tokens: int = Field(1024, ge=32, le=65536)
    top_p: float = Field(0.9, gt=0, le=1)
    top_k: int = Field(40, ge=0)
    reuse: bool = True
    review_group_size: int = Field(12, ge=1, le=24)


class Source(BaseModel):
    language: str = Field(min_length=1, max_length=80)
    text: str
    enabled: bool = True


class Request(BaseModel):
    primary: Source
    secondary: list[Source] = []
    settings: Settings
    regenerate: bool = False

    @field_validator("primary")
    @classmethod
    def check_text(cls, v):
        if not v.text.strip():
            raise ValueError("Enter a primary text.")
        return v

    def sources(self):
        return [s for s in self.secondary if s.enabled and s.text.strip()]


class Term(BaseModel):
    language: str = "Albanian"
    check_language = field_validator("language")(supported)
    kind: Literal["Preferred", "Keep unchanged", "Name", "Rule"]
    source: str = Field(min_length=1)
    target: str = ""
    domain: str = ""


class Approval(BaseModel):
    request: Request
    translation: str = Field(min_length=1)


class Column(BaseModel):
    language: str
    field: str
    file: int = 0
    key: str = ""


class Mapping(BaseModel):
    primary: Column
    secondary: list[Column] = []
    output: str = "sq"
    settings: Settings
    contextual: bool = False

    @model_validator(mode="after")
    def default_output(self):
        if "output" not in self.model_fields_set:
            self.output = self.settings.code
        return self
