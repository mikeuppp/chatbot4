# app.py
# Simple Flask chatbot with memory, slot-filling (table booking) and FAQ from faq.json

from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
import re, json, os, ast, traceback, sys
from datetime import datetime

app = Flask(__name__, static_folder="static", template_folder="templates")
CORS(app)

DATA_PATH = "data.json"       # stores sessions & memory
FAQ_PATH = "faq.json"         # your FAQ file
TRANSCRIPTS_DIR = "transcripts"

# ---------- Storage ----------
def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default

def save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)

class Store:
    def __init__(self):
        self.state = load_json(DATA_PATH, {"sessions": {}})
        os.makedirs(TRANSCRIPTS_DIR, exist_ok=True)
    def get_sess(self, sid):
        if sid not in self.state["sessions"]:
            self.state["sessions"][sid] = {
                "memory": {"user_name": None, "facts": {}, "last_intent": None},
                "dialog_state": {}
            }
        return self.state["sessions"][sid]
    def save(self):
        save_json(DATA_PATH, self.state)
    def log(self, sid, role, text):
        ts = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        line = json.dumps({"ts": ts, "role": role, "text": text}, ensure_ascii=False)
        with open(os.path.join(TRANSCRIPTS_DIR, f"{sid}.log"), "a", encoding="utf-8") as f:
            f.write(line + "\n")

store = Store()

def load_faq_items(path):
    # Try standard JSON first
    data = load_json(path, None)
    items = []
    if isinstance(data, list):
        for item in data:
            if not isinstance(item, dict):
                continue
            q = item.get("q") or item.get("question")
            a = item.get("a") or item.get("answer")
            if q and a:
                items.append({"q": q, "a": a})
        if items:
            return items
    # Fallback: line-delimited Python literal dicts (e.g., Amazon QA dataset)
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = ast.literal_eval(line)
                except Exception:
                    continue
                if not isinstance(obj, dict):
                    continue
                q = obj.get("q") or obj.get("question")
                a = obj.get("a") or obj.get("answer")
                if q and a:
                    items.append({"q": q, "a": a})
    except Exception:
        pass
    return items

faq_items = load_faq_items(FAQ_PATH)

# Build a compact inverted index so we don't scan the whole FAQ on every request
def _tokenize(text):
    return re.findall(r"[a-z0-9]+", (text or "").lower())

def build_faq_index(items, per_token_cap=200):
    index = {}
    tokens_by_item = []
    for idx, item in enumerate(items):
        q = item.get("q")
        toks = sorted(set(_tokenize(q)))
        tokens_by_item.append(toks)
        for tok in toks:
            lst = index.setdefault(tok, [])
            if len(lst) < per_token_cap:
                lst.append(idx)
    return index, tokens_by_item

faq_index, faq_items_tokens = build_faq_index(faq_items)

# ---------- Helpers ----------
def match(patterns, text):
    t = text.lower().strip()
    return any(re.search(p, t) for p in patterns)

def extract_name(text):
    # Robust extractor: letters plus optional apostrophes/hyphens
    try:
        m = re.search(r"\b(?:i am|i'm|my name is)\s+([A-Za-z][A-Za-z\-']{0,49})\b", text, flags=re.I)
        return m.group(1) if m else None
    except re.error:
        return None

def extract_booking_info(text):
    people = None
    m = re.search(r"\bfor\s+(\d{1,2})\b", text, flags=re.I)
    if m: people = int(m.group(1))
    time_str = None
    m = re.search(r"\b(\d{1,2}(:\d{2})?\s*(am|pm))\b", text, flags=re.I)
    if m: time_str = m.group(1)
    if not time_str:
        m = re.search(r"\b([01]?\d|2[0-3]):[0-5]\d\b", text)
        if m: time_str = m.group(0)
    date_str = None
    if re.search(r"\btoday\b", text, flags=re.I):
        date_str = "today"
    elif re.search(r"\btomorrow\b", text, flags=re.I):
        date_str = "tomorrow"
    else:
        m = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", text)
        if m: date_str = m.group(1)
    return {"date": date_str, "time": time_str, "people": people}

def simple_faq_lookup(text):
    if not faq_items:
        return None
    query_tokens = sorted(set(_tokenize(text)))
    if not query_tokens:
        return None
    # Gather candidate item indices from inverted index
    candidate_indices = set()
    for tok in query_tokens:
        lst = faq_index.get(tok)
        if lst:
            candidate_indices.update(lst)
    # If nothing in index (all OOV), bail out
    if not candidate_indices:
        return None
    # Score only the candidates
    best_idx = None
    best_score = 0
    query_set = set(query_tokens)
    for idx in candidate_indices:
        q_toks = set(faq_items_tokens[idx])
        score = len(query_set & q_toks)
        if score > best_score:
            best_score = score
            best_idx = idx
    return faq_items[best_idx]["a"] if best_idx is not None and best_score > 0 else None

