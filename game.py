"""Hand cricket rules: deterministic, no model involved.

One player bats, one bowls. Matching numbers = wicket. Otherwise the
batting number is added as runs. This MVP plays a single innings of
you-bat-only against the computer bowling, for six balls, then reports
the result -- simplest complete version of the real game.
"""

import random
from dataclasses import dataclass, field


BALLS_PER_INNINGS = 6


@dataclass
class GameState:
    balls_bowled: int = 0
    runs: int = 0
    is_out: bool = False
    last_player_move: int | None = None
    last_computer_move: int | None = None
    history: list[tuple[int, int, str]] = field(default_factory=list)

    @property
    def is_over(self) -> bool:
        return self.is_out or self.balls_bowled >= BALLS_PER_INNINGS


class HandCricketGame:
    def __init__(self) -> None:
        self.state = GameState()

    def reset(self) -> None:
        self.state = GameState()

    def play_ball(self, player_move: int) -> GameState:
        """Resolve one ball given the player's (already-read) hand count."""
        if self.state.is_over:
            return self.state

        computer_move = random.randint(0, 5)
        self.state.last_player_move = player_move
        self.state.last_computer_move = computer_move
        self.state.balls_bowled += 1

        if player_move == computer_move:
            self.state.is_out = True
            outcome = "OUT"
        else:
            self.state.runs += player_move
            outcome = f"+{player_move}"

        self.state.history.append((player_move, computer_move, outcome))
        return self.state
