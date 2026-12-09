"""RoleFinder - upload a resume, discover the job roles that fit you. Flask + SQLite."""
import io, json, os, re, sqlite3, uuid
from importlib import import_module
from urllib.parse import quote_plus

try:
    flask = import_module("flask")
except ImportError as exc:
    raise ImportError("Flask is required to run RoleFinder. Install it with 'pip install flask'.") from exc

Flask = flask.Flask
g = flask.g
jsonify = flask.jsonify
render_template = flask.render_template
request = flask.request
try:
    werkzeug_utils = import_module("werkzeug.utils")
except ImportError as exc:
    raise ImportError("Werkzeug is required to run RoleFinder. Install it with 'pip install flask'.") from exc
secure_filename = werkzeug_utils.secure_filename
from data import ROLES, SKILLS

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("ROLEFINDER_DB", os.path.join(BASE, "rolefinder.db"))
ALLOWED = {"pdf", "docx", "txt"}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 5 MB

# ---------------------------------------------------------------- database
def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db

@app.teardown_appcontext
def close_db(_):
    d = g.pop("db", None)
    if d: d.close()

SCHEMA = """
CREATE TABLE IF NOT EXISTS skills(id INTEGER PRIMARY KEY, name TEXT UNIQUE, aliases TEXT);
CREATE TABLE IF NOT EXISTS roles(id INTEGER PRIMARY KEY, title TEXT UNIQUE, category TEXT,
  min_lpa REAL, max_lpa REAL, fresher_friendly INTEGER, description TEXT);
CREATE TABLE IF NOT EXISTS role_skills(role_id INTEGER REFERENCES roles(id), skill_id INTEGER REFERENCES skills(id),
  is_core INTEGER, PRIMARY KEY(role_id, skill_id));
CREATE TABLE IF NOT EXISTS analyses(id TEXT PRIMARY KEY, filename TEXT, skills TEXT, results TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
"""

def init_db():
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    if con.execute("SELECT COUNT(*) FROM roles").fetchone()[0] == 0:
        for name, al in SKILLS.items():
            con.execute("INSERT INTO skills(name,aliases) VALUES(?,?)", (name, json.dumps(al)))
        sid = {r[1]: r[0] for r in con.execute("SELECT id,name FROM skills")}
        for t, cat, lo, hi, fr, core, nice, desc in ROLES:
            cur = con.execute("INSERT INTO roles(title,category,min_lpa,max_lpa,fresher_friendly,description) VALUES(?,?,?,?,?,?)",
                              (t, cat, lo, hi, fr, desc))
            for s in core: con.execute("INSERT OR IGNORE INTO role_skills VALUES(?,?,1)", (cur.lastrowid, sid[s]))
            for s in nice: con.execute("INSERT OR IGNORE INTO role_skills VALUES(?,?,0)", (cur.lastrowid, sid[s]))
    con.commit(); con.close()

# ---------------------------------------------------------------- resume parsing
def extract_text(stream, ext):
    data = stream.read()
    if ext == "pdf":
        try:
            from importlib import import_module
            PdfReader = getattr(import_module("pypdf"), "PdfReader")
        except (ImportError, AttributeError):
            from importlib import import_module
            PdfReader = getattr(import_module("PyPDF2"), "PdfReader")
        return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages)
    if ext == "docx":
        from importlib import import_module
        DocxDocument = getattr(import_module("docx"), "Document")
        d = DocxDocument(io.BytesIO(data))
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                parts += [c.text for c in row.cells]
        return "\n".join(parts)
    return data.decode("utf-8", errors="ignore")

def alias_pattern(alias):
    extra = r"(?! in\b)" if alias.lower() == "excel" else ""  # "excel in studies" is not the Excel tool
    return re.compile(r"(?<![a-z0-9+#])" + re.escape(alias.lower()) + r"(?![a-z0-9+#])" + extra)

def find_skills(text, con):
    low = text.lower()
    found = {}
    for row in con.execute("SELECT name, aliases FROM skills"):
        for a in json.loads(row["aliases"]) + [row["name"]]:
            if alias_pattern(a).search(low):
                found[row["name"]] = a; break
    return found

def detect_level(text):
    low = text.lower()
    m = re.findall(r"(\d{1,2})\+?\s*(?:years?|yrs?)\b", low)
    yrs = max([int(x) for x in m if int(x) < 40], default=0)
    if yrs == 0 and re.search(r"fresher|graduate|intern|student|b\.?tech|b\.?sc|b\.?com|diploma|12th", low): return "fresher", 0
    return ("fresher" if yrs < 2 else "experienced"), yrs

def resume_tips(text, skills, yrs):
    tips, low = [], text.lower()
    if len(text.split()) < 150: tips.append("Your resume is short. Add projects, internships, or training with 1-2 lines each.")
    if not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text): tips.append("Add a professional email address.")
    if not re.search(r"(\+?\d[\d\s-]{8,13}\d)", text): tips.append("Add a phone number so recruiters can call you.")
    if "linkedin" not in low and "github" not in low: tips.append("Add a LinkedIn or GitHub link.")
    if not re.search(r"\d+\s*%|\d+\+|₹|\brs\.?\b|\d{2,}", text): tips.append("Add numbers to achievements (e.g., 'handled 40 customers/day').")
    if len(skills) < 5: tips.append("List more skills under a clear 'Skills' heading so job portals can find you.")
    if "project" not in low: tips.append("Add a 'Projects' section; it matters most when you have little experience.")
    return tips or ["Your resume covers the basics. Tailor it for each job by reusing keywords from the job post."]

