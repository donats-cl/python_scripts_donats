"""SQLite storage: chest points, marks, history (undo), routes."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS point(
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL DEFAULT 'chest',
    name TEXT DEFAULT '',
    x REAL NOT NULL,
    y REAL NOT NULL,
    layer TEXT DEFAULT 'surface',
    region TEXT DEFAULT '',
    data_version TEXT DEFAULT '',
    extra TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS point_xy ON point(x, y);
CREATE TABLE IF NOT EXISTS mark(
    point_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS history(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    point_id TEXT NOT NULL,
    prev_status TEXT,
    new_status TEXT NOT NULL,
    ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS route(
    id TEXT PRIMARY KEY,
    name TEXT DEFAULT '',
    region TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS route_node(
    route_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    point_id TEXT NOT NULL,
    PRIMARY KEY(route_id, idx)
);
"""


class Store:
    def __init__(self, path: str | Path):
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(p), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # --- meta ---------------------------------------------------------
    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        self.conn.commit()

    def get_meta(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    # --- points -------------------------------------------------------
    def upsert_points(self, points: list[dict], data_version: str = "") -> int:
        rows = [
            (
                str(p["id"]),
                p.get("kind", "chest"),
                p.get("name", ""),
                float(p["x"]),
                float(p["y"]),
                p.get("layer", "surface"),
                p.get("region", ""),
                p.get("data_version", data_version),
                json.dumps(p.get("extra", {}), ensure_ascii=False) if p.get("extra") else "",
            )
            for p in points
        ]
        self.conn.executemany(
            "INSERT INTO point(id,kind,name,x,y,layer,region,data_version,extra)"
            " VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET"
            " kind=excluded.kind,name=excluded.name,x=excluded.x,y=excluded.y,"
            " layer=excluded.layer,region=excluded.region,data_version=excluded.data_version,"
            " extra=excluded.extra",
            rows,
        )
        self.conn.commit()
        return len(rows)

    def points(self, hide_opened: bool = False, kinds: set[str] | None = None) -> list[dict]:
        sql = (
            "SELECT p.id,p.kind,p.name,p.x,p.y,p.layer,p.region,p.extra,"
            "COALESCE(m.status,'') AS status FROM point p"
            " LEFT JOIN mark m ON m.point_id=p.id"
        )
        where, args = [], []
        if hide_opened:
            where.append("COALESCE(m.status,'')=''")
        if kinds:
            where.append("p.kind IN (%s)" % ",".join("?" * len(kinds)))
            args.extend(sorted(kinds))
        if where:
            sql += " WHERE " + " AND ".join(where)
        return [dict(r) for r in self.conn.execute(sql, args)]

    def count(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) c FROM point").fetchone()["c"])

    # --- marks --------------------------------------------------------
    def status_of(self, point_id: str) -> str:
        row = self.conn.execute("SELECT status FROM mark WHERE point_id=?", (point_id,)).fetchone()
        return row["status"] if row else ""

    def set_status(self, point_id: str, status: str) -> None:
        prev = self.status_of(point_id)
        now = time.time()
        if status:
            self.conn.execute(
                "INSERT INTO mark(point_id,status,ts) VALUES(?,?,?)"
                " ON CONFLICT(point_id) DO UPDATE SET status=excluded.status,ts=excluded.ts",
                (point_id, status, now),
            )
        else:
            self.conn.execute("DELETE FROM mark WHERE point_id=?", (point_id,))
        self.conn.execute(
            "INSERT INTO history(point_id,prev_status,new_status,ts) VALUES(?,?,?,?)",
            (point_id, prev, status, now),
        )
        self.conn.commit()

    def undo(self) -> dict | None:
        row = self.conn.execute("SELECT * FROM history ORDER BY id DESC LIMIT 1").fetchone()
        if not row:
            return None
        pid, prev = row["point_id"], row["prev_status"] or ""
        if prev:
            self.conn.execute(
                "INSERT INTO mark(point_id,status,ts) VALUES(?,?,?)"
                " ON CONFLICT(point_id) DO UPDATE SET status=excluded.status,ts=excluded.ts",
                (pid, prev, time.time()),
            )
        else:
            self.conn.execute("DELETE FROM mark WHERE point_id=?", (pid,))
        self.conn.execute("DELETE FROM history WHERE id=?", (row["id"],))
        self.conn.commit()
        return {"point_id": pid, "status": prev}

    def stats(self) -> dict:
        rows = self.conn.execute(
            "SELECT p.kind, p.region, COUNT(*) total,"
            " SUM(CASE WHEN COALESCE(m.status,'')='' THEN 0 ELSE 1 END) done"
            " FROM point p LEFT JOIN mark m ON m.point_id=p.id"
            " GROUP BY p.kind, p.region"
        )
        out = {"total": 0, "done": 0, "by_kind": {}, "by_region": {}}
        for r in rows:
            out["total"] += r["total"]
            out["done"] += r["done"] or 0
            k = out["by_kind"].setdefault(r["kind"], [0, 0])
            k[0] += r["total"]
            k[1] += r["done"] or 0
            g = out["by_region"].setdefault(r["region"] or "-", [0, 0])
            g[0] += r["total"]
            g[1] += r["done"] or 0
        return out

    # --- routes -------------------------------------------------------
    def upsert_route(self, route_id: str, name: str, point_ids: list[str], region: str = "") -> None:
        self.conn.execute(
            "INSERT INTO route(id,name,region) VALUES(?,?,?)"
            " ON CONFLICT(id) DO UPDATE SET name=excluded.name,region=excluded.region",
            (route_id, name, region),
        )
        self.conn.execute("DELETE FROM route_node WHERE route_id=?", (route_id,))
        self.conn.executemany(
            "INSERT INTO route_node(route_id,idx,point_id) VALUES(?,?,?)",
            [(route_id, i, pid) for i, pid in enumerate(point_ids)],
        )
        self.conn.commit()

    def routes(self) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM route")]

    def route_nodes(self, route_id: str) -> list[str]:
        rows = self.conn.execute(
            "SELECT point_id FROM route_node WHERE route_id=? ORDER BY idx", (route_id,)
        )
        return [r["point_id"] for r in rows]

    # --- import / export ---------------------------------------------
    def import_points_json(self, payload, data_version: str = "") -> int:
        items = payload.get("points", payload) if isinstance(payload, dict) else payload
        return self.upsert_points(items, data_version)

    def export_progress(self) -> dict:
        marks = [dict(r) for r in self.conn.execute("SELECT * FROM mark")]
        return {"version": 1, "exported": time.time(), "marks": marks}

    def import_progress(self, payload: dict) -> int:
        n = 0
        for m in payload.get("marks", []):
            self.conn.execute(
                "INSERT INTO mark(point_id,status,ts) VALUES(?,?,?)"
                " ON CONFLICT(point_id) DO UPDATE SET status=excluded.status,ts=excluded.ts",
                (m["point_id"], m["status"], m.get("ts", time.time())),
            )
            n += 1
        self.conn.commit()
        return n

    def close(self) -> None:
        self.conn.close()
