"""Hand Cricket vs the Machine -- core loop.

Show a number 0-5 with one hand. Hold it steady for ~0.6s to lock the
ball in (prevents every jittery frame from being read as a throw).
Computer's move is random; scoring follows real hand-cricket rules.

Run (Tier 0, fully local, no network ever touched):
    source .venv/bin/activate
    python main.py

Run WITH X2 live compositing (this is the one command that opens a real
connection and spends credits -- nothing else in this codebase does):
    python main.py --x2
"""

import argparse
import os
import time

import cv2

from game import HandCricketGame
from hand_tracking import HandTracker
from logging_setup import setup_logging
from overlay import draw_hud

HOLD_SECONDS = 0.6

# Was briefly 12.0 to test whether generation quality improves the
# longer it runs past reset -- it doesn't reliably, per live testing.
# Reverted to a reasonable pacing value now that accuracy is accepted
# as a known limitation rather than something to keep waiting out.
X2_RENDER_WAIT_SECONDS = 3.0


def main() -> None:
    logger, log_path = setup_logging()
    logger.info(f"logging to {log_path}")

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--x2", action="store_true",
        help="Enable live X2 compositing. Opens a real connection -- costs credits.",
    )
    args = parser.parse_args()

    bridge = None
    if args.x2:
        from dotenv import load_dotenv
        load_dotenv()
        api_key = os.environ.get("REACTOR_API_KEY")
        if not api_key:
            raise SystemExit(
                "--x2 was passed but REACTOR_API_KEY is not set. "
                "Put it in .env (see .env.example) and try again."
            )
        from reactor_client import X2Bridge
        logger.info("[x2] starting connection -- this is the moment credits get spent.")
        bridge = X2Bridge(api_key=api_key)
        bridge.start()
        if not bridge.wait_until_ready(timeout=30.0):
            logger.warning("[x2] not ready after 30s, continuing in local-only mode")
        elif bridge.status.error:
            logger.warning(f"[x2] connection failed ({bridge.status.error}), continuing in local-only mode")

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        raise SystemExit(
            "Could not open the webcam. On macOS, grant camera access to your "
            "terminal app in System Settings > Privacy & Security > Camera."
        )

    tracker = HandTracker()
    game = HandCricketGame()

    hold_count: int | None = None
    hold_started: float | None = None
    awaiting_release = False  # must drop your hand before the next ball can lock in
    x2_cooldown_until = 0.0  # monotonic time; blocks new balls while X2 is still rendering
    frame_n = 0
    last_logged_count = "unset"
    last_x2_frame = [None]  # single-element box so the try/finally scope can see updates

    logger.info("Hand Cricket vs the Machine -- show 0-5 fingers, hold steady to throw.")
    logger.debug("logging every 20 frames and on every count change")

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                logger.debug(f"frame {frame_n}: cap.read() returned ok=False -- camera stopped delivering frames")
                break
            frame = cv2.flip(frame, 1)  # mirror, feels natural

            if bridge is not None:
                bridge.feed_frame(frame)

            reading = tracker.read(frame)
            live_count = reading.count
            hold_progress = 0.0
            frame_n += 1

            if live_count != last_logged_count or frame_n % 20 == 0:
                logger.debug(f"frame {frame_n}: live_count={live_count} hold_count={hold_count}")
                last_logged_count = live_count

            if live_count is None:
                awaiting_release = False  # hand dropped -- next steady hold is allowed to score

            x2_rendering = bridge is not None and time.monotonic() < x2_cooldown_until

            if (
                not game.state.is_over
                and live_count is not None
                and not awaiting_release
                and not x2_rendering
            ):
                if live_count == hold_count:
                    elapsed = time.monotonic() - hold_started
                    hold_progress = min(1.0, elapsed / HOLD_SECONDS)
                    if elapsed >= HOLD_SECONDS:
                        logger.debug(f"frame {frame_n}: BALL LOCKED IN at count={live_count}")
                        state = game.play_ball(live_count)
                        if bridge is not None:
                            bridge.send_computer_move(state.last_computer_move)
                            x2_cooldown_until = time.monotonic() + X2_RENDER_WAIT_SECONDS
                        hold_count = None
                        hold_started = None
                        awaiting_release = True  # don't re-score until the hand is dropped
                else:
                    hold_count = live_count
                    hold_started = time.monotonic()
            elif live_count is None:
                hold_count = None
                hold_started = None

            display_frame = frame
            if bridge is not None:
                x2_frame = bridge.get_latest_output_frame()
                if x2_frame is not None:
                    # on_frame delivers RGB per the SDK docs; our pipeline is BGR throughout.
                    x2_bgr = cv2.cvtColor(x2_frame, cv2.COLOR_RGB2BGR)
                    if x2_bgr.shape[:2] != frame.shape[:2]:
                        x2_bgr = cv2.resize(x2_bgr, (frame.shape[1], frame.shape[0]))
                    last_x2_frame[0] = x2_bgr
                display_frame = last_x2_frame[0] if last_x2_frame[0] is not None else frame
                if last_x2_frame[0] is None:
                    cv2.putText(
                        display_frame, "[x2] waiting for first composited frame...",
                        (18, display_frame.shape[0] - 50),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (170, 190, 110), 1, cv2.LINE_AA,
                    )
                elif x2_rendering:
                    seconds_left = max(0.0, x2_cooldown_until - time.monotonic())
                    cv2.putText(
                        display_frame, f"[x2] rendering computer's move... {seconds_left:.1f}s",
                        (18, display_frame.shape[0] - 50),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (217, 119, 63), 2, cv2.LINE_AA,
                    )

            draw_hud(display_frame, game.state, live_count, hold_progress)
            cv2.imshow("Hand Cricket vs the Machine", display_frame)

            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == ord("r"):
                game.reset()
                hold_count = None
                hold_started = None
    finally:
        tracker.close()
        cap.release()
        cv2.destroyAllWindows()
        if bridge is not None:
            logger.info("[x2] disconnecting...")
            bridge.stop()


if __name__ == "__main__":
    main()
