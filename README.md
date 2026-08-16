# Hand Cricket vs the Machine

Show 0-5 fingers to one hand, the computer throws a random number, real
hand-cricket rules resolve each ball. Two run modes:

- `python main.py` — Tier 0, fully local, **never touches the network**.
- `python main.py --x2` — also streams your webcam to X2 and composites
  a computer hand into the live feed. **This is the only command in this
  codebase that opens a connection and spends credits.** Nothing else
  does, including importing `reactor_client.py` on its own.

## Run it (local only)

```bash
cd ~/Documents/Code/hand-cricket-vs-machine
source .venv/bin/activate
python main.py
```

First run will prompt macOS for camera access — grant it to whatever
terminal app you're running from (System Settings > Privacy & Security
> Camera), then re-run.

**Controls:** hold a finger count steady for ~0.6s to throw a ball.
`r` to play again, `q` to quit.

**Logs:** every run writes a timestamped file to `logs/session_*.log`,
mirroring everything printed to the terminal (including the `--x2`
bridge's background-thread output). Useful for reviewing a session
afterward instead of relying on what scrolled past live -- especially
the one `--x2` run, since that's the one you can't casually repeat.

## Run it with X2 (spends credits — deliberate step)

```bash
cp .env.example .env   # if not already done
# edit .env yourself, paste your real REACTOR_API_KEY, save
python main.py --x2
```

**Debugging trail (each found via a real run, logged to `logs/`):**

1. `MODEL_NAME = "x2"` → `404 model not found`.
2. `MODEL_NAME = "reactor/x2"` (guessed by analogy with LingBot World 2) → same 404.
3. `MODEL_NAME = "xmax/x2"` (from the account dashboard, not a guess) → **connected.**
4. Connected but `upload_file()` rejected with `Cannot upload file, status is "waiting". Must be "ready"` → fixed by polling for `ReactorStatus.READY` before touching tracks/uploads.
5. Everything succeeded with zero errors, but `on_frame` never fired → track name was guessed as `"source_video"`, corrected to `"source"` per a real `get_capabilities()` response; also added the missing `resume_track("main_video")` subscribe step.
6. Still zero frames after that → root cause: `set_prompt` was bundled with an undocumented `reference_image` field. The real schema (`docs.reactor.inc/model-api-reference/x2/schema`) has `set_reference_image` as a **separate** command. Fixed to send `set_reference_image` then `set_prompt` as two calls.

As of the last code change, all of the above are fixed and offline-verified (imports, syntax), but **the two-command fix itself has not yet been run live** — that's the next test.

## Known constraints, stated plainly

- **Range is 0-5, not 0-6.** A single hand only has five fingers; real
  hand cricket's 0-6 range doesn't fit on one hand without an extra
  convention. Scoped down honestly rather than faking a 6.
- **mediapipe is pinned to 1.0.0, not latest.** 1.0.1 crashes on this
  machine (Apple Silicon + Metal) inside `TensorsToDetectionsCalculator`
  regardless of CPU/GPU delegate setting — a real regression found
  while building this, not a config mistake. Confirmed reproducible;
  worth reporting upstream. Do not casually upgrade mediapipe here
  without retesting.
- **`opencv-python` and `av` both bundle their own `libavdevice`.**
  Loading both in one process (which `--x2` mode does) triggers a macOS
  duplicate-Objective-C-class warning — Apple's own description is "may
  cause spurious casting failures and mysterious crashes." It did not
  crash in offline testing, but it's a known landmine class of bug.
  If `--x2` mode misbehaves in a way that doesn't match the error
  messages being printed, suspect this first.
- **The composited hand's finger count is not reliably accurate**, even
  though the reference image is. X2 reinterprets the reference through
  the prompt rather than copying it pixel-for-pixel, so a correct
  reference doesn't guarantee a correct result. Two prompt strategies
  were tried live (generic free-form English, and X2's documented
  "Dimension Interaction" capability prefix) — the pipeline worked
  flawlessly both times (frames flowed, zero errors), but visual
  correctness varied: one rendered a hand with the wrong finger count,
  the other rendered no hand at all. Most likely cause: the reference
  images are flat vector icons on a transparent background, not
  photographic reference characters, which is probably outside what
  X2's insertion training expects regardless of wording. Accepted as a
  known limitation rather than continuing to spend credits chasing a
  fix that may not exist at the prompting layer.

  **Update:** tried real photos too (`assets/computer_hands_photo/`,
  each one visually verified by hand before use), at full size and
  resized down to the icons' scale -- neither rendered anything at all,
  which ruled out "size" as the confound. Landed on keycap-style number
  badges instead of hand illustrations (`generate_reference_numbers.py`,
  `assets/computer_numbers/`) -- sidesteps finger-count ambiguity
  entirely, since a numeral is either right or obviously wrong. Also
  added a `reset` command before every new composite request (previously
  missing -- `set_reference_image`/`set_prompt` only ever *add* to
  what's active, they don't clear the prior ball's badge on their own).

  **Deliberate scope decision:** a local OpenCV overlay that would
  guarantee the correct number (bypassing X2's generation entirely) was
  built, tested, and confirmed working -- then removed on purpose. The
  requirement is that X2 itself is the only thing that renders onto the
  video; a correct-by-construction local overlay would violate that,
  even though it's the more reliable option.

  **Final test:** extended the post-composite wait from 3s to 12s to
  check whether accuracy improves the longer generation runs past
  `reset` rather than being wrong for the whole round. It doesn't
  reliably. Reverted to 3s. **This is the accepted final state**: X2 is
  the only thing rendering onto the video, and the number it renders is
  not guaranteed correct. The pipeline (connect, auth, live steering,
  frame streaming) is solid and proven across many runs; generation
  accuracy for this specific task is a known, accepted limitation, not
  a bug left unfixed.
- **The X2 command schema is confirmed** (see the debugging trail above
  and `docs.reactor.inc/model-api-reference/x2/schema`), and the full
  pipeline (connect, upload, live compositing, frame streaming back) is
  confirmed working end-to-end across many live runs -- the remaining
  open problem is specifically generation *accuracy*, not the pipeline.

## Files

- `hand_tracking.py` — MediaPipe Tasks hand landmarker, finger counting
- `game.py` — hand-cricket scoring rules, no model involved
- `overlay.py` — score/state HUD drawn with OpenCV
- `main.py` — capture loop, hold-to-confirm timing, entry point, `--x2` flag
- `reactor_client.py` — the X2 bridge: async session on a background
  thread, webcam published as source video, reference hands uploaded
  once at connect, computer moves sent as live compositing commands
- `generate_reference_hands.py` — one-off script that drew the six
  reference images in `assets/computer_hands/`; deterministic, not
  model-generated, so the finger count is guaranteed correct
