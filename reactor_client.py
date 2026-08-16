"""Bridges the synchronous OpenCV game loop to the async reactor_sdk session
against X2.

IMPORTANT -- nothing in this module opens a network connection on import.
X2Bridge.start() must be called explicitly, and it is the ONLY place a real
session is opened. The caller controls exactly when that happens.

Command schema below is now confirmed against docs.reactor.inc/model-api-
reference/x2/schema (previously guessed and wrong -- see git history / the
session logs in logs/ for the debugging trail: wrong model name twice,
missing READY wait, wrong track name, missing resume_track, and a bundled
set_prompt payload with an undocumented field that likely got silently
rejected). Confirmed schema:

  set_prompt          {"prompt": str}                  -- the edit instruction
  set_reference_image {"reference_image": FileRef}      -- separate command, not bundled
  reset                {} -- no args

No "start" command exists for X2 specifically -- generation begins once a
non-empty prompt is set AND source frames are arriving (confirmed in the
X2 overview docs; this differs from Helios, which does need "start").
"""

from __future__ import annotations

import asyncio
import logging
import os
import queue
import threading
from dataclasses import dataclass, field

import cv2
import numpy as np
from aiortc import VideoStreamTrack
from av import VideoFrame

from reactor_sdk import Reactor, ReactorStatus

# Same logger name main.py configures via logging_setup.setup_logging() --
# whatever handlers (console + file) main.py attached are inherited here,
# even though this runs on a background thread.
logger = logging.getLogger("hand_cricket")


# Attempt 1: bare "x2" -> 404 model not found.
# Attempt 2: "reactor/x2" (by analogy with LingBot World 2's documented
#   "reactor/lingbot-world-2") -> same 404.
# Attempt 3: "xmax/x2" -- per the user's own account/dashboard, not a guess.
MODEL_NAME = "xmax/x2"

# Confirmed against docs.reactor.inc/model-api-reference/x2/schema.
CMD_SET_REFERENCE_IMAGE = "set_reference_image"
CMD_SET_PROMPT = "set_prompt"
CMD_RESET = "reset"


# Two prompt strategies tried live, both logged in logs/:
#   1. Generic free-form English -> hand rendered, but wrong finger count.
#   2. Documented "Dimension Interaction" capability prefix (指定角色在场景中互动)
#      -> pipeline still worked (frames flowed, zero errors) but no hand
#      rendered at all -- a worse outcome, not a better one.
# Reverting to (1). Our reference images are flat vector icons on a
# transparent background, not photographic reference characters -- most
# likely outside what X2's insertion training expects, regardless of
# prompt wording. Treating "composited finger count isn't reliably
# accurate" as a known, documented limitation rather than continuing to
# spend credits on prompt variants with no clear reason to expect
# convergence. See README.

# EXPERIMENT (this copy only): rewritten per docs.reactor.inc's own
# object-insertion guidance, which we'd only skimmed before. Two changes
# grounded in that doc, not guesses:
#   1. Structure is Target + Change + Relationship + Boundary, kept short
#      -- the guide explicitly warns against keyword piles / stacked
#      clauses like our old version had.
#   2. New hypothesis the doc's own wording pointed at: "number" is
#      ambiguous in this scene because the player's hand is *also*
#      showing a number via fingers. The guide's own adapted example
#      for this exact situation says to explicitly preserve "their
#      number display" as a separate thing from the inserted badge --
#      previously we only said "preserve the hand," never disambiguated
#      the two numbers explicitly.

# EXPERIMENT round 2: live test of round 1 showed two distinct new
# problems (progress -- the badge is no longer confused with the
# player's hand):
#   1. Clipped outside the frame -- "floating in the corner" reads as
#      "at the edge." Made explicit that it must stay fully inside,
#      inset with margin.
#   2. Digit still wrong -- every attempt so far has relied on X2
#      *copying the glyph from the reference image*, which is a known-hard
#      problem for these models (arguably harder than copying a hand).
#      Untested until now: also spell the exact digit out in the prompt
#      TEXT itself (numeral + word), giving the model a second, purely
#      linguistic channel to get it right instead of only image-copying.
_NUMBER_WORDS = {0: "zero", 1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}