# ---------------------------------------------------------------- matching
def yt(skill): return "https://www.youtube.com/results?search_query=" + quote_plus(f"{skill} full course for beginners")
def course(skill): return "https://www.google.com/search?q=" + quote_plus(f"free {skill} course certificate")

def score_roles(con, have, level):
    have = set(have)
    out = []
    for r in con.execute("SELECT * FROM roles"):
        sk = con.execute("SELECT s.name, rs.is_core FROM role_skills rs JOIN skills s ON s.id=rs.skill_id WHERE rs.role_id=?", (r["id"],)).fetchall()
        core = [x["name"] for x in sk if x["is_core"]]; nice = [x["name"] for x in sk if not x["is_core"]]
        mc = [s for s in core if s in have]; mn = [s for s in nice if s in have]
        c = len(mc) / len(core) if core else 0
        n = len(mn) / len(nice) if nice else 0
        sc = 0.7 * c + 0.3 * n
        if level == "fresher" and not r["fresher_friendly"]: sc *= 0.85
        missing = [s for s in core if s not in have] + [s for s in nice if s not in have][:3]
        q = quote_plus(r["title"])
        out.append({
            "id": r["id"], "title": r["title"], "category": r["category"], "description": r["description"],
            "salary": f"₹{r['min_lpa']:g} - {r['max_lpa']:g} LPA", "fresher_friendly": bool(r["fresher_friendly"]),
            "score": round(sc * 100), "matched": mc + mn, "missing_core": [s for s in core if s not in have],
            "missing_nice": [s for s in nice if s not in have],
            "learn": [{"skill": s, "youtube": yt(s), "course": course(s)} for s in missing[:4]],
            "ready": c == 1.0 and bool(core),
            "links": {"LinkedIn": f"https://www.linkedin.com/jobs/search/?keywords={q}",
                      "Naukri": f"https://www.naukri.com/{re.sub(r'[^a-z0-9]+','-',r['title'].lower()).strip('-')}-jobs",
                      "Indeed": f"https://in.indeed.com/jobs?q={q}"},
        })
    out.sort(key=lambda x: (-x["score"], len(x["missing_core"])))
    return out

# ---------------------------------------------------------------- routes
@app.route("/")
def index(): return render_template("index.html")

@app.route("/api/analyze", methods=["POST"])
def analyze():
    f = request.files.get("resume")
    extra = request.form.get("extra_skills", "")
    text, fname = "", "typed-skills"
    if f and f.filename:
        fname = secure_filename(f.filename) or "resume"
        ext = fname.rsplit(".", 1)[-1].lower() if "." in fname else ""
        if ext not in ALLOWED: return jsonify(error="Please upload a PDF, DOCX or TXT file."), 400
        try: text = extract_text(f.stream, ext)
        except Exception: return jsonify(error="Could not read this file. Try another PDF/DOCX or paste your skills."), 400
    text = text + "\n" + extra
    if len(text.strip()) < 10: return jsonify(error="Upload a resume or type some skills."), 400
    con = db()
    found = find_skills(text, con)
    if not found:
        return jsonify(error="No known skills detected. If your PDF is a scanned image, type your skills in the box instead."), 422
    level, yrs = detect_level(text)
    roles = score_roles(con, found.keys(), level)
    top = [r for r in roles if r["score"] > 0][:8]
    aid = uuid.uuid4().hex[:10]
    payload = {"id": aid, "filename": fname, "level": level, "years": yrs, "skills": sorted(found),
               "roles": top, "tips": resume_tips(text, found, yrs), "words": len(text.split())}
    con.execute("INSERT INTO analyses(id,filename,skills,results) VALUES(?,?,?,?)",
                (aid, fname, json.dumps(sorted(found)), json.dumps(payload)))
    con.commit()
    return jsonify(payload)

@app.route("/api/history")
def history():
    rows = db().execute("SELECT id,filename,skills,results,created_at FROM analyses ORDER BY created_at DESC, rowid DESC LIMIT 10").fetchall()
    return jsonify([{"id": r["id"], "filename": r["filename"], "created_at": r["created_at"],
                     "skills": len(json.loads(r["skills"])), "top_role": (json.loads(r["results"])["roles"] or [{"title": "-"}])[0]["title"]} for r in rows])

@app.route("/api/analysis/<aid>")
def get_analysis(aid):
    r = db().execute("SELECT results FROM analyses WHERE id=?", (aid,)).fetchone()
    return (jsonify(json.loads(r["results"])) if r else (jsonify(error="Not found"), 404))

@app.route("/api/analysis/<aid>", methods=["DELETE"])
def del_analysis(aid):
    con = db(); cur = con.execute("DELETE FROM analyses WHERE id=?", (aid,)); con.commit()
    return jsonify(deleted=cur.rowcount)

@app.route("/api/roles")
def roles():
    return jsonify([dict(r) for r in db().execute("SELECT title,category,min_lpa,max_lpa FROM roles ORDER BY title")])

@app.errorhandler(413)
def too_big(_): return jsonify(error="File too large (max 5 MB)."), 413

init_db()
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=os.environ.get("DEBUG") == "1")