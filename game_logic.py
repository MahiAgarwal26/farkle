import random
from collections import Counter
from typing import List, Dict, Any

from farkle_engine import (
    valid_lock_multisets,
    all_dice_scoring,
    score_categories,
    classify_categories,
    decide_ev
)


# ---------------- Game & Player classes ----------------
class Player:
    def __init__(self, name: str, ptype: str = "human"):
        self.name = name
        self.type = ptype  # "human" or "ai"
        self.score = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"name": self.name, "type": self.type, "score": self.score}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]):
        p = cls(d["name"], d.get("type", "human"))
        p.score = d.get("score", 0)
        return p


class Game:
    def __init__(self):
        self.players: List[Player] = []
        self.current_index: int = 0

        # turn-scoped
        self.locked: List[int] = []     # locked dice for this turn
        self.last_roll: List[int] = []  # dice values from last roll (available to lock)
        self.roll_num: int = 0          # counts how many times rolled this turn (0..3)
        self.turn_score: int = 0        # accumulated only by all-dice-scoring and added on bank/roll3
        self.auto_ai: bool = False
        self.awaiting_ack: bool = False  # waiting for user to ack farkle

    # ---------- serialization ----------
    def to_dict(self) -> Dict[str, Any]:
        return {
            "players": [p.to_dict() for p in self.players],
            "current_index": self.current_index,
            "locked": list(self.locked),
            "last_roll": list(self.last_roll),
            "roll_num": self.roll_num,
            "turn_score": self.turn_score,
            "auto_ai": self.auto_ai,
            "awaiting_ack": self.awaiting_ack
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]):
        g = cls()
        g.players = [Player.from_dict(p) for p in d.get("players", [])]
        g.current_index = d.get("current_index", 0)
        g.locked = list(d.get("locked", []))
        g.last_roll = list(d.get("last_roll", []))
        g.roll_num = int(d.get("roll_num", 0))
        g.turn_score = int(d.get("turn_score", 0))
        g.auto_ai = bool(d.get("auto_ai", False))
        g.awaiting_ack = bool(d.get("awaiting_ack", False))
        return g

    # ---------- helpers ----------
    @property
    def current_player(self) -> Player:
        return self.players[self.current_index]

    def add_player(self, name: str, ptype: str = "human"):
        self.players.append(Player(name, ptype))

    def start(self):
        # reset turn-scoped and ensure auto_ai for first player
        self.current_index = 0
        self.locked = []
        self.last_roll = []
        self.roll_num = 0
        self.turn_score = 0
        self.awaiting_ack = False
        self.auto_ai = (len(self.players) > 0 and self.players[0].type == "ai")

    def advance_turn(self):
        # clear turn state and move to next player
        self.locked = []
        self.last_roll = []
        self.roll_num = 0
        self.turn_score = 0
        self.awaiting_ack = False
        self.current_index = (self.current_index + 1) % max(1, len(self.players))
        self.auto_ai = (self.current_player.type == "ai")

    # ---------- primary game actions ----------
    def roll(self) -> Dict[str, Any]:
        """
        Perform roll of remaining dice.
        Returns a JSON-serializable dict matching earlier API shape.
        """
        if not self.players:
            return {"ok": False, "error": "No players defined."}

        if self.awaiting_ack:
            return {"ok": False, "error": "Acknowledge previous event first."}

        remaining = 6 - len(self.locked)
        # roll remaining dice
        self.last_roll = [random.randint(1, 6) for _ in range(remaining)]
        self.roll_num += 1
        self.auto_ai = False  # clear auto flag while handling

        # 1) All dice scoring? (hot-dice) — check this first per requested behavior
        if all_dice_scoring(self.locked + self.last_roll):
            full = self.locked + self.last_roll
            add = score_categories(classify_categories(full))
            self.turn_score += add
            # reset dice for fresh 6 dice, keep same player's turn
            self.locked = []
            self.last_roll = []
            self.roll_num = 0
            self.auto_ai = (self.current_player.type == "ai")
            return {
                "ok": True,
                "roll": list(self.last_roll),  # empty (fresh dice)
                "all_scoring": True,
                "added": add,
                "turn_score": self.turn_score,
                "message": f"✨ All dice scored! +{add} to turn (turn_score now {self.turn_score}). Fresh 6 dice.",
                "auto_ai": self.auto_ai
            }

        # 2) Farkle check: if no valid lock from last_roll + locked
        valid = valid_lock_multisets(self.locked, self.last_roll)
        if not valid:
            # per your custom rule: keep accumulated turn_score (from previous all-dice events)
            # but current locked/rolled points are lost
            self.awaiting_ack = True
            return {
                "ok": True,
                "roll": list(self.last_roll),
                "farkle": True,
                "message": f"💥 Farkle! {self.current_player.name} rolled {self.last_roll}",
                "turn_score": self.turn_score
            }

        # 3) roll #3 => auto-bank
        if self.roll_num >= 3:
            # compute points from locked + current roll, add to turn_score, then bank entire turn_score
            full = self.locked + self.last_roll
            add = score_categories(classify_categories(full))
            self.turn_score += add
            total_added = self.turn_score
            # finalize to player's total and advance
            self.current_player.score += total_added
            # prepare response, then advance turn
            resp = {
                "ok": True,
                "roll": list(self.last_roll),
                "banked": True,
                "bank_score": total_added,
                "message": f"📥 Auto-bank on roll 3 (+{add}). Total added this turn: {total_added}."
            }
            # advance turn state
            self.advance_turn()
            return resp

        # 4) normal non-terminal roll -> if AI, decide immediate lock and return ai_lock for frontend anim
        resp = {"ok": True, "roll": list(self.last_roll), "valid": valid, "message": "Select dice to lock."}

        if self.current_player.type == "ai":
            # ask decide_ev for a recommendation to lock (returns list)
            try:
                ai_choice = decide_ev(list(self.locked), list(self.last_roll), self.roll_num, is_real_roll=False)
            except Exception:
                ai_choice = decide_ev(tuple(self.locked), tuple(self.last_roll), self.roll_num, is_real_roll=False)
            ai_list = list(ai_choice) if ai_choice else []
            # validate AI suggestion server-side; if invalid, return valid options instead
            if ai_list and tuple(sorted(ai_list)) not in [tuple(v) for v in valid]:
                # invalid suggestion; don't lock
                resp.update({"ai_lock": [], "valid": valid, "message": "AI suggestion invalid (fallback)."})
            else:
                # apply AI lock immediately: move dice from last_roll to locked
                if ai_list:
                    lr = list(self.last_roll)
                    for v in ai_list:
                        if v in lr:
                            lr.remove(v)
                            self.locked.append(v)
                    self.last_roll = lr
                # If AI locked all dice, treat it as banking and return bank response
                if len(self.locked) == 6:
                    return self.bank()
                # otherwise return AI lock suggestion for frontend animation
                self.auto_ai = True  # let frontend know to continue AI
                resp.update({"ai_lock": ai_list, "locked": list(self.locked), "auto_ai": True, "message": f"{self.current_player.name} locked {ai_list}"})
        return resp

    def bank(self) -> Dict[str, Any]:
        """
        Human bank action: compute score for locked+rolled, add to turn_score, then add turn_score to player's total and advance turn.
        """
        # If we're awaiting an ack for a farkle, banking is not allowed
        if self.awaiting_ack:
            return {"ok": False, "error": "Cannot bank after a farkle — acknowledge first."}

        # compute locked + rolled score
        full = list(self.locked) + list(self.last_roll)
        add = score_categories(classify_categories(full))
        self.turn_score += add
        total_added = self.turn_score
        # commit to player total
        player_name = self.current_player.name
        self.current_player.score += total_added
        # advance
        self.advance_turn()
        return {"ok": True, "banked": True, "bank_score": total_added, "message": f"{player_name} banked {total_added}."}

    def lock_dice(self, chosen: List[int]) -> Dict[str, Any]:
        """
        Called by human players to lock dice from last_roll.
        chosen: list of face values (multiset) selected from last_roll.
        """

        if self.awaiting_ack:
            return {"ok": False, "error": "Cannot lock dice while awaiting farkle acknowledgement."}
        
        if not chosen:
            return {"ok": False, "error": "No dice chosen."}
        # Validate chosen is allowed by valid_lock_multisets
        valid_options = valid_lock_multisets(self.locked, self.last_roll)
        valid_sorted = [tuple(sorted(v)) for v in valid_options]
        if tuple(sorted(chosen)) not in valid_sorted:
            return {"ok": False, "error": "Invalid lock", "valid": valid_options}

        lr = list(self.last_roll)
        for v in chosen:
            if v in lr:
                lr.remove(v)
                self.locked.append(v)
        self.last_roll = lr

        if len(self.locked) == 6:
            # locking all dice is treated as banking; return the bank response
            return self.bank()
            
        # otherwise just acknowledge
        return {"ok": True, "locked": list(self.locked), "message": "Locked."}

    def ack_farkle(self) -> Dict[str, Any]:
        """
        Called by UI after showing the farkle roll. Per your custom rule: on farkle the player keeps accumulated turn_score from prior all-dice events.
        This endpoint finalizes the farkle (advance to next player) and returns saved turn_score that was kept.
        """
        kept = self.turn_score
        # commit kept turn_score to player's total (you said earlier that on farkle they still get the accumulated all-dice scoring)
        player_name = self.current_player.name
        if kept:
            self.current_player.score += kept
        # advance to next player
        self.advance_turn()
        return {"ok": True, "added": kept, "message": f"{player_name} ended turn after farkle. Saved {kept}."}

    def state(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "players": [p.to_dict() for p in self.players],
            "current_index": self.current_index,
            "current_player": self.current_player.name if self.players else "",
            "locked": list(self.locked),
            "last_roll": list(self.last_roll),
            "roll_num": self.roll_num,
            "turn_score": self.turn_score,
            "auto_ai": self.auto_ai,
            "awaiting_ack": self.awaiting_ack,
            "message": ""
        }
