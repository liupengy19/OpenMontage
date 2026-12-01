"""User ComfyUI workflow templates and per-call workflow overrides.

A *workflow template* is an API-format ComfyUI workflow plus a manifest entry
that names its fillable *slots* (prompt, seed, start image, duration, ...).
The ComfyUI tools fill the slots per call, so an agent passes
``workflow_template`` + ``template_params`` instead of hand-editing graph JSON.

Templates live in ``comfyui_workflows/manifest.json`` at the repo root
(gitignored, user-local -- the graphs name model files that exist only on that
machine). ``COMFYUI_WORKFLOWS_DIR`` points somewhere else.

Manifest shape (``version`` 1)::

    {
      "version": 1,
      "workflows": {
        "<name>": {
          "file": "<graph>.api.json",          # API format, relative to the manifest
          "tool": "comfyui_image" | "comfyui_video" | "comfyui_music",
          "operation": "image_to_video",       # comfyui_video only
          "default": false,                    # use when a call names no workflow
          "purpose": "...",
          "output_node": "<node id>",
          "prompt_slot": "prompt",             # filled from the tool's `prompt`
          "seed_slot": "seed",                 # filled from the tool's `seed`
          "reference_image_slot": "start_image",  # from reference_image_path/url
          "tool_params": {...},                # defaults merged under the call
                                               # (workflow_name, workflow_model,
                                               #  workflow_model_stack, model_family, ...)
          "slots": {
            "<slot>": {
              "type": "string|int|float|bool|enum|image",
              "targets": [{"node": "<id>", "input": "<name>", "offset": 0}],
              "default": ..., "required": false, "options": [...],
              "description": "..."
            }
          }
        }
      }
    }

Image slots take a local file path; it is uploaded to ComfyUI's input folder
and the server-side filename is written into the graph.
"""

from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from tools._comfyui.client import ComfyUIClient

ENV_VAR = "COMFYUI_WORKFLOWS_DIR"
MANIFEST_NAME = "manifest.json"
SLOT_TYPES = {"string", "int", "float", "bool", "enum", "image", "audio"}
# Slot types whose value is a local file uploaded to ComfyUI's input folder.
FILE_SLOT_TYPES = {"image", "audio"}

# Stack roles whose files ComfyUIClient.list_models() can see; other entries
# (latent upscalers, tiny preview VAEs, sampler notes) are provenance only.
_CHECKABLE_ROLES = {
    "checkpoint", "diffusion_model", "unet", "text_encoder", "clip",
    "vae", "video_vae", "audio_vae", "lora",
}


class TemplateError(ValueError):
    """A template could not be found, read, or filled."""


@dataclass
class ResolvedTemplate:
    name: str
    workflow: dict[str, Any]
    output_node: str
    tool_params: dict[str, Any]
    filled: dict[str, Any] = field(default_factory=dict)
    file: str = ""
    manifest: str = ""

    def provenance(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "manifest": self.manifest,
            "file": self.file,
            "filled_slots": self.filled,
        }


def templates_dir() -> Path:
    configured = os.environ.get(ENV_VAR)
    if configured:
        return Path(configured).expanduser()
    return Path(__file__).resolve().parents[2] / "comfyui_workflows"


def load_manifest(directory: Path | None = None) -> dict[str, Any]:
    """Return the manifest, or an empty one when there is no manifest file."""
    path = (directory or templates_dir()) / MANIFEST_NAME
    if not path.is_file():
        return {"version": 1, "workflows": {}}
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TemplateError(f"Cannot read ComfyUI template manifest {path}: {exc}") from exc
    if not isinstance(manifest.get("workflows"), dict):
        raise TemplateError(f"{path} has no 'workflows' object")
    return manifest


def templates_for(tool_name: str, directory: Path | None = None) -> dict[str, dict[str, Any]]:
    """Templates whose ``tool`` is *tool_name*, in manifest order.

    A broken manifest yields no templates here (status/info paths must not
    raise); calling a template by name surfaces the error instead.
    """
    try:
        workflows = load_manifest(directory)["workflows"]
    except TemplateError:
        return {}
    return {name: spec for name, spec in workflows.items() if spec.get("tool") == tool_name}


def default_template(
    tool_name: str, operation: str | None = None, directory: Path | None = None
) -> str | None:
    """First template marked ``default`` for the tool (and operation, for video)."""
    for name, spec in templates_for(tool_name, directory).items():
        if not spec.get("default"):
            continue
        if operation is not None and spec.get("operation", operation) != operation:
            continue
        return name
    return None


