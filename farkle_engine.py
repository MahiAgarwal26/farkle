# farkle_engine.py
import csv
import itertools
from collections import Counter
import pandas as pd
import ast

categories = {
    "6 of a kind": 3000,
    "two triplets": 2500,
    "straight 1-6": 1500,
    "4 + pair": 1500,
    "three pairs": 1500,

    "5 of a kind": 2000,
    "4 of a kind": 1000,
    "3 of a kind:1": 300,
    "3 of a kind:2": 200,
    "3 of a kind:3": 300,
    "3 of a kind:4": 400,
    "3 of a kind:5": 500,
    "3 of a kind:6": 600,
    "one": 100,
    "five": 50
}

def score_categories(cat_list):
    score = 0
    for cat in cat_list:
        score += categories.get(cat, 0)
    return score

def classify_categories(roll):
    counts = Counter(roll)
    found = []
    # Straight
    if sorted(counts.values()) == [1,1,1,1,1,1]:
        found.append("straight 1-6")
        return found
    # Three pairs
    if list(counts.values()).count(2) == 3:
        found.append("three pairs")
        return found
    # Two triplets
    if list(counts.values()).count(3) == 2:
        found.append("two triplets")
        return found
    # 4 + pair
    if 4 in counts.values() and 2 in counts.values():
        found.append("4 + pair")
        return found
    # 6 of a kind
    if 6 in counts.values():
        found.append("6 of a kind")
        return found
    # 5, 4 of a kind
    for n, cat in [(5, "5 of a kind"), (4, "4 of a kind")]:
        for v in range(1, 7):
            if counts[v] == n:
                found.append(cat)
                # For 5/4 of a kind, check for extra 1s or 5s (not the main value)
                for rem in range(1, 7):
                    if rem != v and (rem == 1 or rem == 5) and counts[rem] > 0:
                        found.extend(["one"] * counts[1] if rem == 1 else ["five"] * counts[5])
                return found
    # 3 of a kind (count 3 as triplet, rest as singles if 1/5)
    for v in range(1, 7):
        if counts[v] == 3:
            found.append(f"3 of a kind:{v}")
            # For 1s and 5s, check for singles left
            for rem in range(1, 7):
                if rem != v and (rem == 1 or rem == 5) and counts[rem] > 0:
                    found.extend(["one"] * counts[1] if rem == 1 else ["five"] * counts[5])
            return found
    # Single 1s and 5s (not part of triplets or above)
    if counts[1] > 0:
        found.extend(["one"] * counts[1])
    if counts[5] > 0:
        found.extend(["five"] * counts[5])
    if not found:
        found.append("no score")

    return found

# create, fill and load scores.csv
with open("scores.csv", "w", newline="") as csvfile:
    writer = csv.writer(csvfile)
    writer.writerow(["roll", "categories", "score"])
    for roll in itertools.product(range(1, 7), repeat=6):
        cat_list = classify_categories(roll)
        score = score_categories(cat_list)
        writer.writerow([str(roll), ", ".join(cat_list), score])

def load_score_table(path="scores.csv"):
    df = pd.read_csv(path)

    # parse roll strings like "(1, 1, 1, 1, 1, 6)"
    def parse_roll(s):
        return tuple(ast.literal_eval(s))

    df["roll_key"] = df["roll"].apply(parse_roll)
    score_map = dict(zip(df["roll_key"], df["score"]))
    return score_map

score_map = load_score_table("scores.csv")

def all_dice_scoring(roll):
    counts = Counter(roll)

    # Case: straight 1-6
    if sorted(roll) == [1,2,3,4,5,6]:
        return True

    # Case: three pairs
    if len(counts) == 3 and all(v == 2 for v in counts.values()):
        return True

    # Case: 4+2 (new rule → always scoring)
    if len(counts) == 2 and sorted(counts.values()) == [2,4]:
        return True

    # General case: every die must be part of scoring
    for face, v in counts.items():
        if face in (1,5):
            continue  # single 1/5 is scoring
        if v < 3:      # other faces need at least triplet
            return False
    return True

def valid_lock_multisets(locked, rolled):
    locked = list(locked)
    rolled = list(rolled)
    assert(len(locked) + len(rolled) == 6)
    kept_sets = set()

    locked_counts = Counter(locked)

    # generate all non-empty multiset subsets of the rolled dice
    faces = sorted(set(rolled))
    ranges = [range(0, rolled.count(f) + 1) for f in faces]

    for choice in itertools.product(*ranges):
        if sum(choice) == 0:
            continue  # must lock something

        kept = []
        kept_counts = {}
        for f, k in zip(faces, choice):
            if k > 0:
                kept.extend([f] * k)
                kept_counts[f] = k

        valid = False

        # rule 1: contains a 1 or a 5
        if 1 in kept or 5 in kept:
            valid = True

        # rule 2: contributes toward forming a triplet+
        if any(locked_counts.get(f, 0) + kept_counts[f] >= 3 for f in kept_counts):
            valid = True

        # rule 3: combined locked+kept dice form a full scoring combo
        if all_dice_scoring(locked + kept):
            valid = True

        if valid:
            kept_sets.add(tuple(sorted(kept)))

    return sorted(kept_sets)

