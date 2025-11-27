# app.py
from flask import Flask, render_template, request, jsonify, session
from uuid import uuid4
from game_logic import Game
import json
from datetime import timedelta

app = Flask(__name__)
app.secret_key = "mahi_dont_farkle_it_up"
# keep session alive for a while (optional)
app.permanent_session_lifetime = timedelta(hours=8)


# ---- session helpers ----
def get_game_from_session() -> Game:
    """
    Load Game from session or create a fresh one.
    The Game is stored as a serializable dict at session['game'].
    """
    session.permanent = True
    if "game" not in session:
        g = Game()
        session["game"] = g.to_dict()
        # also keep an id for debugging
        session["game_id"] = str(uuid4())
        return g
    return Game.from_dict(session["game"])


def save_game_to_session(g: Game):
    session["game"] = g.to_dict()


# ---- routes ----
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/create_game", methods=["POST"])
def create_game():
    """
    Expect JSON: {"players": [{"name": "...", "type": "human"|"ai"}, ...]}
    Creates a new Game in session with the given players.
    """
    data = request.get_json(silent=True) or {}
    players = data.get("players", [])
    if not players:
        return jsonify({"ok": False, "error": "Add at least one player."})

    # create new game and replace any existing in session
    g = Game()
    for p in players:
        name = p.get("name", "").strip() or "Player"
        ptype = p.get("type", "human")
        g.add_player(name, ptype)
    g.start()
    save_game_to_session(g)
    return jsonify({"ok": True})


@app.route("/game")
def game_page():
    # ensure a game exists for templates to use state endpoints
    if "game" not in session:
        # create a small default game
        g = Game()
        g.add_player("You", "human")
        g.add_player("Bot", "ai")
        g.start()
        save_game_to_session(g)
    return render_template("game.html")


@app.route("/state", methods=["GET"])
def state():
    g = get_game_from_session()
    return jsonify(g.state())


@app.route("/roll", methods=["POST"])
def api_roll():
    g = get_game_from_session()
    result = g.roll()
    save_game_to_session(g)
    return jsonify(result)


@app.route("/lock", methods=["POST"])
def api_lock():
    g = get_game_from_session()
    data = request.get_json(silent=True) or {}
    chosen = data.get("chosen", [])
    # chosen should be list of numbers (values of dice to lock)
    result = g.lock_dice(chosen)
    save_game_to_session(g)
    return jsonify(result)


@app.route("/bank", methods=["POST"])
def api_bank():
    g = get_game_from_session()
    result = g.bank()
    save_game_to_session(g)
    return jsonify(result)


@app.route("/ack", methods=["POST"])
def api_ack():
    g = get_game_from_session()
    result = g.ack_farkle()
    save_game_to_session(g)
    return jsonify(result)


if __name__ == "__main__":
    # host 0.0.0.0 so other devices on LAN can access via QR
    app.run(host="0.0.0.0", port=5000, debug=True)
