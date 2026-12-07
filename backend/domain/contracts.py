"""Typed bridge condensation state, wiping, and distinct gate-head proofs."""
from enum import StrEnum
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Code = Annotated[str, Field(min_length=2, max_length=46, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]+$")]
Temperature = Annotated[float, Field(ge=-25, le=60, multiple_of=.01)]


class Side(StrEnum):
    EAST = "east"
    WEST = "west"


class GateState(StrEnum):
    CLEAR = "clear"
    CLOSED = "closed"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class CheckInput(Input):
    code: Code
    span: Code
    interval_start: AwareDatetime
    interval_end: AwareDatetime

    @model_validator(mode="after")
    def duration(self):
        if not 1200 <= (self.interval_end - self.interval_start).total_seconds() <= 10800:
            raise ValueError("Walkway check must last 20 to 180 minutes")
        return self


class Climate(Input):
    surface_c: Temperature
    ambient_c: Temperature
    dew_c: Temperature
    wind_mps: float = Field(ge=0, le=25, multiple_of=.01)
    prior_wet: bool

    @model_validator(mode="after")
    def valid_dew(self):
        if self.dew_c > self.ambient_c:
            raise ValueError("Dew point cannot exceed the measured air temperature")
        return self


class ReferenceInput(Climate):
    reference: Code
    wet_next: bool
    probe_version: Code | None = None


class WindowInput(Climate):
    sensor_ref: Code
    observed_at: AwareDatetime
    probe_version: Code | None = None


class WipeInput(Input):
    cloth_card: Code
    wiped_at: AwareDatetime
    checked_at: AwareDatetime
    water_marks: int = Field(ge=0, le=500)


class GateInput(Input):
    wipe: int = Field(gt=0)
    side: Side
    marker: Code
    gate_state: GateState
    inspected_at: AwareDatetime
    head_ref: Code


class ProbeSwitchInput(Input):
    ref: Code
    version: Code
    calibration_offset_c: Temperature = 0
    old_calibration_offset_c: Temperature | None = None
    switched_at: AwareDatetime | None = None


class OpeningInput(Input):
    job_id: int = Field(gt=0)
    handoff_ref: Code
