---
name: runninghub-story
description: Make a story short (剧情短片 / 短剧 / 武侠 / 动作 / dialogue scenes, several characters with lines, vertical 9:16 or landscape 16:9, about 1 min) on RunningHub — per shot one Moody Moss image of the opening moment, given to MiniMax H3 as a plain reference (nothing pinned), with the action written in the H3 prompt. Continuation shots carry on from the previous clip; triptych and scene shots exist but are not recommended for now. No character sheets, plates or image-edit model. Use when the user asks for a story, plot, action or dialogue video, a short drama, or "分镜 / 关键帧 / 参考图" on RunningHub.
---

# Story short on RunningHub

1. Read `comfyui_workflows/runninghub/WORKFLOW.md`. It is the whole procedure, and the user works in Chinese.
   Setup on a new machine is at the top of `comfyui_workflows/runninghub/README.md`.
2. Commands run from the repo root on Linux: `source .venv/bin/activate`, `RH=comfyui_workflows/runninghub`, then
   `python $RH/rh.py balance`.
3. `python $RH/triptych.py init <pid> --title "..." --aspect 9:16` (16:9 for landscape). The field guide for `shots.py` is
   the header of `$RH/story_template/shots.py`; commands in order: `prompts`, `images`, `pick`, `board`, `clips`.
4. No web research: an original story skips OpenMontage's research stage (its web searches). Search only when the user
   wants real places, people or history.
5. Plan shots before writing prompts:
   - One camera setup and one action or line per shot.
   - Give a key beat 2–4 shots (intent → action → result or reaction) and change the shot size each time.
   - Keep screen direction fixed, and write it in every shot.
   - End a shot mid-motion and start the next one on the same motion.
   - Dialogue: a two-shot, then one over-the-shoulder close-up per line, each its own shot.
   - Someone who enters during a shot stays out of its picture (`frames={key: ()}`); `detail` describes the entrance.
   - For a shot that carries straight on with no cut, use `continue_from="<id>"` (no image); chain at most 3–4.
6. Prompts. Write them yourself every time:
   - **MOSS still:** `triptych.py` assembles format → setting + `camera` → character bible → the moment (`still`) → look.
     - Write `CHARACTERS`, `SETTING`, `LOOK`, `camera` and `still` as natural sentences, with no tag lists or weights.
     - Make each face, hair, garment and prop specific, and give every character a contrasting silhouette and colour.
     - Keep people apart in the picture. Name characters as `{key}` (their `CHARACTERS` key), never a literal `{name}`.
   - **H3 brief:** MiniMax's official full-reference format, from `references/ref-en.txt` of the `h3-prompt-writing` skill.
     Read it once per session.
     - `triptych.py` builds the six sections (`[reference generation]`, the picture as a reference for characters, clothes
       and setting). You write `detail`: `[Shot 1] The shot opens on <framing>, ...` — the opening in words, no
       `{KF}`/`{KM}`/`{KL}`.
     - Describe motion as a physical chain, and write "no slow motion" for action.
     - Give the camera as type + amplitude + speed, and put each sound where it happens.
     - Write only what should appear, never "no …".
     - Speech goes as `<d>[Chinese] …</d>` with `(Sx)`.
     - STYLE + detail must be 350–500 words; `triptych.py prompts` checks this and flags unresolved placeholders.
7. When picking image candidates, prefer the one whose faces match the earlier shots.
8. Show the user the beat sheet before generating, and the storyboard (`triptych.py board`) before rendering clips. If the
   user handed the job over entirely ("全权负责"), don't wait at either checkpoint.
9. In the edit, keep the best 2–3 s of each clip.
10. Rules:
    - Write every prompt yourself; no LLM rewriter nodes.
    - RunningHub only, never the local ComfyUI.
    - Never print an API key.
    - Don't commit.

Look up measured costs, models, findings and gotchas in `comfyui_workflows/runninghub/README.md`.
