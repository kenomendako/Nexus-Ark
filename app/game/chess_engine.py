
import chess
import json
from pathlib import Path
from uuid import uuid4

import constants
from file_lock_utils import _atomic_json_write, get_file_lock


class ChessGame:
    def __init__(self):
        self.board = chess.Board()
        self.revision = None
        self.room_name = None  # Current room for persistence
        # Track illegal move attempts so the persona can teach the user
        self.illegal_attempts = []  # List of {"from": "a1", "to": "a8", "reason": "..."}
        # Free move mode: allows any piece placement without rule validation
        self.free_move_mode = False

    def set_room(self, room_name: str, force_reload: bool = True):
        """Set the current room and load saved game state."""
        if not force_reload and self.room_name == room_name:
            return  # Already set to this room
        self.room_name = room_name
        self.load_state()
    
    def _get_state_path(self) -> Path:
        """Get the path to the chess state file for the current room."""
        if not self.room_name:
            return None
        return (Path(constants.ROOMS_DIR) / self.room_name / "chess_state.json").absolute()
    
    def save_state(self):
        """Save the current game state to the room's chess_state.json file."""
        state_path = self._get_state_path()
        if not state_path:
            return False
        
        try:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state = {
                "fen": self.board.fen(),
                "revision": uuid4().hex,
                "start_fen": self.board.root().fen(),
                "moves": [move.uci() for move in self.board.move_stack],
                "illegal_attempts": self.illegal_attempts[-5:] if self.illegal_attempts else []
            }
            with get_file_lock(str(state_path)):
                _atomic_json_write(str(state_path), state)
            self.revision = state["revision"]
            print(f"  - [Chess DEBUG] State saved successfully to: {state_path}")
            return True
        except Exception as e:
            print(f"  - [Chess ERROR] Failed to save state to {state_path}: {e}")
            return False
    
    def load_state(self):
        """Load game state from the room's chess_state.json file if it exists."""
        state_path = self._get_state_path()
        if not state_path or not state_path.exists():
            # No saved state - keep current board state (don't reset)
            # This preserves moves made before file was created
            print(f"  - [Chess] No saved state found, keeping current board")
            return False
        
        try:
            with open(state_path, 'r', encoding='utf-8') as f:
                state = json.load(f)
            
            board = chess.Board(state["fen"])
            if "start_fen" in state and isinstance(state.get("moves"), list):
                try:
                    history = chess.Board(state["start_fen"])
                    for move in state["moves"]:
                        history.push_uci(move)
                    if history.fen() == board.fen():
                        board = history
                except (TypeError, ValueError):
                    # 棋譜の故障時にも、従来形式と同じ盤面は復元できる。
                    pass
            self.board = board
            self.revision = state.get("revision")
            self.illegal_attempts = state.get("illegal_attempts", [])
            return True
        except Exception as e:
            print(f"  - [Chess] Failed to load state: {e}")
            self.board.reset()
            self.revision = None
            self.illegal_attempts = []
            return False

    def make_move(self, move_str: str, *, save: bool = True):
        """
        Attempts to make a move on the board.
        Accepts moves in SAN (Standard Algebraic Notation) or UCI (Universal Chess Interface) format.
        Examples: "e4", "Nf3", "e2e4".
        Returns True if successful, raises ValueError if illegal or invalid.
        """
        try:
            # Try to parse as SAN first (e.g., "e4", "Nf3")
            move = self.board.parse_san(move_str)
        except ValueError:
            try:
                # Try to parse as UCI (e.g., "e2e4")
                move = chess.Move.from_uci(move_str)
            except ValueError:
                raise ValueError(f"Invalid move format: {move_str}")

        if move in self.board.legal_moves:
            self.board.push(move)
            if save:
                self.save_state()
            return True
        else:
            raise ValueError(f"Illegal move: {move_str}")

    def record_illegal_attempt(self, from_sq: str, to_sq: str, reason: str):
        """Record an illegal move attempt for the persona to see."""
        self.illegal_attempts.append({
            "from": from_sq,
            "to": to_sq,
            "reason": reason
        })
        # Keep only the last 5 attempts to avoid clutter
        if len(self.illegal_attempts) > 5:
            self.illegal_attempts = self.illegal_attempts[-5:]
        # Save state with illegal attempts
        self.save_state()
    
    def get_illegal_attempts(self) -> list:
        """Get the list of recent illegal move attempts."""
        return self.illegal_attempts
    
    def clear_illegal_attempts(self):
        """Clear the illegal attempts history."""
        self.illegal_attempts = []
        self.save_state()

    def get_fen(self) -> str:
        """Returns the current board state in FEN format."""
        return self.board.fen()
    
    def set_position(self, fen: str):
        """Set the board position from a FEN string."""
        self.board.set_fen(fen)
        self.save_state()

    def get_legal_moves(self) -> list[str]:
        """Returns a list of all legal moves in SAN format."""
        return [self.board.san(move) for move in self.board.legal_moves]

    def is_game_over(self) -> bool:
        return self.board.is_game_over()

    def get_outcome(self) -> str:
        if not self.is_game_over():
            return "Game in progress"
        outcome = self.board.outcome()
        if outcome:
            return f"Game Over: {outcome.result()} ({outcome.termination.name})"
        return "Game Over"

    def reset_board(self, *, save: bool = True):
        """Resets the board to the starting position."""
        self.board.reset()
        self.illegal_attempts = []
        if save:
            self.save_state()

    # --- Free move mode methods ---
    def set_free_move_mode(self, enabled: bool):
        """Enable or disable free move mode."""
        self.free_move_mode = enabled
        print(f"  - [Chess] Free move mode: {'enabled' if enabled else 'disabled'}")
    
    def is_free_move_mode(self) -> bool:
        """Check if free move mode is enabled."""
        return self.free_move_mode
    
    def set_position_free(self, fen: str) -> bool:
        """
        Set board position from FEN without validation.
        Used in free move mode to allow any piece placement from UI.
        Returns True if successful, False if FEN is invalid.
        """
        try:
            print(f"  - [Chess DEBUG] Setting position: {fen}")
            # chess.Board.set_fen will raise ValueError for completely invalid FEN
            self.board.set_fen(fen)
            self.save_state()
            print(f"  - [Chess DEBUG] Position set and saved.")
            return True
        except ValueError as e:
            print(f"  - [Chess DEBUG] Invalid FEN: {e}")
            return False
    
    def reset_turn_to_white(self):
        """Reset turn to white. Useful in free move mode after correcting moves."""
        fen = self.board.fen()
        parts = fen.split(' ')
        if len(parts) >= 2:
            parts[1] = 'w'  # Set turn to white
            new_fen = ' '.join(parts)
            try:
                self.board.set_fen(new_fen)
                self.save_state()
                print(f"  - [Chess] Turn reset to white")
                return True
            except ValueError:
                return False
        return False
    
    def toggle_turn(self):
        """Toggle whose turn it is. Useful in free move mode."""
        fen = self.board.fen()
        parts = fen.split(' ')
        if len(parts) >= 2:
            parts[1] = 'b' if parts[1] == 'w' else 'w'
            new_fen = ' '.join(parts)
            try:
                self.board.set_fen(new_fen)
                self.save_state()
                turn = "黒" if parts[1] == 'b' else "白"
                print(f"  - [Chess] Turn set to {turn}")
                return parts[1]  # Return 'w' or 'b'
            except ValueError:
                return None
        return None

# Singleton instance for simple state management in this demo context
# In a multi-user environment, this would need to be session-scoped.
game_instance = ChessGame()


