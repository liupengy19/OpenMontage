---
name: runninghub-story
description: Make a story short (剧情短片 / 武侠 / 动作 / dialogue scenes, several characters with lines, vertical 9:16 or landscape 16:9, about 1 min) on RunningHub with the triptych workflow — per shot one Moody Moss text-to-image triptych split locally, then H3 clips. Normal shots draw first / middle / last moment of one camera (first panel pinned, the others storyboard references); scene shots draw three camera angles of one moment and H3 renders them as one generation with cuts (dialogue); continuation shots carry on from the previous clip. No character sheets, plates or image-edit model. Use when the user asks for a story, plot, action or dialogue video, a remake of 《一剑》, or "分镜 / 三联画 / 首尾帧 / 关键帧" on RunningHub.
---

# Story short on RunningHub (triptych workflow)

1. Read `comfyui_workflows/runninghub/WORKFLOW.md`. It is the whole procedure, and the user works in Chinese.
2. Run `.venv\Scripts\python.exe comfyui_workflows\runninghub\rh.py balance`.
3. `triptych.py init <pid> --title "..." --aspect 9:16` (16:9 for landscape). The field guide for `shots.py` is the header of
   `comfyui_workflows/runninghub/story_template/shots.py`; commands in order: `prompts`, `tri`, `pick`, `board`, `clips`.
4. Plan shots before writing prompts:
   - One camera setup and one action or line per shot.
   - Give a key beat 2–4 shots (intent → action → result or reaction) and change the shot size each time.
   - Keep screen direction fixed, and write it in every shot.
   - End a shot mid-motion and start the next one on the same motion.
   - For dialogue or several people in one room, use a **scene shot** (`cuts=[0, t2, t3]`, `seconds` about 10). One triptych holds three camera angles, so faces match, and one H3 generation cuts between them.
   - For a shot that carries straight on with no cut, use `continue_from="<id>"`. It has no triptych; chain at most 3–4.
5. Prompts. Write them yourself every time:
   - **MOSS triptych:** `triptych.py` assembles layout → setting (+ camera) → character bible → three panels → look.
     - You write `CHARACTERS`, `SETTING`, `LOOK`, `camera` and `tri` as natural sentences, with no tag lists or weights.
     - Make each face, hair, garment and prop specific, and give every character a contrasting silhouette and colour.
     - Keep people apart in a panel.
   - **H3 brief:** MiniMax's official full-reference format, from `references/ref-en.txt` of the `h3-prompt-writing` skill. Read it once per session.
     - `triptych.py` builds the six sections. You write `detail` with the anchors for the shot kind; WORKFLOW.md lists them.
     - Describe motion as a physical chain, and write "no slow motion" for action.
     - Give the camera as type + amplitude + speed, and put each sound where it happens.
     - Write only what should appear, never "no …".
     - Speech goes as `<d>[Chinese] …</d>` with `(Sx)`.
     - STYLE + detail must be 350–500 words; `triptych.py prompts` checks this.
   - **Pinning:** normal shots pin only the first frame. Use `pin="all"` only when the panels are clean and the timing must land exactly.
6. When picking triptych candidates, prefer the one whose faces match the earlier shots.
7. Show the user the beat sheet before generating, and the storyboard (`triptych.py board`) before rendering clips. If the user handed the job over entirely ("全权负责"), don't wait at either checkpoint.
8. In the edit, keep the best 2–3 s of each clip.
9. Rules:
   - Write every prompt yourself; no LLM rewriter nodes.
   - RunningHub only, never the local ComfyUI.
   - Never print an API key.
   - Don't commit.

Look up measured costs, models, findings and gotchas in `comfyui_workflows/runninghub/README.md`.
