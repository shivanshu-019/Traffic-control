import sqlite3, os, csv, time
from datetime import datetime

DB = os.path.join("data", "traffic.db")
os.makedirs("data", exist_ok=True)

def connect():
    return sqlite3.connect(DB)

def init_db():
    with connect() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT,
            cars INTEGER, motorcycles INTEGER, buses INTEGER, trucks INTEGER,
            north_density REAL, east_density REAL, south_density REAL, west_density REAL,
            mode TEXT, active_signal TEXT)""")
        con.execute("""CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT, event_type TEXT, details TEXT)""")

def save_snapshot(counts, status):
    with connect() as con:
        con.execute("""INSERT INTO snapshots
        (timestamp,cars,motorcycles,buses,trucks,north_density,east_density,south_density,west_density,mode,active_signal)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (datetime.now().isoformat(timespec="seconds"), counts.get("car",0),
         counts.get("motorcycle",0), counts.get("bus",0), counts.get("truck",0),
         status["densities"]["north"],status["densities"]["east"],
         status["densities"]["south"],status["densities"]["west"],
         status["mode"],status["active"]))

def get_summary():
    with connect() as con:
        row = con.execute("""SELECT COUNT(*), COALESCE(SUM(cars+motorcycles+buses+trucks),0),
        COALESCE(AVG(north_density+east_density+south_density+west_density),0) FROM snapshots""").fetchone()
        events = con.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    return {"samples": row[0], "vehicle_observations": row[1],
            "average_density": round(row[2],2), "events": events}

def save_event(event_type, details):
    with connect() as con:
        con.execute("INSERT INTO events (timestamp,event_type,details) VALUES (?,?,?)",
                    (datetime.now().isoformat(timespec="seconds"), event_type, details))

def get_events():
    with connect() as con:
        rows = con.execute("SELECT timestamp,event_type,details FROM events ORDER BY id DESC LIMIT 30").fetchall()
    return [{"time":r[0],"type":r[1],"details":r[2]} for r in rows]

def export_csv():
    path = os.path.join("data", "traffic_report.csv")
    with connect() as con:
        rows = con.execute("SELECT * FROM snapshots ORDER BY id").fetchall()
        headers = [d[0] for d in con.execute("SELECT * FROM snapshots LIMIT 0").description]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f); writer.writerow(headers); writer.writerows(rows)
    return path