def template_spec(name: str, tool_name: str, directory: Path | None = None) -> dict[str, Any]:
    workflows = load_manifest(directory)["workflows"]
    if name not in workflows:
        mine = sorted(n for n, s in workflows.items() if s.get("tool") == tool_name)
        raise TemplateError(
            f"Unknown ComfyUI workflow template {name!r}. "
            f"Templates for {tool_name}: {mine or 'none'} "
            f"(manifest: {(directory or templates_dir()) / MANIFEST_NAME})."
        )
    spec = workflows[name]
    if spec.get("tool") != tool_name:
        raise TemplateError(
            f"Workflow template {name!r} is for {spec.get('tool')!r}, not {tool_name!r}."
        )
    for key in ("file", "output_node", "slots"):
        if key not in spec:
            raise TemplateError(f"Workflow template {name!r} is missing {key!r}.")
    for slot, slot_spec in spec["slots"].items():
        if slot_spec.get("type") not in SLOT_TYPES:
            raise TemplateError(
                f"Template {name!r} slot {slot!r} has type {slot_spec.get('type')!r}; "
                f"expected one of {sorted(SLOT_TYPES)}."
            )
    return spec


def required_models(spec: dict[str, Any]) -> list[str]:
    """Model files the template needs, from its provenance model stack."""
    stack = spec.get("tool_params", {}).get("workflow_model_stack") or []
    return [
        item["name"]
        for item in stack
        if isinstance(item, dict) and item.get("name") and item.get("role") in _CHECKABLE_ROLES
    ]


def template_summaries(
    tool_name: str,
    check_models: Callable[[list[str]], tuple[list[str], list[str]]] | None = None,
) -> list[dict[str, Any]]:
    """Human/agent-facing list of a tool's templates, with readiness when checkable."""
    out = []
    for name, spec in templates_for(tool_name).items():
        entry = {
            "name": name,
            "purpose": spec.get("purpose", ""),
            "default": bool(spec.get("default")),
            "output_node": spec.get("output_node"),
            "slots": {
                slot: {
                    k: v for k, v in s.items() if k in ("type", "default", "required", "options", "description")
                }
                for slot, s in spec.get("slots", {}).items()
                if slot not in {spec.get("prompt_slot"), spec.get("seed_slot"), spec.get("reference_image_slot")}
            },
            "filled_from_call": {
                k: spec[k] for k in ("prompt_slot", "seed_slot", "reference_image_slot") if spec.get(k)
            },
        }
        if "operation" in spec:
            entry["operation"] = spec["operation"]
        if check_models is not None:
            _, missing = check_models(required_models(spec))
            entry["ready"] = not missing
            entry["missing_models"] = missing
        out.append(entry)
    return out


def template_ready(
    name: str | None,
    tool_name: str,
    check_models: Callable[[list[str]], tuple[list[str], list[str]]],
) -> bool:
    if not name:
        return False
    try:
        spec = template_spec(name, tool_name)
    except TemplateError:
        return False
    _, missing = check_models(required_models(spec))
    return not missing


def _coerce(name: str, slot: str, spec: dict[str, Any], value: Any) -> Any:
    kind = spec["type"]
    try:
        if kind == "string" or kind in FILE_SLOT_TYPES:
            if not isinstance(value, str):
                raise TypeError
            return value
        if kind == "int":
            if isinstance(value, bool):
                raise TypeError
            return int(value)
        if kind == "float":
            if isinstance(value, bool):
                raise TypeError
            return float(value)
        if kind == "bool":
            if isinstance(value, bool):
                return value
            if isinstance(value, str) and value.strip().lower() in ("true", "false", "1", "0"):
                return value.strip().lower() in ("true", "1")
            raise TypeError
        if kind == "enum":
            if value not in spec.get("options", []):
                raise TemplateError(
                    f"Template {name!r} slot {slot!r}: {value!r} is not one of {spec.get('options')}."
                )
            return value
    except TemplateError:
        raise  # already specific (TemplateError is a ValueError subclass)
    except (TypeError, ValueError):
        raise TemplateError(
            f"Template {name!r} slot {slot!r} expects {kind}, got {value!r}."
        ) from None
    raise TemplateError(f"Template {name!r} slot {slot!r} has unknown type {kind!r}.")


