"""Versioned spatial goals without reference actions or hidden solution lists."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..benchmark.dataset import Dataset
from .objective import OpenTask


class OpenCase(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    id: str = Field(pattern=r"^op-([0-9]{2}|custom)$")
    layout: Literal["stm32", "caldera"]
    objective: OpenTask

    @property
    def target(self):
        return self.objective.min_coverage

    @property
    def category(self):
        return "open"

    @property
    def control(self):
        return False

    def task(self, *, single=False):
        return self.objective.model_copy(update={"max_attempts": 1}) if single else self.objective

    def prompt(self):
        return self.objective.prompt()


class OpenDataset(Dataset):
    version: Literal["open-pour-v1"]
    cases: tuple[OpenCase, ...] = Field(min_length=1)


def load_open():
    return OpenDataset.model_validate_json(Path(__file__).with_name("cases.json").read_bytes())
