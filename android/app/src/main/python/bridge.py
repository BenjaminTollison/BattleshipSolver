"""Entry point the Android app calls instead of server.py's HTTP routes."""

import json
import os

import game_history
import server


def start(files_dir):
    """Keep saved games in the app's private storage; its code folder isn't permanent."""
    os.environ["BATTLESHIP_GAME_HISTORY"] = os.path.join(files_dir, "games.json")


def _get(path):
    if path == "/api/games":
        return {"games": game_history.list_games()}
    if path.startswith("/api/games/"):
        game = game_history.get_game(path[len("/api/games/"):])
        if game is not None:
            return game
    raise ValueError("not found")


def _post(path, payload):
    if path == "/api/analyze":
        return server.analyze(payload)
    if path == "/api/sink":
        return server.sink(payload)
    if path == "/api/games":
        return game_history.save(payload, server.board_from(payload))
    raise ValueError("not found")


def handle(path, body):
    """Run one API call (empty body = GET); returns JSON text {"ok": bool, "data": ...}."""
    try:
        reply = {"ok": True, "data": _post(path, json.loads(body)) if body else _get(path)}
    except Exception as exc:                       # report errors to the UI
        reply = {"ok": False, "data": {"error": str(exc)}}
    return json.dumps(reply)