def build_composite_prompt(number: int) -> str:
    word = _NUMBER_WORDS[number]
    return (
        f"A teal circular badge containing the digit {number} ({word}) "
        "appears fully inside the frame, inset with visible margin from "
        "the top-right corner -- not touching or crossing any edge. "
        "Preserve the person's hand, fingers, and their number display."
    )


# Confirmed reproducible: cartoon-icon hand + plain prompt renders
# something live, but finger count is unreliable -- an inherent limit of
# asking the model to reproduce an exact anatomical detail. Sidestepping
# it entirely: swapped the reference from hand illustrations to keycap-
# style number icons (generate_reference_numbers.py). A numeral is either
# right or obviously wrong -- no "4 vs 5 fingers" ambiguity for the model
# to get subtly wrong. Same proven format (flat PNG, transparent bg).
REFERENCE_IMAGE_DIR = os.path.join(os.path.dirname(__file__), "assets", "computer_numbers")
NUMBERS = range(6)  # 0..5, matches the local game's range


class QueuedVideoTrack(VideoStreamTrack):
    """A live-updating video track: publishes whatever frame `feed()` was
    most recently given. This is how our real webcam feed becomes X2's
    source video -- main.py calls `feed()` once per captured frame."""

    def __init__(self) -> None:
        super().__init__()
        self._latest: np.ndarray | None = None
        self._lock = threading.Lock()

    def feed(self, frame_bgr: np.ndarray) -> None:
        with self._lock:
            self._latest = frame_bgr

    async def recv(self):
        pts, time_base = await self.next_timestamp()
        with self._lock:
            frame = self._latest
        if frame is None:
            frame = np.zeros((480, 640, 3), dtype="uint8")
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        video_frame = VideoFrame.from_ndarray(rgb, format="rgb24")
        video_frame.pts = pts
        video_frame.time_base = time_base
        return video_frame


@dataclass
class BridgeStatus:
    connected: bool = False
    ready: bool = False
    error: str | None = None
    capabilities: object | None = None
    uploaded: list[int] = field(default_factory=list)


