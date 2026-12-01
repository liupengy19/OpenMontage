"""Contract tests for user ComfyUI workflow templates and workflow_overrides.

Templates live in a manifest (``COMFYUI_WORKFLOWS_DIR``) next to API-format
graphs. The ComfyUI tools fill named slots per call, so these tests pin:
slot filling (prompt / seed / reference image / template_params), strict
errors, default-template routing, status/readiness, overrides, provenance,
and selector eligibility.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools._comfyui import templates as tpl
from tools.audio.comfyui_music import ComfyUIMusic
from tools.base_tool import BaseTool, ToolStatus
from tools.graphics.comfyui_image import ComfyUIImage
from tools.graphics.image_selector import ImageSelector
from tools.video.comfyui_video import ComfyUIVideo
from tools.video.video_selector import VideoSelector

IMAGE_GRAPH = {
    "prompt": {"class_type": "CLIPTextEncode", "inputs": {"text": "", "clip": ["9", 1]}},
    "ksampler": {"class_type": "KSamplerAdvanced", "inputs": {"noise_seed": 1, "steps": 9}},
    "resolution": {"class_type": "ResolutionSelector", "inputs": {"aspect_ratio": "1:1 (Square)", "megapixels": 2}},
    "save_image": {"class_type": "SaveImage", "inputs": {"filename_prefix": "x", "images": ["8", 0]}},
}

VIDEO_GRAPH = {
    "prompt": {"class_type": "PrimitiveStringMultiline", "inputs": {"value": ""}},
    "seed": {"class_type": "PrimitiveInt", "inputs": {"value": 1}},
    "duration_seconds": {"class_type": "PrimitiveFloat", "inputs": {"value": 10.0}},
    "scene_image": {"class_type": "LoadImage", "inputs": {"image": "example.png"}},
    "character_image": {"class_type": "LoadImage", "inputs": {"image": "example.png"}},
    "voice_audio": {"class_type": "LoadAudio", "inputs": {"audio": "example.wav"}},
    "save_video": {"class_type": "SaveVideo", "inputs": {"filename_prefix": "v", "video": ["7", 0]}},
}

MUSIC_GRAPH = {
    "tags": {"class_type": "TextEncodeAceStepAudio", "inputs": {"tags": "", "lyrics": ""}},
    "sampler": {"class_type": "KSampler", "inputs": {"seed": 0}},
    "save_audio": {"class_type": "SaveAudioMP3", "inputs": {"filename_prefix": "m"}},
}

STACK = [
    {"name": "model.safetensors", "role": "diffusion_model"},
    {"name": "upscaler.safetensors", "role": "latent_upscaler"},
    {"role": "sampling", "steps": 8},
]


def _manifest(image_default=True, video_default=True, music_default=False):
    return {
        "version": 1,
        "workflows": {
            "img": {
                "file": "img.api.json", "tool": "comfyui_image", "default": image_default,
                "output_node": "save_image", "prompt_slot": "prompt", "seed_slot": "seed",
                "tool_params": {"workflow_name": "Image tpl", "workflow_model": "img-model",
                                "workflow_model_stack": STACK},
                "slots": {
                    "prompt": {"type": "string", "required": True, "targets": [{"node": "prompt", "input": "text"}]},
                    "seed": {"type": "int", "targets": [{"node": "ksampler", "input": "noise_seed"}]},
                    "aspect_ratio": {"type": "enum", "default": "16:9 (Widescreen)",
                                     "options": ["16:9 (Widescreen)", "9:16 (Portrait Widescreen)"],
                                     "targets": [{"node": "resolution", "input": "aspect_ratio"}]},
                    "steps": {"type": "int", "default": 9, "targets": [{"node": "ksampler", "input": "steps"}]},
                },
            },
            "vid": {
                "file": "vid.api.json", "tool": "comfyui_video", "operation": "image_to_video",
                "default": video_default, "output_node": "save_video",
                "prompt_slot": "prompt", "seed_slot": "seed", "reference_image_slot": "scene_image",
                "tool_params": {"model_family": "minimax_h3_local", "workflow_model": "H3 local",
                                "workflow_model_stack": STACK},
                "slots": {
                    "prompt": {"type": "string", "required": True, "targets": [{"node": "prompt", "input": "value"}]},
                    "seed": {"type": "int", "targets": [{"node": "seed", "input": "value"}]},
                    "duration_seconds": {"type": "float", "default": 8.0, "targets": [{"node": "duration_seconds", "input": "value"}]},
                    "scene_image": {"type": "image", "required": True, "targets": [{"node": "scene_image", "input": "image"}]},
                    "character_image": {"type": "image", "targets": [{"node": "character_image", "input": "image"}]},
                    "voice_audio": {"type": "audio", "targets": [{"node": "voice_audio", "input": "audio"}]},
                },
            },
            "mus": {
                "file": "mus.api.json", "tool": "comfyui_music", "default": music_default,
                "output_node": "save_audio", "prompt_slot": "tags", "seed_slot": "seed",
                "slots": {
                    "tags": {"type": "string", "required": True, "targets": [{"node": "tags", "input": "tags"}]},
                    "seed": {"type": "int", "targets": [{"node": "sampler", "input": "seed"}]},
                    "lyrics": {"type": "string", "default": "", "targets": [{"node": "tags", "input": "lyrics"}]},
                },
            },
        },
    }


@pytest.fixture
def tpl_dir(tmp_path, monkeypatch):
    d = tmp_path / "comfyui_workflows"
    d.mkdir()
    (d / "img.api.json").write_text(json.dumps(IMAGE_GRAPH), encoding="utf-8")
    (d / "vid.api.json").write_text(json.dumps(VIDEO_GRAPH), encoding="utf-8")
    (d / "mus.api.json").write_text(json.dumps(MUSIC_GRAPH), encoding="utf-8")
    (d / "manifest.json").write_text(json.dumps(_manifest()), encoding="utf-8")
    monkeypatch.setenv("COMFYUI_WORKFLOWS_DIR", str(d))
    return d


def _write_manifest(d: Path, **kw):
    (d / "manifest.json").write_text(json.dumps(_manifest(**kw)), encoding="utf-8")


def _media(tmp_path, name):
    p = tmp_path / name
    p.write_bytes(b"\x00")
    return p


def _wire(tool, seen, *, models_missing=()):
    tool._client.is_available = lambda: True
    tool._client.check_models = lambda names: (
        [n for n in names if n not in models_missing],
        [n for n in names if n in models_missing],
    )
    uploads = seen.setdefault("uploads", [])

    def fake_upload(path, name):
        uploads.append((Path(path).name, name))
        return f"server_{name}"

    def fake_generate(workflow, output_node, dest, **kwargs):
        seen["workflow"] = workflow
        seen["output_node"] = output_node
        return [Path(dest)]

    tool._client.upload_image = fake_upload
    tool._client.generate = fake_generate


# ----------------------------------------------------------------------
# templates module
# ----------------------------------------------------------------------

class TestResolveTemplate:

    def test_fills_prompt_seed_params_and_defaults(self, tpl_dir):
        r = tpl.resolve_template(
            "img", "comfyui_image", prompt="a lighthouse", seed=42,
            template_params={"aspect_ratio": "9:16 (Portrait Widescreen)"},
        )
        w = r.workflow
        assert w["prompt"]["inputs"]["text"] == "a lighthouse"
        assert w["ksampler"]["inputs"]["noise_seed"] == 42
        assert w["resolution"]["inputs"]["aspect_ratio"] == "9:16 (Portrait Widescreen)"
        assert w["ksampler"]["inputs"]["steps"] == 9
        assert r.output_node == "save_image"
        assert "prompt" not in r.filled and r.filled["seed"] == 42
        # the template file itself is untouched
        assert json.loads((tpl_dir / "img.api.json").read_text())["prompt"]["inputs"]["text"] == ""

    def test_seed_offset_targets(self, tpl_dir):
        m = _manifest()
        m["workflows"]["img"]["slots"]["seed"]["targets"].append(
            {"node": "resolution", "input": "megapixels", "offset": 1}
        )
        (tpl_dir / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
        r = tpl.resolve_template("img", "comfyui_image", prompt="p", seed=10, template_params=None)
        assert r.workflow["resolution"]["inputs"]["megapixels"] == 11

    @pytest.mark.parametrize(
        "params, message",
        [
            ({"aspect_ratio": "4:3"}, "is not one of"),
            ({"steps": "many"}, "expects int"),
            ({"nope": 1}, "has no slot"),
            ({"prompt": "other"}, "filled from the call"),
        ],
    )
    def test_bad_params_are_rejected(self, tpl_dir, params, message):
        with pytest.raises(tpl.TemplateError, match=message):
            tpl.resolve_template("img", "comfyui_image", prompt="p", seed=1, template_params=params)

    def test_required_slot_and_wrong_tool(self, tpl_dir):
        with pytest.raises(tpl.TemplateError, match="requires slot 'prompt'"):
            tpl.resolve_template("img", "comfyui_image", prompt=None, seed=1, template_params=None)
        with pytest.raises(tpl.TemplateError, match="is for 'comfyui_video'"):
            tpl.template_spec("vid", "comfyui_image")
        with pytest.raises(tpl.TemplateError, match="Unknown ComfyUI workflow template"):
            tpl.template_spec("missing", "comfyui_image")

    def test_target_must_exist_in_graph(self, tpl_dir):
        m = _manifest()
        m["workflows"]["img"]["slots"]["steps"]["targets"] = [{"node": "ksampler", "input": "stepz"}]
        (tpl_dir / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
        with pytest.raises(tpl.TemplateError, match="ksampler.stepz"):
            tpl.resolve_template("img", "comfyui_image", prompt="p", seed=1, template_params=None)

    def test_image_and_audio_slots_upload(self, tpl_dir, tmp_path):
        uploads = []
        scene = _media(tmp_path, "scene.png")
        voice = _media(tmp_path, "voice.wav")
        r = tpl.resolve_template(
            "vid", "comfyui_video", prompt="p", seed=3,
            template_params={"voice_audio": str(voice)},
            reference_image_path=str(scene),
            upload_image=lambda path, name: uploads.append(name) or f"srv/{name}",
            upload_stem="om_clip",
        )
        assert r.workflow["scene_image"]["inputs"]["image"] == "srv/om_clip_scene_image.png"
        assert r.workflow["voice_audio"]["inputs"]["audio"] == "srv/om_clip_voice_audio.wav"
        assert uploads == ["om_clip_scene_image.png", "om_clip_voice_audio.wav"]

    def test_missing_file_is_rejected(self, tpl_dir, tmp_path):
        with pytest.raises(tpl.TemplateError, match="image file not found"):
            tpl.resolve_template(
                "vid", "comfyui_video", prompt="p", seed=1, template_params=None,
                reference_image_path=str(tmp_path / "nope.png"), upload_image=lambda p, n: n,
            )

    def test_default_template_by_tool_and_operation(self, tpl_dir):
        assert tpl.default_template("comfyui_image") == "img"
        assert tpl.default_template("comfyui_video", "image_to_video") == "vid"
        assert tpl.default_template("comfyui_video", "text_to_video") is None
        assert tpl.default_template("comfyui_music") is None

    def test_broken_manifest_yields_no_templates(self, tpl_dir):
        (tpl_dir / "manifest.json").write_text("{not json", encoding="utf-8")
        assert tpl.templates_for("comfyui_image") == {}
        assert tpl.default_template("comfyui_image") is None

    def test_required_models_only_checkable_roles(self, tpl_dir):
        spec = tpl.template_spec("img", "comfyui_image")
        assert tpl.required_models(spec) == ["model.safetensors"]


class TestApplyOverrides:

    def test_applies_and_copies(self):
        out = tpl.apply_overrides(IMAGE_GRAPH, {"ksampler": {"steps": 20}})
        assert out["ksampler"]["inputs"]["steps"] == 20
        assert IMAGE_GRAPH["ksampler"]["inputs"]["steps"] == 9

    @pytest.mark.parametrize(
        "overrides, message",
        [
            ({"nope": {"steps": 1}}, "is not in the workflow"),
            ({"ksampler": {"stepz": 1}}, "has no input 'stepz'"),
            ({"ksampler": 5}, "must be an object"),
        ],
    )
    def test_rejects_typos(self, overrides, message):
        with pytest.raises(tpl.TemplateError, match=message):
            tpl.apply_overrides(IMAGE_GRAPH, overrides)


# ----------------------------------------------------------------------
# comfyui_image
# ----------------------------------------------------------------------

class TestImageTemplates:

    def test_named_template_fills_graph_and_records_provenance(self, tpl_dir, tmp_path):
        tool, seen = ComfyUIImage(), {}
        _wire(tool, seen)
        result = tool.execute({
            "prompt": "studio portrait", "seed": 7, "workflow_template": "img",
            "template_params": {"aspect_ratio": "9:16 (Portrait Widescreen)"},
            "workflow_overrides": {"ksampler": {"steps": 12}},
            "output_path": str(tmp_path / "out.png"),
        })
        assert result.success, result.error
        assert seen["output_node"] == "save_image"
        w = seen["workflow"]
        assert w["prompt"]["inputs"]["text"] == "studio portrait"
        assert w["ksampler"]["inputs"]["noise_seed"] == 7
        assert w["ksampler"]["inputs"]["steps"] == 12  # override applied after slots
        prov = result.data["workflow_provenance"]
        assert prov["source"] == "workflow_template"
        assert prov["workflow_template"]["name"] == "img"
        assert prov["model_stack_source"] == "template_manifest"
        assert prov["workflow_overrides"] == {"ksampler": {"steps": 12}}
        assert result.model == "img-model"
        # custom graphs report the produced file, not bundled defaults
        assert result.data["steps"] is None

    def test_default_template_used_for_plain_call(self, tpl_dir, tmp_path):
        tool, seen = ComfyUIImage(), {}
        _wire(tool, seen)
        result = tool.execute({"prompt": "plain", "output_path": str(tmp_path / "o.png")})
        assert result.success, result.error
        assert seen["workflow"]["prompt"]["inputs"]["text"] == "plain"
        assert result.data["workflow_provenance"]["workflow_template"]["name"] == "img"

    def test_no_default_means_bundled_path(self, tpl_dir, tmp_path):
        _write_manifest(tpl_dir, image_default=False)
        tool, seen = ComfyUIImage(), {}
        _wire(tool, seen)
        result = tool.execute({"prompt": "plain", "output_path": str(tmp_path / "o.png")})
        assert result.success, result.error
        assert result.data["workflow_provenance"]["source"] == "bundled"

    def test_template_and_raw_workflow_conflict(self, tpl_dir):
        result = ComfyUIImage().execute({
            "prompt": "x", "workflow_template": "img", "workflow_json": "{}", "output_node": "1",
        })
        assert not result.success and "either workflow_template" in result.error

    def test_overrides_need_custom_workflow(self, tpl_dir):
        _write_manifest(tpl_dir, image_default=False)
        result = ComfyUIImage().execute({"prompt": "x", "workflow_overrides": {"1": {"a": 1}}})
        assert not result.success and "workflow_overrides applies" in result.error

    def test_bad_template_param_is_a_clean_error(self, tpl_dir, tmp_path):
        tool, seen = ComfyUIImage(), {}
        _wire(tool, seen)
        result = tool.execute({
            "prompt": "x", "workflow_template": "img", "template_params": {"aspect_ratio": "4:3"},
            "output_path": str(tmp_path / "o.png"),
        })
        assert not result.success and "is not one of" in result.error
        assert "workflow" not in seen

    def test_status_available_through_ready_default_template(self, tpl_dir):
        tool = ComfyUIImage()
        tool._client.is_available = lambda: True
        # bundled FLUX models missing, template model present
        tool._client.check_models = lambda names: (
            [n for n in names if n == "model.safetensors"],
            [n for n in names if n != "model.safetensors"],
        )
        assert tool.get_status() == ToolStatus.AVAILABLE
        info = tool.get_info()
        assert info["default_workflow_template"] == "img"
        assert info["workflow_templates"][0]["ready"] is True

    def test_status_degraded_when_template_models_missing(self, tpl_dir):
        tool = ComfyUIImage()
        tool._client.is_available = lambda: True
        tool._client.check_models = lambda names: ([], list(names))
        assert tool.get_status() == ToolStatus.DEGRADED


# ----------------------------------------------------------------------
# comfyui_video
# ----------------------------------------------------------------------

class TestVideoTemplates:

    def test_reference_image_and_template_params_upload(self, tpl_dir, tmp_path):
        tool, seen = ComfyUIVideo(), {}
        _wire(tool, seen)
        scene = _media(tmp_path, "plate.png")
        face = _media(tmp_path, "face.png")
        result = tool.execute({
            "prompt": "brief", "seed": 5, "operation": "image_to_video",
            "workflow_template": "vid", "reference_image_path": str(scene),
            "template_params": {"character_image": str(face), "duration_seconds": 8},
            "output_path": str(tmp_path / "clip.mp4"),
        })
        assert result.success, result.error
        w = seen["workflow"]
        assert w["prompt"]["inputs"]["value"] == "brief"
        assert w["seed"]["inputs"]["value"] == 5
        assert w["duration_seconds"]["inputs"]["value"] == 8.0
        assert w["scene_image"]["inputs"]["image"].startswith("server_om_clip_scene_image")
        assert w["character_image"]["inputs"]["image"].startswith("server_om_clip_character_image")
        assert seen["output_node"] == "save_video"
        assert result.data["workflow_provenance"]["source"] == "workflow_template"
        assert result.model == "H3 local"

    def test_missing_reference_names_the_parameter(self, tpl_dir, tmp_path):
        tool, seen = ComfyUIVideo(), {}
        _wire(tool, seen)
        result = tool.execute({
            "prompt": "brief", "operation": "image_to_video", "workflow_template": "vid",
            "output_path": str(tmp_path / "clip.mp4"),
        })
        assert not result.success
        assert "reference_image_path" in result.error

    def test_default_template_for_operation(self, tpl_dir, tmp_path):
        tool, seen = ComfyUIVideo(), {}
        _wire(tool, seen)
        result = tool.execute({
            "prompt": "brief", "operation": "image_to_video",
            "reference_image_path": str(_media(tmp_path, "p.png")),
            "output_path": str(tmp_path / "clip.mp4"),
        })
        assert result.success, result.error
        assert result.data["workflow_provenance"]["workflow_template"]["name"] == "vid"

    def test_explicit_partner_family_skips_default_template(self, tpl_dir, tmp_path):
        tool, seen = ComfyUIVideo(), {}
        _wire(tool, seen)
        tool._client.has_node = lambda cls: True
        result = tool.execute({
            "prompt": "brief", "operation": "text_to_video", "model_family": "seedance_2.5",
            "output_path": str(tmp_path / "clip.mp4"),
        })
        assert result.success, result.error
        assert result.data["workflow_provenance"]["source"] == "comfyui_partner_node"

    def test_reference_image_node_for_raw_workflow(self, tpl_dir, tmp_path):
        tool, seen = ComfyUIVideo(), {}
        _wire(tool, seen)
        result = tool.execute({
            "prompt": "x", "operation": "image_to_video",
            "workflow_json": json.dumps(VIDEO_GRAPH), "output_node": "save_video",
            "reference_image_path": str(_media(tmp_path, "start.jpg")),
            "reference_image_node": "scene_image",
            "output_path": str(tmp_path / "clip.mp4"),
        })
        assert result.success, result.error
        assert seen["workflow"]["scene_image"]["inputs"]["image"] == "server_om_clip.jpg"

    def test_operation_status_from_default_template(self, tpl_dir):
        tool = ComfyUIVideo()
        tool._client.is_available = lambda: True
        tool._client.check_models = lambda names: (
            [n for n in names if n == "model.safetensors"],
            [n for n in names if n != "model.safetensors"],
        )
        assert tool.operation_statuses() == {
            "text_to_video": "degraded",
            "image_to_video": "available",
        }
        assert tool.get_info()["default_workflow_templates"]["image_to_video"] == "vid"


# ----------------------------------------------------------------------
# comfyui_music
# ----------------------------------------------------------------------

def test_music_template_fills_prompt_slot(tpl_dir, tmp_path):
    tool, seen = ComfyUIMusic(), {}
    _wire(tool, seen)
    tool._probe_duration = staticmethod(lambda path: 30.0)
    result = tool.execute({
        "prompt": "lofi piano", "seed": 9, "workflow_template": "mus",
        "template_params": {"lyrics": "[verse] hi"},
        "output_path": str(tmp_path / "m.mp3"),
    })
    assert result.success, result.error
    w = seen["workflow"]
    assert w["tags"]["inputs"] == {"tags": "lofi piano", "lyrics": "[verse] hi"}
    assert w["sampler"]["inputs"]["seed"] == 9
    assert seen["output_node"] == "save_audio"


# ----------------------------------------------------------------------
# selectors
# ----------------------------------------------------------------------

class _TemplateCapable(BaseTool):
    name = "comfyui_video"
    capability = "video_generation"
    provider = "comfyui"
    supports = {"custom_workflow": True, "workflow_templates": True}
    input_schema = {"type": "object", "properties": {"workflow_template": {"type": "string"}}}

    def get_status(self):
        return ToolStatus.DEGRADED

    def is_operation_available(self, operation):
        return False

    def execute(self, inputs):
        raise AssertionError("not used")


class _CustomOnly(_TemplateCapable):
    supports = {"custom_workflow": True}


class TestSelectorTemplates:

    @pytest.mark.parametrize("selector_cls", [VideoSelector, ImageSelector])
    def test_template_routes_without_output_node(self, selector_cls):
        selector = selector_cls()
        inputs = {"prompt": "x", "operation": "image_to_video", "workflow_template": "vid"}
        if selector_cls is ImageSelector:
            inputs.pop("operation")
        assert [t.name for t in selector._filter_candidates(inputs, [_TemplateCapable()])] == ["comfyui_video"]
        assert selector._tool_selectable(_TemplateCapable(), inputs) is True

    @pytest.mark.parametrize("selector_cls", [VideoSelector, ImageSelector])
    def test_template_needs_template_support(self, selector_cls):
        selector = selector_cls()
        inputs = {"prompt": "x", "workflow_template": "vid"}
        assert selector._filter_candidates(inputs, [_CustomOnly()]) == []

    def test_selector_schemas_expose_template_inputs(self):
        for selector in (VideoSelector(), ImageSelector()):
            props = selector.input_schema["properties"]
            for field in ("workflow_template", "template_params", "workflow_overrides"):
                assert field in props, f"{selector.name} missing {field}"