# ---------- Intent Handlers ----------
def handle_greet(sess, _): 
    name = sess["memory"]["user_name"]
    return f"Hey{', ' + name if name else ''}! How can I help?"

def handle_time(sess, _): 
    return f"It’s {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}."

def handle_date(sess, _): 
    return f"Today is {datetime.now():%A, %B %d, %Y}."

def handle_set_name(sess, text):
    name = extract_name(text)
    if name:
        sess["memory"]["user_name"] = name
        return f"Nice to meet you, {name}! I’ll remember your name."
    return "Got it — what should I call you?"

def handle_remember_color(sess, text):
    m = re.search(r"(?:my favorite color is|i like the color)\s+([A-Za-z]+)", text, flags=re.I)
    if m:
        color = m.group(1)
        sess["memory"]["facts"]["favorite_color"] = color
        return f"Saved. I’ll remember your favorite color is {color}."
    return "Tell me like: “My favorite color is blue.”"

def handle_recall_color(sess, _):
    color = sess["memory"]["facts"].get("favorite_color")
    return f"Your favorite color is {color}." if color else "I don’t have that yet. Tell me: “My favorite color is …”"

RESTAURANT_SLOTS = ["date", "time", "people"]
def handle_book_table(sess, text):
    state = sess.setdefault("dialog_state", {})
    book = state.setdefault("booking", {"active": True, "slots": {"date": None, "time": None, "people": None}})
    info = extract_booking_info(text)
    for k,v in info.items():
        if v and not book["slots"].get(k):
            book["slots"][k] = v
    for slot in RESTAURANT_SLOTS:
        if not book["slots"][slot]:
            prompts = {
                "date": "What date? (today, tomorrow, or 2025-09-30)",
                "time": "What time? (e.g., 7pm or 19:30)",
                "people": "For how many people? (e.g., for 2)"
            }
            return prompts[slot]
    s = book["slots"]
    state.pop("booking", None)
    return f"Booked a table {s['date']} at {s['time']} for {s['people']} people. ✅"

def handle_faq(sess, text):
    ans = simple_faq_lookup(text)
    return ans if ans else "I don’t have an FAQ entry for that yet."

# ---------- Intent Registry ----------
INTENTS = [
    {"patterns":[r"\bhi\b",r"\bhello\b",r"\bhey\b"],"handler":handle_greet},
    {"patterns":[r"time"],"handler":handle_time},
    {"patterns":[r"date"],"handler":handle_date},
    {"patterns":[r"\b(i am|i'm|my name is)\b"],"handler":handle_set_name},
    {"patterns":[r"my favorite color","i like the color"],"handler":handle_remember_color},
    {"patterns":[r"favorite color"],"handler":handle_recall_color},
    {"patterns":[r"book (a )?table","reserve (a )?table"],"handler":handle_book_table},
    {"patterns":[r"faq","what is","how do i","explain"],"handler":handle_faq},
    {"patterns":[r"bye","exit","quit"],"handler":lambda s,t:"Bye! 👋"},
]

def detect_intent(text):
    for i in INTENTS:
        if match(i["patterns"], text):
            return i
    return None

def reply_for(sess, text):
    intent = detect_intent(text)
    if intent:
        sess["memory"]["last_intent"] = intent["handler"].__name__
        return intent["handler"](sess, text)
    if sess.get("dialog_state", {}).get("booking", {}).get("active"):
        return handle_book_table(sess, text)
    ans = simple_faq_lookup(text)
    if ans: return ans
    return "Hmm, I’m not sure I got that. Try: hi / what’s the time / my name is Alice / book a table / FAQ: What is NLP?"

# ---------- Routes ----------
@app.get("/")
def index():
    return render_template("index.html")

@app.post("/chat")
def chat():
    try:
        data = request.get_json(silent=True) or {}
        sid = (data.get("session_id") or "default").strip()
        msg = (data.get("message") or "").strip()
        sess = store.get_sess(sid)
        store.log(sid,"user",msg)
        bot = reply_for(sess,msg)
        store.save()
        store.log(sid,"bot",bot)
        return jsonify({"session_id":sid,"reply":bot,"memory":sess["memory"],"dialog_state":sess.get("dialog_state",{})})
    except Exception as e:
        print("/chat error:", file=sys.stderr)
        print(traceback.format_exc(), file=sys.stderr)
        return jsonify({"error":"chat_failed","detail":str(e)}), 500

@app.post("/reset")
def reset():
    try:
        data = request.get_json(silent=True) or {}
        sid = (data.get("session_id") or "default").strip()
        store.state["sessions"].pop(sid,None)
        store.save()
        return jsonify({"ok":True,"session_id":sid})
    except Exception as e:
        print("/reset error:", file=sys.stderr)
        print(traceback.format_exc(), file=sys.stderr)
        return jsonify({"error":"reset_failed","detail":str(e)}), 500

@app.get("/healthz")
def healthz():
    return jsonify({"ok":True,"time":datetime.utcnow().isoformat()+"Z"})

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False, threaded=False)
