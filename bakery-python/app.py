#!/usr/bin/env python3
"""Касса пекарни: сервер на стандартной библиотеке Python (pip не нужен).

Запуск:  python app.py
Покупатель: http://localhost:8000     Кассир: http://localhost:8000/#cashier
"""
import json
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).parent
DB = ROOT / "bakery.db"
LOCK = threading.Lock()

# Меню (порядок совпадает с MENU в static/index.html): сначала выпечка, затем напитки по объёмам
MENU = [("Круассан", 65),
        ("Круассан с шоколадом и фундуком", 80),
        ("Багет", 70),
        ("Чиабатта", 80),
        ("Хлеб столичный", 68),
        ("Хлеб зерновой", 70),
        ("Хлеб ржаной", 85),
        ("Эклер с заварным кремом", 65),
        ("Эклер с масляным кремом", 65),
        ("Муравейник", 85),
        ("Безе", 40),
        ("Пирог с яблоком", 65),
        ("Пирог с малиной", 70),
        ("Чизкейк", 110),
        ("Чизкейк шоколадный", 110),
        ("Картошка", 60),
        ("Медовик", 70),
        ("Наполеон", 115),
        ("Пирог с мясом", 85),
        ("Улитка с мясом", 80),
        ("Сосиска в тесте", 70),
        ("Хачапури", 60)]
for _n, _p in [("Чай", (50, 60, 65)), ("Американо", (60, 70, 75)),
               ("Капучино", (75, 85, 90))]:
    MENU += [(f"{_n} {v} л", pr) for v, pr in zip(("0.3", "0.4", "0.5"), _p)]

# Общее состояние для экранов покупателя и кассира (в памяти)
STATE = {"cart": {}, "last": None, "st": "idle", "imgs": {}, "logo": None, "off": []}
VER = 1
MAX_QTY = 30  # не больше 30 штук одной позиции


def valid(s):
    """Проверка состояния от клиента: известные позиции, количество от 1 до MAX_QTY."""
    try:
        return (isinstance(s["cart"], dict) and isinstance(s.get("off", []), list) and s["st"] in ("idle", "order", "pay", "done")
                and all(0 <= int(i) < len(MENU) and 0 < int(n) <= MAX_QTY for i, n in s["cart"].items()))
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def db():
    c = sqlite3.connect(DB)
    c.execute("CREATE TABLE IF NOT EXISTS orders("
              "id INTEGER PRIMARY KEY, created TEXT, total INTEGER, items TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT)")
    return c


def log_order(cart):
    """Записывает оплаченный заказ в таблицу orders."""
    items = [{"name": MENU[int(i)][0], "qty": q, "price": MENU[int(i)][1]}
             for i, q in cart.items()]
    total = sum(x["qty"] * x["price"] for x in items)
    with db() as c:
        c.execute("INSERT INTO orders(created, total, items) VALUES (?, ?, ?)",
                  (time.strftime("%Y-%m-%d %H:%M:%S"), total,
                   json.dumps(items, ensure_ascii=False)))


def save_art(s):
    """Картинки, логотип и список снятых с витрины позиций хранятся в базе и переживают перезапуск."""
    with db() as c:
        c.execute("REPLACE INTO kv VALUES ('art', ?)",
                  (json.dumps({"imgs": s.get("imgs", {}), "logo": s.get("logo"), "off": s.get("off", [])}),))


def load_art():
    with db() as c:
        row = c.execute("SELECT v FROM kv WHERE k = 'art'").fetchone()
    if row:
        STATE.update(json.loads(row[0]))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # экраны опрашивают сервер часто, лог не нужен
        pass

    def reply(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/api/state":
            known = int(parse_qs(u.query).get("v", ["0"])[0])
            with LOCK:
                out = {"v": VER}
                if known != VER:
                    out["s"] = STATE
            return self.reply(200, out)
        if u.path == "/api/orders":
            with db() as c:
                rows = c.execute("SELECT id, created, total, items FROM orders "
                                 "ORDER BY id DESC LIMIT 100").fetchall()
            return self.reply(200, [{"id": r[0], "created": r[1], "total": r[2],
                                     "items": json.loads(r[3])} for r in rows])
        if u.path in ("/", "/index.html"):
            return self.reply(200, (ROOT / "static" / "index.html").read_bytes(), "text/html")
        self.reply(404, {"error": "not found"})

    def do_POST(self):
        global STATE, VER
        if self.path != "/api/state":
            return self.reply(404, {"error": "not found"})
        try:
            new = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        except ValueError:
            return self.reply(400, {"error": "bad json"})
        if not valid(new):
            return self.reply(400, {"error": "bad state"})
        with LOCK:
            if new.get("st") == "done" and STATE["st"] != "done" and new.get("cart"):
                log_order(new["cart"])
            if (new.get("imgs"), new.get("logo"), new.get("off")) != (STATE.get("imgs"), STATE.get("logo"), STATE.get("off")):
                save_art(new)
            STATE, VER = new, VER + 1
            v = VER
        self.reply(200, {"v": v})


if __name__ == "__main__":
    load_art()
    print("Касса пекарни: http://localhost:8000  (кассир: http://localhost:8000/#cashier)")
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
