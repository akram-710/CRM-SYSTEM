"""Lightweight local CRM API and static server; standard library only."""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from contextlib import contextmanager
from urllib.parse import urlparse, parse_qs
from pathlib import Path
import json, sqlite3, os, csv, io, urllib.request, urllib.error

ROOT = Path(__file__).resolve().parent
DB = Path(os.getenv('CRM_DB', ROOT / 'crm.sqlite3'))
HOST, PORT = os.getenv('CRM_HOST', '127.0.0.1'), int(os.getenv('CRM_PORT', '8000'))
SCHEMA = {
 'contacts': {'name':'TEXT NOT NULL','email':'TEXT','phone':'TEXT','company':'TEXT','status':'TEXT DEFAULT \'lead\'','source':'TEXT','notes':'TEXT','created_at':'TEXT DEFAULT CURRENT_TIMESTAMP'},
 'companies': {'name':'TEXT NOT NULL','industry':'TEXT','website':'TEXT','phone':'TEXT','address':'TEXT','notes':'TEXT','created_at':'TEXT DEFAULT CURRENT_TIMESTAMP'},
 'deals': {'title':'TEXT NOT NULL','contact':'TEXT','company':'TEXT','value':'REAL DEFAULT 0','stage':'TEXT DEFAULT \'lead\'','expected_close':'TEXT','notes':'TEXT','created_at':'TEXT DEFAULT CURRENT_TIMESTAMP'},
 'tasks': {'title':'TEXT NOT NULL','description':'TEXT','due_date':'TEXT','priority':'TEXT DEFAULT \'medium\'','status':'TEXT DEFAULT \'open\'','related_to':'TEXT','created_at':'TEXT DEFAULT CURRENT_TIMESTAMP'} }
FIELDS = {t:set(s) for t,s in SCHEMA.items()}

def connect():
    con=sqlite3.connect(DB); con.row_factory=sqlite3.Row; return con
@contextmanager
def db():
    con=connect()
    try:
        yield con; con.commit()
    except Exception:
        con.rollback(); raise
    finally: con.close()
def init():
    with db() as c:
        for table, cols in SCHEMA.items():
            c.execute(f"CREATE TABLE IF NOT EXISTS {table} (id INTEGER PRIMARY KEY AUTOINCREMENT, {', '.join(k+' '+v for k,v in cols.items())})")
        c.execute('CREATE TABLE IF NOT EXISTS activities (id INTEGER PRIMARY KEY AUTOINCREMENT, event TEXT NOT NULL, entity TEXT, entity_id INTEGER, details TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP)')
        c.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)')

def log(event, entity=None, entity_id=None, details=''):
    with db() as c: c.execute('INSERT INTO activities(event,entity,entity_id,details) VALUES(?,?,?,?)',(event,entity,entity_id,details))