class X2Bridge:
    """Runs the reactor_sdk session on its own asyncio loop in a background
    thread, so main.py's synchronous OpenCV loop can drive it with plain
    thread-safe method calls instead of becoming async itself."""

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._reactor: Reactor | None = None
        self._source_track = QueuedVideoTrack()
        self._out_frames: "queue.Queue[np.ndarray]" = queue.Queue(maxsize=1)
        self._reference_files: dict[int, object] = {}
        self.status = BridgeStatus()
        self._ready_event = threading.Event()

    # ---------------------------------------------------------------
    # Called from main.py's synchronous loop
    # ---------------------------------------------------------------

    def start(self) -> None:
        """The one method that results in a real network connection.
        Call this only when you intend to spend the connection."""
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def feed_frame(self, frame_bgr: np.ndarray) -> None:
        self._source_track.feed(frame_bgr)

    def get_latest_output_frame(self) -> np.ndarray | None:
        try:
            return self._out_frames.get_nowait()
        except queue.Empty:
            return None

    def wait_until_ready(self, timeout: float = 30.0) -> bool:
        return self._ready_event.wait(timeout=timeout)

    def send_computer_move(self, number: int) -> None:
        if self._loop is None or not self.status.ready:
            logger.warning("[x2] not ready yet, dropping this round's composite request")
            return
        asyncio.run_coroutine_threadsafe(self._send_computer_move(number), self._loop)

    def stop(self) -> None:
        if self._loop and self._reactor:
            fut = asyncio.run_coroutine_threadsafe(self._reactor.disconnect(), self._loop)
            try:
                fut.result(timeout=5)
            except Exception:  # noqa: BLE001 -- best-effort shutdown
                pass

    # ---------------------------------------------------------------
    # Runs inside the background asyncio thread
    # ---------------------------------------------------------------

    def _run_loop(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._main())

    async def _main(self) -> None:
        try:
            self._reactor = Reactor(model_name=MODEL_NAME, api_key=self._api_key)

            frame_counter = {"n": 0}

            @self._reactor.on_frame
            def _on_frame(frame: np.ndarray) -> None:
                frame_counter["n"] += 1
                if frame_counter["n"] == 1 or frame_counter["n"] % 60 == 0:
                    logger.info(
                        f"[x2] on_frame: received frame #{frame_counter['n']}, "
                        f"shape={frame.shape}, dtype={frame.dtype}"
                    )
                try:
                    self._out_frames.get_nowait()
                except queue.Empty:
                    pass
                self._out_frames.put_nowait(frame)

            logger.info(f"[x2] connecting (model_name={MODEL_NAME!r})...")
            await self._reactor.connect()
            self.status.connected = True
            logger.info(f"[x2] connected. status: {self._reactor.get_status()}")

            caps = self._reactor.get_capabilities()
            self.status.capabilities = caps
            logger.info("[x2] CAPABILITIES:")
            logger.info(caps)

            # connect() returning only means CONNECTING succeeded -- the
            # lifecycle is CONNECTING -> WAITING -> READY, and WAITING (GPU
            # allocation) can take a while. Confirmed by a real failure:
            # upload_file() rejected outright while status was still
            # "waiting". Poll for READY before touching tracks/uploads.
            logger.info(f"[x2] waiting for READY (currently {self._reactor.get_status()})...")
            wait_start = asyncio.get_event_loop().time()
            while self._reactor.get_status() != ReactorStatus.READY:
                if asyncio.get_event_loop().time() - wait_start > 60:
                    raise RuntimeError(
                        f"Timed out waiting for READY, stuck at {self._reactor.get_status()}"
                    )
                await asyncio.sleep(0.3)
            logger.info("[x2] status is READY")

            # Track name is "source" per a real get_capabilities() response,
            # not "source_video" as originally guessed.
            await self._reactor.publish_track("source", self._source_track)
            logger.info("[x2] published webcam as 'source'")

            # Real evidence: previous run sent composite commands successfully
            # with zero errors, but on_frame() fired 0 times -- nothing ever
            # came back. resume_track()'s own docstring says "start receiving
            # its frames", implying recv-only tracks aren't auto-subscribed.
            # "main_video" is the recvonly track name from get_capabilities().
            await self._reactor.resume_track("main_video")
            logger.info("[x2] resumed 'main_video' -- now subscribed to receive frames")

            for n in NUMBERS:
                path = os.path.join(REFERENCE_IMAGE_DIR, f"{n}.png")
                ref = await self._reactor.upload_file(path, name=f"hand_{n}", mime_type="image/png")
                self._reference_files[n] = ref
                self.status.uploaded.append(n)
                logger.info(f"[x2] uploaded reference hand {n}")

            self.status.ready = True
            self._ready_event.set()

            while self._reactor.get_status() != ReactorStatus.DISCONNECTED:
                await asyncio.sleep(0.5)

        except Exception as exc:  # noqa: BLE001 -- surface to the main thread, never swallow
            self.status.error = repr(exc)
            logger.exception("[x2] connection loop failed")
            self._ready_event.set()  # unblock wait_until_ready(); caller must check status.error

    async def _send_computer_move(self, number: int) -> None:
        ref = self._reference_files.get(number)
        if ref is None or self._reactor is None:
            return
        try:
            # reset first: without it, the previous ball's badge lingers --
            # set_reference_image/set_prompt only ever *add* to whatever's
            # already active, they don't implicitly clear it. "reset" is
            # documented as stopping generation and clearing the prompt,
            # reference image, and pointer, giving each ball a clean slate.
            await self._reactor.send_command(CMD_RESET, {})
            # Two separate commands per the confirmed schema -- set_prompt
            # only takes {"prompt": str}; bundling an extra field into it
            # (the previous version) is the likely reason nothing came back.
            await self._reactor.send_command(
                CMD_SET_REFERENCE_IMAGE, {"reference_image": ref}
            )
            prompt = build_composite_prompt(number)
            await self._reactor.send_command(CMD_SET_PROMPT, {"prompt": prompt})
            logger.info(f"[x2] sent reset + set_reference_image + set_prompt ({prompt!r}) for computer move {number}")
        except Exception:  # noqa: BLE001
            logger.exception("[x2] send_computer_move failed")
