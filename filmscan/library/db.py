"""Bibliothèque SQLite : projets, pellicules, photographies, préréglages."""
from __future__ import annotations
import json, os, re, shutil, sqlite3, stat, time
from dataclasses import dataclass
from pathlib import Path
from .. import paths
from ..core.recipe import Recipe
from . import presets as P

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY, name TEXT NOT NULL, created REAL);
CREATE TABLE IF NOT EXISTS rolls(
  id INTEGER PRIMARY KEY, project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
  name TEXT NOT NULL, date TEXT, camera TEXT, lens TEXT, film TEXT, iso INTEGER, developer TEXT,
  dilution TEXT, dev_time TEXT, notes TEXT, folder TEXT, created REAL);
CREATE TABLE IF NOT EXISTS photos(
  id INTEGER PRIMARY KEY, roll_id INTEGER REFERENCES rolls(id) ON DELETE CASCADE,
  name TEXT, raw_path TEXT NOT NULL, origin TEXT DEFAULT 'import', frame INTEGER,
  width INTEGER, height INTEGER, channels INTEGER, container_bits INTEGER, effective_bits INTEGER,
  recipe TEXT, favorite INTEGER DEFAULT 0, rating INTEGER DEFAULT 0, notes TEXT,
  scan_info TEXT, created REAL, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS presets(id INTEGER PRIMARY KEY, name TEXT UNIQUE, builtin INTEGER, data TEXT);
CREATE INDEX IF NOT EXISTS ix_photos_roll ON photos(roll_id);
"""

ROLL_SUBDIRS = ("RAW", "POSITIFS", "EXPORTS", "METADONNEES")
ROLL_FIELDS = ("name", "date", "camera", "lens", "film", "iso", "developer", "dilution", "dev_time", "notes")


def safe_name(s: str) -> str:
    return re.sub(r"[^\w\-. ()]", "_", s).strip() or "sans_nom"


class Library:
    def __init__(self, db_path: str | Path | None = None, root: str | Path | None = None):
        paths.ensure_dirs()
        self.db_path = Path(db_path or paths.DATA_DIR / "library.sqlite")
        self.root = Path(root or Path.home() / "FilmScanStudio-Pellicules")
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.db_path))
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)
        self._seed_presets()
        if not self.projects():
            self.add_project("Mes pellicules")

    # ---------------- présets
    def _seed_presets(self):
        for name, data in P.BUILTIN.items():
            self.db.execute("INSERT OR REPLACE INTO presets(name,builtin,data) VALUES(?,1,?)",
                            (name, json.dumps(data)))
        self.db.commit()

    def presets(self):
        return [dict(r) | {"data": json.loads(r["data"])} for r in
                self.db.execute("SELECT * FROM presets ORDER BY builtin DESC, name")]

    def save_preset(self, name: str, data: dict):
        row = self.db.execute("SELECT builtin FROM presets WHERE name=?", (name,)).fetchone()
        if row and row["builtin"]:
            raise ValueError("Un préréglage fourni ne peut pas être écrasé : dupliquez-le sous un autre nom.")
        self.db.execute("INSERT OR REPLACE INTO presets(name,builtin,data) VALUES(?,0,?)", (name, json.dumps(data)))
        self.db.commit()

    def delete_preset(self, name: str):
        self.db.execute("DELETE FROM presets WHERE name=? AND builtin=0", (name,)); self.db.commit()

    # ---------------- projets / pellicules
    def projects(self):
        return [dict(r) for r in self.db.execute("SELECT * FROM projects ORDER BY name")]

    def add_project(self, name: str) -> int:
        c = self.db.execute("INSERT INTO projects(name,created) VALUES(?,?)", (name, time.time()))
        self.db.commit(); return c.lastrowid

    def rolls(self, project_id: int | None = None):
        q, a = "SELECT * FROM rolls", ()
        if project_id is not None:
            q += " WHERE project_id=?"; a = (project_id,)
        return [dict(r) for r in self.db.execute(q + " ORDER BY name", a)]

    def get_roll(self, rid: int):
        r = self.db.execute("SELECT * FROM rolls WHERE id=?", (rid,)).fetchone()
        return dict(r) if r else None

    def add_roll(self, project_id: int, name: str | None = None, **meta) -> int:
        n = self.db.execute("SELECT COUNT(*) FROM rolls").fetchone()[0] + 1
        name = name or f"Pellicule_{n:03d}"
        folder = self.root / safe_name(name)
        k = 2
        while folder.exists():
            folder = self.root / f"{safe_name(name)}_{k}"; k += 1
        for sub in ROLL_SUBDIRS:
            (folder / sub).mkdir(parents=True)
        vals = {f: meta.get(f) for f in ROLL_FIELDS if f != "name"}
        vals["date"] = vals["date"] or time.strftime("%Y-%m-%d")
        c = self.db.execute(
            "INSERT INTO rolls(project_id,name,date,camera,lens,film,iso,developer,dilution,dev_time,notes,folder,created)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (project_id, name, vals["date"], vals["camera"], vals["lens"], vals["film"], vals["iso"],
             vals["developer"], vals["dilution"], vals["dev_time"], vals["notes"], str(folder), time.time()))
        self.db.commit()
        return c.lastrowid

    def update_roll(self, rid: int, **meta):
        keys = [k for k in meta if k in ROLL_FIELDS]
        if keys:
            self.db.execute(f"UPDATE rolls SET {','.join(k+'=?' for k in keys)} WHERE id=?",
                            [meta[k] for k in keys] + [rid]); self.db.commit()

    def delete_roll(self, rid: int, delete_files: bool = False):
        """Supprime la pellicule de la bibliothèque ; les fichiers ne sont effacés que sur demande explicite."""
        roll = self.get_roll(rid)
        self.db.execute("DELETE FROM rolls WHERE id=?", (rid,)); self.db.commit()
        if delete_files and roll and Path(roll["folder"]).is_dir() and Path(roll["folder"]).parent == self.root:
            shutil.rmtree(roll["folder"])

    # ---------------- photos
    def photos(self, roll_id: int | None = None, search: str = "", sort: str = "frame", favorites=False):
        q, a, w = "SELECT * FROM photos", [], []
        if roll_id is not None:
            w.append("roll_id=?"); a.append(roll_id)
        if search:
            w.append("(name LIKE ? OR notes LIKE ?)"); a += [f"%{search}%"] * 2
        if favorites:
            w.append("favorite=1")
        if w:
            q += " WHERE " + " AND ".join(w)
        order = {"frame": "COALESCE(frame,999999), id", "name": "name COLLATE NOCASE", "rating": "rating DESC, id",
                 "date": "created DESC"}.get(sort, "id")
        return [dict(r) for r in self.db.execute(q + " ORDER BY " + order, a)]

    def get_photo(self, pid: int):
        r = self.db.execute("SELECT * FROM photos WHERE id=?", (pid,)).fetchone()
        return dict(r) if r else None

    def add_photo(self, roll_id: int, raw_path: str, info, name=None, origin="import", frame=None,
                  scan_info: dict | None = None, demo=False, recipe: Recipe | None = None) -> int:
        c = self.db.execute(
            "INSERT INTO photos(roll_id,name,raw_path,origin,frame,width,height,channels,container_bits,"
            "effective_bits,recipe,scan_info,created,demo) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (roll_id, name or Path(raw_path).stem, raw_path, origin, frame, info.width, info.height, info.channels,
             info.container_bits, info.effective_bits, (recipe or Recipe()).to_json(),
             json.dumps(scan_info) if scan_info else None, time.time(), int(demo)))
        self.db.commit(); return c.lastrowid

    def import_file(self, roll_id: int, src: str, link: bool = False, demo=False, **kw) -> int:
        """Copie le fichier dans RAW/ (lecture seule). L'original source n'est jamais modifié."""
        from ..core.imageio import load_raw
        roll = self.get_roll(roll_id)
        src_p = Path(src)
        if link:
            dest = src_p
        else:
            dest = Path(roll["folder"]) / "RAW" / src_p.name
            k = 1
            while dest.exists():
                dest = dest.with_name(f"{src_p.stem}_{k}{src_p.suffix}"); k += 1
            shutil.copy2(src_p, dest)
            os.chmod(dest, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        _, info = load_raw(dest)
        return self.add_photo(roll_id, str(dest), info, name=src_p.stem, demo=demo, **kw)

    def set_recipe(self, pid: int, recipe: Recipe):
        self.db.execute("UPDATE photos SET recipe=? WHERE id=?", (recipe.to_json(), pid)); self.db.commit()

    def get_recipe(self, pid: int) -> Recipe:
        r = self.db.execute("SELECT recipe FROM photos WHERE id=?", (pid,)).fetchone()
        return Recipe.from_json(r["recipe"]) if r and r["recipe"] else Recipe()

    def update_photo(self, pid: int, **kw):
        ok = {k: v for k, v in kw.items() if k in ("name", "favorite", "rating", "notes", "frame")}
        if ok:
            self.db.execute(f"UPDATE photos SET {','.join(k+'=?' for k in ok)} WHERE id=?",
                            list(ok.values()) + [pid]); self.db.commit()

    def delete_photo(self, pid: int, delete_file: bool = False):
        row = self.get_photo(pid)
        self.db.execute("DELETE FROM photos WHERE id=?", (pid,)); self.db.commit()
        if delete_file and row and row["origin"] == "scan":
            Path(row["raw_path"]).unlink(missing_ok=True)

    def write_sidecar(self, pid: int):
        """Écrit METADONNEES/<nom>.json : réglages + infos, lisibles sans le logiciel."""
        row = self.get_photo(pid); roll = self.get_roll(row["roll_id"])
        meta = Path(roll["folder"]) / "METADONNEES"; meta.mkdir(exist_ok=True)
        data = {k: row[k] for k in ("name", "raw_path", "origin", "frame", "width", "height", "channels",
                                    "container_bits", "effective_bits", "rating", "favorite", "notes")}
        data["recipe"] = json.loads(row["recipe"]) if row["recipe"] else None
        data["scan_info"] = json.loads(row["scan_info"]) if row["scan_info"] else None
        data["roll"] = {k: roll[k] for k in ROLL_FIELDS if k in roll}
        (meta / f"{safe_name(row['name'])}.json").write_text(json.dumps(data, indent=2, ensure_ascii=False))

    def close(self):
        self.db.close()
