#!/usr/bin/env python3
"""Activity-style party game: local web server (stdlib only).

Run:  python3 server.py [--port 8000]
Then open http://localhost:8000
"""
import argparse
import json
import random
import re
import secrets
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DICT_DIR = ROOT / "dictionaries"
STATIC_DIR = ROOT / "static"
USED_FILE = ROOT / "used_words.json"
GAMES_DIR = ROOT / "games"
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I

ACTIVITIES = ["speaking", "drawing", "pantomime"]
DIFFICULTIES = [3, 4, 5]
OPEN_DIFFICULTY = 4          # word bucket used for open challenges
OPEN_POINTS_SAME_TEAM = 6    # acting team's own members guess
OPEN_POINTS_GUESSER = 4      # another team guesses
OPEN_POINTS_ACTOR = 2        # acting team when another team guesses
BUMP_BACK = 1

LOCK = threading.Lock()
GAME = None  # current game state (dict)


# ---------------------------------------------------------------- dictionaries
def load_dictionaries():
    dicts = {}
    for f in sorted(DICT_DIR.glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            dicts[data["code"]] = data
        except (json.JSONDecodeError, KeyError) as e:
            print(f"Skipping invalid dictionary {f.name}: {e}")
    return dicts


def load_used():
    if USED_FILE.exists():
        try:
            return json.loads(USED_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {}


def save_used(used):
    USED_FILE.write_text(json.dumps(used, ensure_ascii=False, indent=1), encoding="utf-8")


def pick_word(lang, activity, difficulty):
    """Pick a word not used before (persisted across games). Resets bucket when exhausted."""
    words = load_dictionaries()[lang]["words"][activity][str(difficulty)]
    used = load_used()
    key = f"{lang}/{activity}/{difficulty}"
    used_set = set(used.get(key, []))
    fresh = [w for w in words if w not in used_set]
    if not fresh:  # everything used: start over
        used_set = set()
        fresh = list(words)
    word = random.choice(fresh)
    used_set.add(word)
    used[key] = sorted(used_set)
    save_used(used)
    return word


# ---------------------------------------------------------------- persistence
def game_path(code):
    code = str(code).strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{6}", code):
        raise ValueError("A game code has 6 characters.")
    return GAMES_DIR / f"{code}.json"


def new_code():
    GAMES_DIR.mkdir(exist_ok=True)
    while True:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
        if not (GAMES_DIR / f"{code}.json").exists():
            return code


def save_game(g):
    GAMES_DIR.mkdir(exist_ok=True)
    g["updated"] = datetime.now().isoformat(timespec="seconds")
    game_path(g["code"]).write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")


def load_game(code):
    f = game_path(code)
    if not f.exists():
        raise ValueError("No game with this code.")
    return json.loads(f.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- game logic
def new_game(cfg):
    dicts = load_dictionaries()
    teams = cfg.get("teams") or []
    if len(teams) < 2:
        raise ValueError("At least 2 teams are required.")
    lang = cfg.get("language")
    if lang not in dicts:
        raise ValueError("Unknown language.")
    length = max(10, min(200, int(cfg.get("board_length", 50))))
    # Board: fields 0..length; the last field is the finish. Activities in shuffled triples.
    board = []
    while len(board) < length + 1:
        triple = ACTIVITIES[:]
        random.shuffle(triple)
        board.extend(triple)
    board = board[: length + 1]
    now = datetime.now().isoformat(timespec="seconds")
    return {
        "code": new_code(),
        "created": now,
        "updated": now,
        "teams": [
            {"name": str(t["name"]).strip()[:40] or f"Team {i+1}",
             "color": t.get("color", "#888888"), "pos": 0}
            for i, t in enumerate(teams)
        ],
        "seconds": max(5, int(cfg.get("seconds", 60))),
        "open_pct": max(0, min(100, int(cfg.get("open_pct", 20)))),
        "language": lang,
        "board": board,
        "finish": length,
        "current": 0,
        "turn": None,
        "log": [],
        "winner": None,
    }


def start_turn(g):
    team = g["teams"][g["current"]]
    g["turn"] = {
        "team": g["current"],
        "activity": g["board"][team["pos"]],
        "open": random.random() * 100 < g["open_pct"],
        "difficulty": None,
        "word": None,
    }


def move(g, idx, steps, events):
    team = g["teams"][idx]
    team["pos"] = min(g["finish"], team["pos"] + steps)
    events.append(f"{team['name']} moves {steps} → field {team['pos']}")
    # Teams already on the landing field get bumped back (no cascade).
    if team["pos"] < g["finish"]:
        for j, other in enumerate(g["teams"]):
            if j != idx and other["pos"] == team["pos"] and other["pos"] > 0:
                other["pos"] = max(0, other["pos"] - BUMP_BACK)
                events.append(f"{other['name']} is bumped back to field {other['pos']}")
    if team["pos"] >= g["finish"] and g["winner"] is None:
        g["winner"] = idx
        events.append(f"🏆 {team['name']} reaches the finish!")


def resolve(g, data):
    t = g["turn"]
    if t is None or t["word"] is None:
        raise ValueError("No active challenge.")
    actor = t["team"]
    events = []
    if t["open"]:
        guesser = data.get("guesser")  # team index or None
        if guesser is None:
            events.append("Nobody guessed the open challenge.")
        elif guesser == actor:
            move(g, actor, OPEN_POINTS_SAME_TEAM, events)
        else:
            guesser = int(guesser)
            if not 0 <= guesser < len(g["teams"]):
                raise ValueError("Invalid team.")
            move(g, guesser, OPEN_POINTS_GUESSER, events)
            move(g, actor, OPEN_POINTS_ACTOR, events)
    else:
        if data.get("success"):
            move(g, actor, t["difficulty"], events)
        else:
            events.append(f"{g['teams'][actor]['name']} did not guess it.")
    g["log"].insert(0, {
        "team": actor, "word": t["word"], "activity": t["activity"],
        "open": t["open"], "difficulty": t["difficulty"], "events": events,
    })
    g["current"] = (g["current"] + 1) % len(g["teams"])
    g["turn"] = None
    if g["winner"] is None:
        start_turn(g)
    return events


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        if self.path == "/api/languages":
            return self.send_json([{"code": c, "name": d["language"]}
                                   for c, d in load_dictionaries().items()])
        if self.path == "/api/state":
            return self.send_json(GAME)
        if self.path == "/api/games":
            games = []
            for f in GAMES_DIR.glob("*.json") if GAMES_DIR.exists() else []:
                try:
                    g = json.loads(f.read_text(encoding="utf-8"))
                    games.append({k: g.get(k) for k in ("code", "created", "updated", "teams", "winner", "language", "finish")})
                except (json.JSONDecodeError, OSError):
                    continue
            games.sort(key=lambda g: g["updated"] or "", reverse=True)
            return self.send_json(games)
        if self.path.startswith("/api/game_info?code="):
            try:
                g = load_game(self.path.split("=", 1)[1])
            except ValueError as e:
                return self.send_json({"error": str(e)}, 404)
            return self.send_json({k: g[k] for k in ("code", "created", "updated", "teams", "winner", "language", "finish")})
        path = "index.html" if self.path in ("/", "") else self.path.lstrip("/").split("?")[0]
        f = (STATIC_DIR / path).resolve()
        if STATIC_DIR not in f.parents or not f.is_file():
            self.send_error(404)
            return
        ctype = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}.get(
            f.suffix, "application/octet-stream")
        body = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        global GAME
        try:
            data = self.read_json()
            with LOCK:
                if self.path == "/api/new_game":
                    GAME = new_game(data)
                    start_turn(GAME)
                    save_game(GAME)
                    return self.send_json(GAME)
                if self.path == "/api/load":
                    GAME = load_game(data.get("code", ""))
                    return self.send_json(GAME)
                if GAME is None:
                    raise ValueError("No game running.")
                if self.path == "/api/draw":
                    t = GAME["turn"]
                    if t is None:
                        raise ValueError("Game over.")
                    if t["open"]:
                        t["difficulty"] = None
                        diff = OPEN_DIFFICULTY
                    else:
                        diff = int(data.get("difficulty", 0))
                        if diff not in DIFFICULTIES:
                            raise ValueError("Difficulty must be 3, 4 or 5.")
                        t["difficulty"] = diff
                    t["word"] = pick_word(GAME["language"], t["activity"], diff)
                    save_game(GAME)
                    return self.send_json(GAME)
                if self.path == "/api/result":
                    resolve(GAME, data)
                    save_game(GAME)
                    return self.send_json(GAME)
                if self.path == "/api/end_game":
                    GAME = None
                    return self.send_json(None)
            self.send_error(404)
        except (ValueError, KeyError, TypeError) as e:
            self.send_json({"error": str(e)}, 400)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Activity running on http://localhost:{args.port}  (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