def resolve_template(
    name: str,
    tool_name: str,
    *,
    prompt: str | None,
    seed: int | None,
    template_params: dict[str, Any] | None,
    reference_image_path: str | None = None,
    upload_image: Callable[[Path, str], str] | None = None,
    upload_stem: str = "om",
    directory: Path | None = None,
) -> ResolvedTemplate:
    """Load template *name* and fill its slots for one call."""
    directory = directory or templates_dir()
    spec = template_spec(name, tool_name, directory)
    graph_path = (directory / spec["file"]).resolve()
    try:
        workflow = ComfyUIClient.load_workflow(graph_path)
    except (OSError, json.JSONDecodeError) as exc:
        raise TemplateError(f"Cannot read template graph {graph_path}: {exc}") from exc

    params = dict(template_params or {})
    slots = spec["slots"]
    unknown = sorted(set(params) - set(slots))
    if unknown:
        raise TemplateError(
            f"Template {name!r} has no slot(s) {unknown}. Slots: {sorted(slots)}."
        )

    from_call = {
        spec.get("prompt_slot"): prompt,
        spec.get("seed_slot"): seed,
        spec.get("reference_image_slot"): reference_image_path,
    }
    for slot, value in from_call.items():
        if not slot or value is None:
            continue
        if slot not in slots:
            raise TemplateError(f"Template {name!r} names missing slot {slot!r}.")
        if slot in params and params[slot] != value:
            raise TemplateError(
                f"Template {name!r}: slot {slot!r} is filled from the call's own "
                f"parameter; do not also pass it in template_params."
            )
        params[slot] = value

    workflow = copy.deepcopy(workflow)
    filled: dict[str, Any] = {}
    for slot, slot_spec in slots.items():
        if slot in params:
            value = _coerce(name, slot, slot_spec, params[slot])
        elif slot_spec.get("required"):
            raise TemplateError(f"Template {name!r} requires slot {slot!r}.")
        elif "default" in slot_spec:
            value = slot_spec["default"]
        else:
            continue  # keep the graph's own value

        if slot_spec["type"] in FILE_SLOT_TYPES and slot in params:
            local = Path(value)
            if not local.is_file():
                raise TemplateError(
                    f"Template {name!r} slot {slot!r}: {slot_spec['type']} file not found: {local}"
                )
            if upload_image is None:
                raise TemplateError(f"Template {name!r} slot {slot!r} needs a file upload.")
            # ComfyUI's /upload/image stores any file in the input folder, which is
            # where LoadAudio looks too.
            value = upload_image(local, f"{upload_stem}_{slot}{local.suffix.lower() or '.png'}")
        if slot_spec["type"] == "string" and slot_spec.get("required") and not value.strip():
            raise TemplateError(f"Template {name!r} slot {slot!r} is empty.")

        for target in slot_spec.get("targets", []):
            node = workflow.get(str(target["node"]))
            if node is None or target["input"] not in node.get("inputs", {}):
                raise TemplateError(
                    f"Template {name!r} slot {slot!r} targets "
                    f"{target['node']}.{target['input']}, which is not in {spec['file']}."
                )
            offset = target.get("offset")
            node["inputs"][target["input"]] = value + offset if offset else value
        if slot != spec.get("prompt_slot"):
            filled[slot] = value

    return ResolvedTemplate(
        name=name,
        workflow=workflow,
        output_node=str(spec["output_node"]),
        tool_params=dict(spec.get("tool_params", {})),
        filled=filled,
        file=str(graph_path),
        manifest=str(directory / MANIFEST_NAME),
    )


def apply_overrides(workflow: dict[str, Any], overrides: dict[str, Any] | None) -> dict[str, Any]:
    """Return a copy of *workflow* with ``{node_id: {input: value}}`` applied.

    Strict on purpose: a typo in a node id or input name would otherwise be
    submitted silently and the run would ignore the intended change.
    """
    if not overrides:
        return workflow
    if not isinstance(overrides, dict):
        raise TemplateError("workflow_overrides must be an object of {node_id: {input: value}}.")
    out = copy.deepcopy(workflow)
    for node_id, values in overrides.items():
        node = out.get(str(node_id))
        if node is None:
            raise TemplateError(
                f"workflow_overrides: node {node_id!r} is not in the workflow. "
                f"Nodes: {sorted(out)}"
            )
        if not isinstance(values, dict):
            raise TemplateError(f"workflow_overrides[{node_id!r}] must be an object of inputs.")
        for key, value in values.items():
            if key not in node.get("inputs", {}):
                raise TemplateError(
                    f"workflow_overrides: node {node_id!r} ({node.get('class_type')}) has no "
                    f"input {key!r}. Inputs: {sorted(node.get('inputs', {}))}"
                )
            node["inputs"][key] = value
    return out
