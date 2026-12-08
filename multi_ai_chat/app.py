import os, sqlite3, secrets, threading
from pathlib import Path
from flask import Flask, render_template, request, jsonify
from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.messages import HumanMessage, AIMessage

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / '.env', override=True)
app = Flask(
    __name__,
    static_folder="static",
    template_folder="templates",
    static_url_path="/static"
)

print("Project directory:", ROOT)
print("Static directory:", app.static_folder)
print("CSS exists:", (ROOT / "static" / "style.css").is_file())
print("JS exists:", (ROOT / "static" / "app.js").is_file())

TOKEN = secrets.token_urlsafe(32)
LOCK = threading.Lock()
MODELS = {
    'gemini': (
        'Google Gemini',
        'google_genai',
        'GOOGLE_API_KEY',
        'GEMINI_MODEL',
        'gemini-3.5-flash-lite'
    ),

    'groq': (
        'Groq',
        'groq',
        'GROQ_API_KEY',
        'GROQ_MODEL',
        'openai/gpt-oss-120b'
    ),

    'mistral': (
        'Mistral',
        'mistralai',
        'MISTRAL_API_KEY',
        'MISTRAL_MODEL',
        'mistral-medium-latest'
    ),
}

def db():
    con = sqlite3.connect(ROOT / 'chats.sqlite3')
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    return con

with db() as con:
    con.executescript('''CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY, title TEXT NOT NULL, model TEXT NOT NULL, updated TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE, role TEXT NOT NULL, content TEXT NOT NULL, model TEXT);''')

@app.before_request
def protect():
    if request.path.startswith('/api/') and request.headers.get('X-Local-Token') != TOKEN:
        return jsonify(error='Reload the page to reconnect.'), 403

@app.get('/')
def index():
    return render_template('index.html', token=TOKEN)

@app.get('/api/models')
def models():
    return jsonify([dict(id=k, name=v[0], model=os.getenv(v[3],v[4]), configured=bool(os.getenv(v[2]))) for k,v in MODELS.items()])

@app.get('/api/chats')
def chats():
    with db() as con:
        return jsonify([dict(r) for r in con.execute('SELECT * FROM chats ORDER BY updated DESC,id DESC')])

@app.post('/api/chats')
def create():
    model = (request.get_json(silent=True) or {}).get('model','gemini')
    if model not in MODELS: return jsonify(error='Unknown model'),400
    with db() as con:
        cur=con.execute('INSERT INTO chats(title,model) VALUES (?,?)',('New chat',model))
        return jsonify(id=cur.lastrowid)

@app.route('/api/chats/<int:cid>', methods=['GET','PATCH','DELETE'])
def chat(cid):
    with LOCK, db() as con:
        row=con.execute('SELECT * FROM chats WHERE id=?',(cid,)).fetchone()
        if not row: return jsonify(error='Chat not found'),404
        if request.method=='DELETE':
            con.execute('DELETE FROM chats WHERE id=?',(cid,)); return jsonify(ok=True)
        if request.method=='PATCH':
            data=request.get_json(silent=True) or {}
            model=data.get('model',row['model']); title=str(data.get('title',row['title'])).strip()[:100]
            if model not in MODELS or not title: return jsonify(error='Invalid chat settings'),400
            con.execute('UPDATE chats SET model=?,title=? WHERE id=?',(model,title,cid)); return jsonify(ok=True)
        return jsonify(chat=dict(row),messages=[dict(r) for r in con.execute('SELECT * FROM messages WHERE chat_id=? ORDER BY id',(cid,))])

def extract(response):
    content=response.content
    if isinstance(content,str): return content
    return '\n'.join(b if isinstance(b,str) else b.get('text','') for b in content if isinstance(b,str) or (isinstance(b,dict) and b.get('type')=='text')).strip()

@app.post('/api/chats/<int:cid>/send')
def send(cid):
    data=request.get_json(silent=True) or {}; prompt=str(data.get('message','')).strip(); key=data.get('model')
    if not prompt or len(prompt)>30000 or key not in MODELS: return jsonify(error='Enter a message of up to 30,000 characters and select a model.'),400
    name,provider,env,model_env,default=MODELS[key]; credential=os.getenv(env)
    if not credential: return jsonify(error=f'{env} is missing in .env. Restart the app after updating it.'),400
    with LOCK:
        with db() as con:
            row=con.execute('SELECT * FROM chats WHERE id=?',(cid,)).fetchone()
            if not row: return jsonify(error='Chat not found'),404
            history=con.execute('SELECT role,content FROM messages WHERE chat_id=? ORDER BY id',(cid,)).fetchall()
        messages=[HumanMessage(content=r['content']) if r['role']=='user' else AIMessage(content=r['content']) for r in history]
        messages.append(HumanMessage(content=prompt))
        try:
            model=init_chat_model(os.getenv(model_env,default),model_provider=provider,api_key=credential)
            answer=extract(model.invoke(messages))
            if not answer: return jsonify(error='The model returned no text. Try another prompt or model.'),502
        except Exception as exc:
            # Never expose provider exception strings: they may include credentials.
            status = getattr(exc, "status_code", None)

            if status is None:
                status = getattr(
                    getattr(exc, "response", None),
                    "status_code",
                    None
                )

            label = type(exc).__name__

            print("Provider:", name)
            print("Model:", os.getenv(model_env, default))
            print("HTTP Status:", status)
            print("Error Type:", label)
            if status==401 or 'Authentication' in label: msg='Authentication failed. Check your API key.'
            elif status==429 or 'RateLimit' in label: msg='Rate limit or quota reached. Try another model or try later.'
            elif status==404 or 'NotFound' in label: msg='Model unavailable. Set a supported model ID in .env.'
            else: msg=f'Provider request failed ({label}). Check your connection, model ID and provider account.'
            return jsonify(error=msg),502
        with db() as con:
            title=row['title'] if history or row['title']!='New chat' else prompt[:48]+('…' if len(prompt)>48 else '')
            con.execute('INSERT INTO messages(chat_id,role,content,model) VALUES (?,?,?,?)',(cid,'user',prompt,None))
            con.execute('INSERT INTO messages(chat_id,role,content,model) VALUES (?,?,?,?)',(cid,'assistant',answer,key))
            con.execute('UPDATE chats SET title=?,model=?,updated=CURRENT_TIMESTAMP WHERE id=?',(title,key,cid))
        return jsonify(answer=answer)

if __name__=='__main__':
    app.run(host='127.0.0.1',port=5000,debug=False)