class Handler(BaseHTTPRequestHandler):
    server_version='NamaaCRM/1.0'
    def send(self, status, payload, content='application/json; charset=utf-8'):
        data=payload if isinstance(payload,bytes) else (json.dumps(payload,ensure_ascii=False).encode() if content.startswith('application/json') else str(payload).encode())
        self.send_response(status); self.send_header('Content-Type',content); self.send_header('Content-Length',str(len(data))); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Cache-Control','no-store' if self.path.startswith('/api') else 'no-cache'); self.end_headers(); self.wfile.write(data)
    def body(self):
        try: return json.loads(self.rfile.read(int(self.headers.get('Content-Length','0'))) or b'{}')
        except (ValueError, json.JSONDecodeError): raise ValueError('Invalid JSON body')
    def do_GET(self):
        p=urlparse(self.path); path=p.path
        if path=='/api/health': return self.send(200,{'status':'ok','database':str(DB),'version':'1.0.0'})
        if path=='/api/dashboard':
            with connect() as c:
                stats={t:c.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in SCHEMA}
                stats['pipeline_value']=c.execute("SELECT COALESCE(SUM(value),0) FROM deals WHERE stage NOT IN ('won','lost')").fetchone()[0]
                stats['open_tasks']=c.execute("SELECT COUNT(*) FROM tasks WHERE status='open'").fetchone()[0]
                stats['recent']= [dict(r) for r in c.execute('SELECT * FROM activities ORDER BY id DESC LIMIT 8')]
                stats['pipeline']=[dict(r) for r in c.execute('SELECT stage,COUNT(*) count,COALESCE(SUM(value),0) value FROM deals GROUP BY stage')]
            return self.send(200,stats)
        if path=='/api/activities':
            with db() as c: return self.send(200,[dict(r) for r in c.execute('SELECT * FROM activities ORDER BY id DESC LIMIT 100')])
        if path=='/api/export':
            out=io.StringIO(); writer=csv.writer(out); writer.writerow(['resource','id','name_or_title','email','phone','company','status_or_stage','value','created_at'])
            with db() as c:
                for table in SCHEMA:
                    for row in c.execute(f'SELECT * FROM {table}'):
                        d=dict(row); writer.writerow([table,d.get('id'),d.get('name') or d.get('title'),d.get('email'),d.get('phone'),d.get('company'),d.get('status') or d.get('stage'),d.get('value'),d.get('created_at')])
            return self.send(200,'\ufeff'+out.getvalue(),'text/csv; charset=utf-8')
        if path.startswith('/api/'):
            parts=path.strip('/').split('/'); table=parts[1]
            if table not in SCHEMA: return self.send(404,{'error':'Unknown resource'})
            params=parse_qs(p.query); q=params.get('q',[''])[0]; where=''; args=[]
            if q:
                where=' WHERE '+' OR '.join(f"CAST({f} AS TEXT) LIKE ?" for f in FIELDS[table] if f!='created_at'); args=[f'%{q}%' for f in FIELDS[table] if f!='created_at']
            with db() as c:
                if len(parts)>2:
                    row=c.execute(f'SELECT * FROM {table} WHERE id=?',(parts[2],)).fetchone()
                    return self.send(200,dict(row)) if row else self.send(404,{'error':'Not found'})
                rows=c.execute(f'SELECT * FROM {table}{where} ORDER BY id DESC LIMIT 500',args).fetchall()
            return self.send(200,[dict(r) for r in rows])
        candidate=(ROOT/'index.html') if path=='/' else (ROOT/path.lstrip('/'))
        try:
            candidate.resolve().relative_to(ROOT.resolve())
            if not candidate.is_file(): raise FileNotFoundError
            typ='text/html; charset=utf-8' if candidate.suffix=='.html' else 'text/css; charset=utf-8' if candidate.suffix=='.css' else 'text/javascript; charset=utf-8' if candidate.suffix=='.js' else 'application/octet-stream'
            return self.send(200,candidate.read_bytes(),typ)
        except (ValueError,FileNotFoundError): return self.send(404,{'error':'Not found'})
    def do_POST(self):
        path=urlparse(self.path).path
        if path=='/api/automation/test':
            url=os.getenv('N8N_WEBHOOK_URL','')
            if not url: return self.send(400,{'error':'Set N8N_WEBHOOK_URL in .env to activate n8n integration'})
            return self.webhook(url,{'event':'crm.test','data':{'message':'Namaa CRM connected'}})
        if path=='/api/automation/webhook':
            try: data=self.body(); url=data.pop('url','')
            except ValueError as e: return self.send(400,{'error':str(e)})
            if not url.startswith(('http://','https://')): return self.send(400,{'error':'Webhook URL must use http or https'})
            return self.webhook(url,data)
        parts=path.strip('/').split('/'); table=parts[1] if len(parts)>1 else ''
        if table not in SCHEMA: return self.send(404,{'error':'Unknown resource'})
        try: data=self.body()
        except ValueError as e: return self.send(400,{'error':str(e)})
        data={k:v for k,v in data.items() if k in FIELDS[table]}
        if not data.get('name') and not data.get('title'): return self.send(400,{'error':'Name or title is required'})
        cols=list(data); vals=[data[k] for k in cols]
        with db() as c:
            cur=c.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",vals); ident=cur.lastrowid
            row=dict(c.execute(f'SELECT * FROM {table} WHERE id=?',(ident,)).fetchone())
        log('created',table,ident,json.dumps(row,ensure_ascii=False)); self.emit({'event':f'{table}.created','data':row})
        return self.send(201,row)
    def do_PUT(self):
        parts=urlparse(self.path).path.strip('/').split('/'); table=parts[1] if len(parts)>1 else ''
        if table not in SCHEMA or len(parts)<3: return self.send(404,{'error':'Unknown resource'})
        try: data=self.body()
        except ValueError as e: return self.send(400,{'error':str(e)})
        data={k:v for k,v in data.items() if k in FIELDS[table]}
        if not data: return self.send(400,{'error':'No valid fields'})
        with db() as c:
            cur=c.execute(f"UPDATE {table} SET {','.join(k+'=?' for k in data)} WHERE id=?",[*data.values(),parts[2]])
            if not cur.rowcount: return self.send(404,{'error':'Not found'})
            row=dict(c.execute(f'SELECT * FROM {table} WHERE id=?',(parts[2],)).fetchone())
        log('updated',table,row['id']); self.emit({'event':f'{table}.updated','data':row}); return self.send(200,row)
    def do_DELETE(self):
        parts=urlparse(self.path).path.strip('/').split('/'); table=parts[1] if len(parts)>1 else ''
        if table not in SCHEMA or len(parts)<3: return self.send(404,{'error':'Unknown resource'})
        with db() as c: cur=c.execute(f'DELETE FROM {table} WHERE id=?',(parts[2],))
        if not cur.rowcount: return self.send(404,{'error':'Not found'})
        log('deleted',table,int(parts[2])); self.emit({'event':f'{table}.deleted','data':{'id':int(parts[2])}}); return self.send(200,{'deleted':True})
    def emit(self,payload):
        url=os.getenv('N8N_WEBHOOK_URL','')
        if url: self.webhook(url,payload,quiet=True)
    def webhook(self,url,payload,quiet=False):
        try:
            req=urllib.request.Request(url,data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'},method='POST')
            with urllib.request.urlopen(req,timeout=5) as r: result={'delivered':True,'status':r.status}
        except Exception as e: result={'delivered':False,'error':str(e)}
        if not quiet: self.send(200 if result['delivered'] else 502,result)
    def log_message(self,fmt,*args): print('%s - %s' %(self.log_date_time_string(),fmt%args))

if __name__=='__main__':
    init(); print(f'Namaa CRM running at http://{HOST}:{PORT} | SQLite: {DB}')
    ThreadingHTTPServer((HOST,PORT),Handler).serve_forever()
