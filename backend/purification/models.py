from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Stability(Model):
    acid: Literal["stable", "sensitive", "unknown"] = "unknown"
    base: Literal["stable", "sensitive", "unknown"] = "unknown"
    heat: Literal["stable", "sensitive", "unknown"] = "unknown"
    light: Literal["stable", "sensitive", "unknown"] = "unknown"


class CompoundInputs(Model):
    ocr_provider: Literal["gemini", "qwen", "deepseek"] = "gemini"
    smiles: str = Field(default="", max_length=20000)
    name: str = Field(default="", max_length=500)
    cas: str = Field(default="", max_length=30)
    image_id: str = Field(default="", max_length=64, pattern=r"^([a-f0-9]{64})?$")
    image_correction: str = Field(default="", max_length=20000)
    image_correction_reason: str = Field(default="", max_length=1000)
    molecular_weight: float | None = Field(default=None, gt=0, le=100000)
    mass_basis: Literal["parent_average", "parent_monoisotopic", "submitted_average"] = "parent_average"


class Registration(Model):
    task_name: str = Field(min_length=1, max_length=150)
    salt_form: str = Field(min_length=1, max_length=100)
    crude_mg: float = Field(gt=0, le=1e9)
    solvent: str = Field(min_length=1, max_length=150)
    conc_mg_mL: float = Field(gt=0, le=100000)
    stability: Stability
    target_purity_pct: float = Field(gt=0, le=100)
    deliver_mg: float = Field(gt=0, le=1e9)
    inputs: CompoundInputs
    notes: str = Field(default="", max_length=5000)

    @model_validator(mode="after")
    def check_delivery(self):
        if self.deliver_mg > self.crude_mg:
            raise ValueError("Delivery mass cannot exceed crude mass. Check the registration amounts.")
        if self.inputs.image_correction:
            if not self.inputs.image_id:
                raise ValueError("Attach the original structure image before using an image transcription. For SMILES-only entry, use Structure SMILES instead.")
            if not self.inputs.image_correction_reason:
                raise ValueError("Enter a correction reason below the transcribed SMILES, for example: Gemini returned invalid SMILES; manually transcribed from the image.")
        return self


class UpdateRegistration(Registration):
    expected_revision: int = Field(ge=1)


class RevisionRequest(Model):
    expected_revision: int = Field(ge=1)


class ConfirmRequest(RevisionRequest):
    resolution_id: str
    confirmed_by: str = Field(default="server-resolved", min_length=1, max_length=150)
    reviewed_structure: Literal[True]


class PkaSite(Model):
    type: Literal["acid", "base"]
    value: float = Field(ge=-30, le=40)
    label: str = Field(min_length=1, max_length=150)


class PropertyImport(RevisionRequest):
    parent_smiles: str = Field(min_length=1, max_length=20000)
    engine_name: str = Field(min_length=1, max_length=150)
    engine_version: str = Field(min_length=1, max_length=150)
    source_reference: str = Field(min_length=1, max_length=500)
    entered_by: str = Field(min_length=1, max_length=150)
    all_sites_reviewed: Literal[True]
    pka_sites: list[PkaSite] = Field(max_length=100)
    logd_ph2_0: float = Field(ge=-30, le=30)
    logd_ph10_5: float = Field(ge=-30, le=30)


class PropertyReview(RevisionRequest):
    property_set_id: str
    pka_sites: list[PkaSite] = Field(max_length=100)
    logd_ph2_0: float = Field(ge=-30, le=30)
    logd_ph10_5: float = Field(ge=-30, le=30)
    tpsa: float = Field(ge=0)
    logp: float = Field(ge=-30, le=30)
    aromatic_rings: int = Field(ge=0)
    all_sites_reviewed: Literal[True]


class M2Selection(RevisionRequest):
    property_set_id: str
    selected_by: str = Field(default="server-resolved", min_length=1, max_length=150)


class ConfigPublication(Model):
    expected_active_config_id: str
    published_by: str = Field(min_length=1, max_length=150)
    change_reason: str = Field(min_length=1, max_length=2000)
    config: dict


class M2ReplayRequest(Model):
    target_config_id: str


class StructureProceedRequest(RevisionRequest):
    resolution_id: str
    confirmed_by: str | None = Field(default=None, min_length=1, max_length=150)
    reviewed_structure: bool = False