from functools import lru_cache
from collections import Counter
import itertools

# Penalty factor for accounting for farkle risk when comparing candidate locks.
# Penalized_EV = EV - FARKLE_ALPHA * P_zero * bank_now
FARKLE_ALPHA = 1.0

# ---------- CORE OPTIMIZED EV FUNCTIONS ----------
@lru_cache(maxsize=None)
def before3roll_cached(locked_tuple):
    """Final roll: compute EV given locked dice."""
    locked_dice = list(locked_tuple)
    cats = classify_categories(locked_dice)
    bank_score = score_categories(cats)

    remaining_dice_num = 6 - len(locked_dice)
    if remaining_dice_num == 0:
        return {bank_score: 1.0}, bank_score

    total_comb = 6 ** remaining_dice_num
    score_counts = Counter()

    for new in itertools.product(range(1, 7), repeat=remaining_dice_num):
        final = locked_tuple + new
        score = score_map[final]
        total_score = score if score > bank_score else 0
        score_counts[total_score] += 1

    score_probs = {s: c / total_comb for s, c in score_counts.items()}
    EV = sum(s * p for s, p in score_probs.items())
    return score_probs, EV

def before3roll(locked_dice):
    return before3roll_cached(tuple(sorted(locked_dice)))

@lru_cache(maxsize=None)
def after2roll_cached(locked_tuple, rolled_tuple):
    """Second roll: decide best locking option."""
    locked_dice = list(locked_tuple)
    rolled_dice = list(rolled_tuple)

    subsets = valid_lock_multisets(locked_dice, rolled_dice)
    bank_score = 0
    if subsets:
      bank_score = score_map[locked_tuple + rolled_tuple]

    maxEV = 0
    to_lock2round = None
    best_dist = None
    best_penalized = -float('inf')
    bank_now = score_map.get(tuple(sorted(rolled_dice)), 0)

    for subset in subsets:
        full_set = locked_tuple + tuple(subset)
        dist, EV = before3roll_cached(full_set)
        p_zero = dist.get(0, 0) if dist else 0
        penalized = EV - FARKLE_ALPHA * p_zero * bank_now
        if penalized > best_penalized:
            best_penalized = penalized
            maxEV = EV
            to_lock2round = subset
            best_dist = dist

    return best_dist, best_penalized, to_lock2round

def after2roll(locked_dice, rolled_dice, verbose=False, is_real_roll=False):
    dist, EV, lock = after2roll_cached(tuple(sorted(locked_dice)),
                                       tuple(sorted(rolled_dice)))
    if is_real_roll:
        print(f"[AI @ Roll 2] → Lock {lock}, EV = {EV:.2f}")
    return dist, EV, lock

@lru_cache(maxsize=None)
def before2roll_cached(locked_tuple):
    """Compute expected value after first lock."""
    locked_dice = list(locked_tuple)
    remaining_dice_num = 6 - len(locked_dice)
    total_comb = 6 ** remaining_dice_num
    combined_counts = Counter()

    cats = classify_categories(locked_dice)
    current_score = score_categories(cats)

    for new in itertools.product(range(1, 7), repeat=remaining_dice_num):
        rolled_tuple = tuple(sorted(new))
        dist, EV, _ = after2roll_cached(locked_tuple, rolled_tuple)
        if not dist:
            combined_counts[0] += 1 / total_comb
            continue
        for score, p in dist.items():
            combined_counts[0 if score <= current_score else score] += p / total_comb

    overall_EV = sum(score * prob for score, prob in combined_counts.items())
    return dict(sorted(combined_counts.items(), key=lambda x: -x[1])), overall_EV

def before2roll(locked_dice, verbose=False):
    dist, EV = before2roll_cached(tuple(sorted(locked_dice)))
    if verbose:
        print(f"EV on rolling {locked_dice}: {EV:.2f}")
    return dist, EV

@lru_cache(maxsize=None)
def after1roll_cached(rolled_tuple):
    """First roll: pick best starting lock."""
    rolled_dice = list(rolled_tuple)
    valid_locking_options = valid_lock_multisets([], rolled_dice)

    # bank_score = 0
    # if valid_locking_options:
    #     bank_score = score_map[rolled_tuple]
    maxEV = 0
    to_lock1round = None
    best_dist = None
    best_penalized = -float('inf')
    bank_now = score_map.get(tuple(sorted(rolled_dice)), 0)

    for locks in valid_locking_options:
        dist, EV = before2roll_cached(tuple(sorted(locks)))
        p_zero = dist.get(0, 0) if dist else 0
        penalized = EV - FARKLE_ALPHA * p_zero * bank_now
        if penalized > best_penalized:
            best_penalized = penalized
            maxEV = EV
            to_lock1round = locks
            best_dist = dist

    # if maxEV - bank_score<200:
    #   return {}, bank_score, rolled_dice

    return best_dist, best_penalized, to_lock1round

