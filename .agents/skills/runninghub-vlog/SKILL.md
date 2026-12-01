---
name: runninghub-vlog
description: Make a character-led vertical vlog (a recurring host talks to camera at a series of places, Chinese speech, captions, BGM) or a fast-cut showcase reel on RunningHub cloud GPUs with the user's Moody Moss + MiniMax H3 workflows. Use when the user asks for a video "用 runninghub / 云端 / 不用本地 comfyui", a sequel to the Tsinghua vlogs, or any multi-clip talking-host video that should not use the local GPU. For story / plot / dialogue shorts use the runninghub-story skill instead.
---

# RunningHub character vlog

Read `comfyui_workflows/runninghub/README.md` first. It covers commands, prompt formats, costs and gotchas. Copy the `shots.py` style of the reference project that matches:
- `projects/tsinghua-2min-tour`: talking vlog, 15 × 8 s.
- `projects/tsinghua-1min-showcase`: fast-cut showcase reel, 12 technique clips cut on the beat to 60 s with `reel.py`. Its steps are in the "Showcase reel" section of the README.

A story, action or dialogue short is the `runninghub-story` skill.

AGENT_GUIDE.md governance still applies. When the user hands the job over entirely ("全权负责"), log an `approval_policy` decision and don't stop at checkpoints.

1. Check the balance first: `.venv\Scripts\python.exe comfyui_workflows\runninghub\rh.py balance`. It spends member credits first and falls back to the wallet. Keys come from `.env`; never print them.
2. Create the project:

   ```powershell
   .venv\Scripts\python.exe comfyui_workflows\runninghub\vlog.py init <pid> --title "..." --from tsinghua-2min-tour
   ```

   `--from` keeps 林晓 with the same character sheet and voice. For a new host, see "New host" in the README.
3. Research the places and write the research / proposal / script / scene_plan checkpoints. `projects/tsinghua-2min-tour/build_artifacts.py` is a compact example. Use scene ids `sc01`, `sc02`, … to match the shot ids.
4. Write `projects/<pid>/shots.py`:
   - one dict per 8 s clip;
   - `line`: about 20–30 Chinese characters;
   - `plate`: an English MOSS caption of the empty place;
   - `features`: what H3 must keep;
   - keep `CHARACTER` word-for-word identical to the character sheet;
   - write years in words (一九零九年).
5. Music: save a track at least as long as the video to `projects/<pid>/assets/music/bgm.mp3`, from `pixabay_music` or another music tool.
6. Run the whole pipeline in a background shell: `vlog.py all <pid>`. Or step by step: `prompts`, `plates` (check `edit/plates_sheet.png`), `clips`, `sheet <pid> clips`, `review`, `compose`, `finalize`.
7. Before presenting, look at `edit/clips_sheet.png` and `renders/review_frames/`. The `finalize` JSON line must show status `pass`. Send `renders/final.mp4` with SendUserFile and report the cost from `runninghub_costs.json`.

Rules:
- Never use the local ComfyUI.
- Write every prompt yourself; no rewriter nodes.
- Keep any model upload private (Partial Visible, only the user).
