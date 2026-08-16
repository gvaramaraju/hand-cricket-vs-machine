"""Draws game state onto the live frame. Pure OpenCV -- no model involved.

This is the guaranteed-to-work visual layer: score, last-ball outcome,
and a hold-steady countdown so a "ball" only resolves once you've shown
a stable count, not on every jittery frame.

Deliberately does NOT composite the computer's move onto the frame --
that's left entirely to X2, by design. See README for the accuracy
tradeoff that decision implies.
"""

import cv2

from game import GameState

FONT = cv2.FONT_HERSHEY_SIMPLEX
INK = (235, 240, 230)      # light text, BGR
ACCENT = (170, 190, 110)   # muted moss-green, BGR
EMBER = (60, 110, 210)     # warm ember for OUT, BGR


def draw_hud(frame, state: GameState, live_count: int | None, hold_progress: float):
    h, w = frame.shape[:2]

    # Score bar
    cv2.rectangle(frame, (0, 0), (w, 64), (30, 34, 26), -1)
    cv2.putText(frame, f"RUNS {state.runs}", (18, 42), FONT, 1.0, INK, 2, cv2.LINE_AA)
    balls_left = max(0, 6 - state.balls_bowled)
    cv2.putText(
        frame, f"BALL {min(state.balls_bowled + 1, 6)}/6", (220, 42),
        FONT, 0.8, ACCENT, 2, cv2.LINE_AA,
    )

    # Live reading + hold-to-confirm ring
    if live_count is not None and not state.is_over:
        cx, cy, r = w - 70, 40, 26
        cv2.putText(
            frame, str(live_count), (w - 120, 50), FONT, 1.1, INK, 2, cv2.LINE_AA,
        )
        cv2.ellipse(
            frame, (cx, cy), (r, r), -90, 0, 360 * hold_progress, ACCENT, 4,
        )

    # Last ball result
    if state.last_player_move is not None:
        you, comp, outcome = state.history[-1]
        color = EMBER if outcome == "OUT" else ACCENT
        cv2.putText(
            frame,
            f"you {you}  vs  computer {comp}  ->  {outcome}",
            (18, h - 24), FONT, 0.75, color, 2, cv2.LINE_AA,
        )

    # Game over banner
    if state.is_over:
        msg = f"OUT! Final score: {state.runs}" if state.is_out else f"Innings over. Final score: {state.runs}"
        (tw, th), _ = cv2.getTextSize(msg, FONT, 1.1, 3)
        cv2.rectangle(frame, (0, h // 2 - 40), (w, h // 2 + 20), (20, 22, 18), -1)
        cv2.putText(
            frame, msg, (max(10, (w - tw) // 2), h // 2 + 2),
            FONT, 1.1, EMBER if state.is_out else ACCENT, 3, cv2.LINE_AA,
        )
        cv2.putText(
            frame, "press R to play again, Q to quit", (max(10, (w - 320) // 2), h // 2 + 40),
            FONT, 0.6, INK, 1, cv2.LINE_AA,
        )

    return frame