def after1roll(rolled_dice, verbose=False, is_real_roll=False):
    dist, EV, lock = after1roll_cached(tuple(sorted(rolled_dice)))
    if is_real_roll:
        bank_score = score_map[tuple(sorted(rolled_dice))]
        print(f"[AI @ Roll 1] → Lock {lock}, EV = {EV:.2f}, Bank if stop now = {bank_score}")
    return dist, EV, lock

# ---------- UNIFIED DECISION FUNCTION ----------
def decide_ev(locked_dice, rolled_dice, roll_num, verbose=False, is_real_roll=False):
    """
    Unified AI decision point for gameplay.
    Returns (distribution, EV, dice_to_lock).
    Prints concise info only when is_real_roll=True.
    """
    locked_dice = list(locked_dice)
    rolled_dice = list(rolled_dice)

    if roll_num == 2:
        dist, penalized, lock = after2roll(locked_dice, rolled_dice, verbose=verbose, is_real_roll=is_real_roll)
        # compute bank_now and farkle probability for the chosen lock
        bank_now = score_map.get(tuple(sorted(locked_dice + rolled_dice)), 0)
        # p_zero = dist.get(0, 0) if dist else 0
        # penalized = ev - FARKLE_ALPHA * p_zero * bank_now
        # if banking (locking all dice) is better than continuing under penalized EV, return rolled to signal bank
        if bank_now >= penalized:
            return list(rolled_dice)
        return list(lock)

    elif roll_num == 1:
        dist, penalized, lock = after1roll(rolled_dice, verbose=verbose, is_real_roll=is_real_roll)
        bank_now = score_map.get(tuple(sorted(rolled_dice)), 0)
        # p_zero = dist.get(0, 0) if dist else 0
        # penalized = ev - FARKLE_ALPHA * p_zero * bank_now
        if bank_now >= penalized:
            return list(rolled_dice)
        return list(lock)

    else:
        raise ValueError(f"Invalid roll_num={roll_num}. Must be 1 or 2.")

import random
class FarkleGame:
    def __init__(self):
        self.target_score = 10000
        self.players = []
        self.turn_index = 0
        self.scores = {}
        self.turn_scores = {}

    def add_player(self, player):
        """player is an object with .name and .decide_lock(roll, locked, turn_score, total_score)"""
        self.players.append(player)
        self.scores[player.name] = 0
        self.turn_scores[player.name] = 0

    def roll_dice(self, n):
        return [random.randint(1,6) for _ in range(n)]

    def calc_score(self, dice):
        return score_categories(classify_categories(dice))

    def play_turn(self, player):
        # handles one full turn for a given player (uses their decision logic)
        print(f"\n🎲 {player.name}'s turn — total: {player.total_score}")
        locked = []
        roll_num = 1
        remaining = 6

        while True:
            roll = self.roll_dice(remaining)
            print(f"Roll {roll_num}: {roll}")

            if all_dice_scoring(roll + locked):
                turn_score = score_categories(classify_categories(roll + locked))
                player.total_score += turn_score
                print("✨ All dice scored! Bonus roll with 6 dice. score =", player.total_score)
                locked = []
                remaining = 6
                roll_num = 1
                continue

            valid_keeps = valid_lock_multisets(locked, roll)
            if not valid_keeps:
                print("No valid locking options. Farkle!")
                break

            if roll_num >= 3:
                print("Reached 3 rolls — auto bank.")
                turn_score = score_categories(classify_categories(roll + locked))
                player.total_score += turn_score
                break

            print(f"Valid locking options: {valid_keeps}")
            # before calling decide_lock, all dice scoring, farkle and lastroll autolock conditions are already handled
            keep = player.decide_lock(roll, locked, roll_num, valid_keeps)
            assert(len(keep)>0)

            print(f"{player.name} locks {keep}")
            locked.extend(keep)
            remaining = 6 - len(locked)
            roll_num += 1

            if remaining == 0:
                print("No dice left, banking automatically.")
                turn_score = score_categories(classify_categories(locked))
                player.total_score += turn_score
                break

                roll_num += 1

        print(f"{player.name} ends turn with total score {player.total_score}")
        return player.total_score >= self.target_score

class Player:
    def __init__(self, name, strategy):
        self.name = name
        self.strategy = strategy  # function or enum, e.g. "human", "ev"
        self.total_score = 0

    def decide_lock(self, roll, locked, roll_num, valid_keeps):
        if self.strategy == "human":
          lock = list(map(int, input("Enter dice to lock").split()))
          return lock
        elif self.strategy == "ev":
            return decide_ev(locked, roll, roll_num, is_real_roll=True)
