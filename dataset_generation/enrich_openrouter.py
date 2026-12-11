"""Resumable two-call OpenRouter enrichment with crash-safe SQLite state."""
from __future__ import annotations
import argparse, csv, hashlib, json, logging, os, random, signal, sqlite3, sys, threading, time
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any
import requests

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dataset_generation.enrich_sapsam import DESCRIPTION_PROMPT, TEXT_IMPROVEMENT_PROMPT, apply_text_improvements, parse_json_response
from dataset_generation.enrich_worfbench import WORFBENCH_DESCRIPTION_PROMPT, WORFBENCH_TEXT_IMPROVEMENT_PROMPT
from dataset_generation.enrich_sopbench import SOPBENCH_DESCRIPTION_PROMPT, SOPBENCH_TEXT_IMPROVEMENT_PROMPT

DEFAULT_INPUT=Path("dataset preparation/sapsam_sysmlv2.csv"); DEFAULT_OUTPUT=Path("dataset preparation/processed_workflows.csv"); DEFAULT_STATE=Path("dataset preparation/run_state.sqlite"); DEFAULT_LOG=Path("dataset preparation/run.log")
DEFAULT_TIMEOUT=1800; DEFAULT_API_RETRIES=5; DEFAULT_WORKFLOW_ATTEMPTS=3; DEFAULT_CONCURRENCY=1; STALE_SECONDS=1800
CALL1_MAX_TOKENS=8192; CALL2_MAX_TOKENS=4096
TEMPERATURE=0.0; STOP=threading.Event(); CLIENTS=threading.local(); SCHEMA_VERSION="2"

def now(): return datetime.now(timezone.utc).isoformat()
def sha(value: str) -> str: return hashlib.sha256(value.encode("utf-8")).hexdigest()
def load_rows(path: Path):
    csv.field_size_limit(sys.maxsize)
    with path.open(newline="", encoding="utf-8") as f:
        reader=csv.DictReader(f)
        if not reader.fieldnames or "sysml_model" not in reader.fieldnames: raise ValueError("Input CSV must contain sysml_model")
        rows=list(reader); fields=list(reader.fieldnames)
    seen=set()
    for row in rows:
        raw=row.get("origin", "").strip() or sha(json.dumps({k:row.get(k,"") for k in fields}, sort_keys=True, ensure_ascii=False))[:24]
        ident=raw if raw not in seen else sha(raw+"\0"+row.get("sysml_model", ""))[:32]
        if ident in seen: raise ValueError(f"Duplicate deterministic workflow ID: {ident}")
        seen.add(ident); row["_workflow_id"]=ident
    return fields, rows

def dataset_fingerprint(rows): return sha("\n".join(json.dumps({k:v for k,v in r.items() if k!="_workflow_id"}, sort_keys=True, ensure_ascii=False, separators=(",",":")) for r in rows))
def prompt_fingerprint(): return sha(TEXT_IMPROVEMENT_PROMPT+"\0"+DESCRIPTION_PROMPT)

CONTEXT_CHARS = 300
JSON_RETRY_REMINDER = "\n\nReminder: your previous reply was not valid JSON. Return one valid JSON object only, with all quotes and backslashes inside strings escaped.\n"

def select_prompts(dataset, input_path):
    if dataset.casefold() == "sopbench" or input_path.stem.casefold().startswith("sopbench"):
        return SOPBENCH_TEXT_IMPROVEMENT_PROMPT, SOPBENCH_DESCRIPTION_PROMPT
    if dataset.casefold() == "worfbench" or input_path.stem.casefold().startswith("worfbench"):
        return WORFBENCH_TEXT_IMPROVEMENT_PROMPT, WORFBENCH_DESCRIPTION_PROMPT
    return TEXT_IMPROVEMENT_PROMPT, DESCRIPTION_PROMPT

def connect(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db=sqlite3.connect(path, timeout=30, isolation_level=None)
    db.row_factory=sqlite3.Row; db.execute("PRAGMA journal_mode=WAL"); db.execute("PRAGMA synchronous=FULL"); db.execute("PRAGMA busy_timeout=30000"); db.execute("PRAGMA foreign_keys=ON")
    return db

def init_db(db):
    db.execute("""CREATE TABLE IF NOT EXISTS workflow_state (
      workflow_id TEXT PRIMARY KEY,dataset TEXT NOT NULL,source_row_json TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'pending',
      workflow_attempts INTEGER NOT NULL DEFAULT 0,started_at TEXT,completed_at TEXT,last_error TEXT,failed_at TEXT,failed_metadata TEXT,worker_id TEXT,
      call1_completed INTEGER NOT NULL DEFAULT 0,call1_result TEXT,improved_sysml TEXT,call1_input_tokens INTEGER,call1_cached_input_tokens INTEGER,call1_output_tokens INTEGER,call1_total_tokens INTEGER,call1_cost REAL,call1_duration REAL,call1_api_retries INTEGER NOT NULL DEFAULT 0,call1_finish_reason TEXT,call1_max_tokens INTEGER,call1_provider TEXT,
      call2_completed INTEGER NOT NULL DEFAULT 0,detailed_description TEXT,call2_input_tokens INTEGER,call2_output_tokens INTEGER,call2_cached_input_tokens INTEGER,call2_total_tokens INTEGER,call2_cost REAL,call2_duration REAL,call2_api_retries INTEGER NOT NULL DEFAULT 0,call2_finish_reason TEXT,call2_max_tokens INTEGER,call2_provider TEXT,
      total_duration REAL,total_input_tokens INTEGER,total_output_tokens INTEGER,total_tokens INTEGER,total_cost REAL,model TEXT,provider TEXT,updated_at TEXT NOT NULL)""")
    db.execute("CREATE TABLE IF NOT EXISTS run_metadata (key TEXT PRIMARY KEY,value TEXT NOT NULL)")
    db.execute("CREATE INDEX IF NOT EXISTS workflow_status_idx ON workflow_state(status)")
    existing={r[1] for r in db.execute("PRAGMA table_info(workflow_state)")}
    additions={"workflow_attempts":"INTEGER NOT NULL DEFAULT 0","failed_at":"TEXT","failed_metadata":"TEXT","call1_cached_input_tokens":"INTEGER","call1_cost":"REAL","call2_cost":"REAL","call2_cached_input_tokens":"INTEGER","total_input_tokens":"INTEGER","total_output_tokens":"INTEGER","total_tokens":"INTEGER","total_cost":"REAL","call1_api_retries":"INTEGER NOT NULL DEFAULT 0","call2_api_retries":"INTEGER NOT NULL DEFAULT 0","call1_finish_reason":"TEXT","call1_max_tokens":"INTEGER","call1_provider":"TEXT","call2_finish_reason":"TEXT","call2_max_tokens":"INTEGER","call2_provider":"TEXT"}
    for col,typ in additions.items():
        if col not in existing: db.execute(f"ALTER TABLE workflow_state ADD COLUMN {col} {typ}")

def metadata(db, config, fingerprint, prompt1, prompt2):
    expected={"schema_version":SCHEMA_VERSION,"dataset_fingerprint":fingerprint,
              "prompt1_hash":sha(prompt1),"prompt2_hash":sha(prompt2),
              "generation_identity":json.dumps(config,sort_keys=True)}
    current={r[0]:r[1] for r in db.execute("SELECT key,value FROM run_metadata")}
    if current:
        for key in expected:
            if current.get(key)!=expected[key]: raise RuntimeError(f"Run metadata mismatch for {key}; use a new --state or matching configuration")
    else:
        db.executemany("INSERT INTO run_metadata(key,value) VALUES (?,?)", expected.items())

def metadata_check(db, config, fingerprint, prompt1, prompt2):
    current={r[0]:r[1] for r in db.execute("SELECT key,value FROM run_metadata")}
    expected={"schema_version":SCHEMA_VERSION,"dataset_fingerprint":fingerprint,
              "prompt1_hash":sha(prompt1),"prompt2_hash":sha(prompt2),
              "generation_identity":json.dumps(config,sort_keys=True)}
    return current, all(current.get(k)==v for k,v in expected.items())

def read_only_db(path):
    if not path.exists(): return None
    db=sqlite3.connect(f"file:{path}?mode=ro",uri=True); db.row_factory=sqlite3.Row; return db

def seed_db(db, rows, dataset):
    for row in rows: db.execute("INSERT OR IGNORE INTO workflow_state(workflow_id,dataset,source_row_json,updated_at) VALUES (?,?,?,?)",(row["_workflow_id"],dataset,json.dumps(row,ensure_ascii=False),now()))

def reconcile_finished(db):
    rows=db.execute("SELECT workflow_id FROM workflow_state WHERE call2_completed=1 AND status!='completed'").fetchall()
    for r in rows: db.execute("UPDATE workflow_state SET status='completed',completed_at=COALESCE(completed_at,?),updated_at=? WHERE workflow_id=?",(now(),now(),r["workflow_id"]))
    return len(rows)
def reset_stale(db):
    cutoff=time.time()-STALE_SECONDS; n=0
    for r in db.execute("SELECT workflow_id,started_at FROM workflow_state WHERE status='processing'"):
        try: old=datetime.fromisoformat(r["started_at"]).timestamp()
        except (TypeError,ValueError): old=0
        if old<cutoff: db.execute("UPDATE workflow_state SET status='pending',worker_id=NULL,started_at=NULL,updated_at=? WHERE workflow_id=?",(now(),r["workflow_id"])); n+=1
    return n
def claim(db, worker, limit):
    if limit is not None and limit<=0:return None
    db.execute("BEGIN IMMEDIATE")
    row=db.execute("SELECT * FROM workflow_state WHERE status='pending' ORDER BY rowid LIMIT 1").fetchone()
    if row:
        db.execute("UPDATE workflow_state SET status='processing',workflow_attempts=workflow_attempts+1,started_at=?,worker_id=?,updated_at=? WHERE workflow_id=? AND status='pending'",(now(),worker,now(),row["workflow_id"]))
        row=db.execute("SELECT * FROM workflow_state WHERE workflow_id=?", (row["workflow_id"],)).fetchone()
    db.execute("COMMIT"); return row

def update(db, wid, **fields):
    fields["updated_at"]=now(); db.execute(f"UPDATE workflow_state SET {', '.join(k+'=?' for k in fields)} WHERE workflow_id=?",(*fields.values(),wid))

def summary(db): return {r["status"]:r["count"] for r in db.execute("SELECT status,COUNT(*) count FROM workflow_state GROUP BY status")}
def accounting_summary(db):
    row=db.execute("""SELECT
      COALESCE(SUM(call1_input_tokens),0)+COALESCE(SUM(call2_input_tokens),0) input_tokens,
      COALESCE(SUM(call1_output_tokens),0)+COALESCE(SUM(call2_output_tokens),0) output_tokens,
      COALESCE(SUM(call1_total_tokens),0)+COALESCE(SUM(call2_total_tokens),0) total_tokens,
      SUM(call1_cost)+SUM(call2_cost) total_cost,
      COALESCE(SUM(call1_api_retries+call2_api_retries),0) api_retries
      FROM workflow_state""").fetchone()
    return dict(row)

class OpenRouterClient:
    def __init__(self,model,provider,timeout):
        if not os.environ.get("OPENROUTER_API_KEY"): raise RuntimeError("OPENROUTER_API_KEY is not set")
        self.model=model; self.provider=provider; self.timeout=timeout; self.session=requests.Session(); self.session.headers.update({"Authorization":"Bearer "+os.environ["OPENROUTER_API_KEY"],"Content-Type":"application/json","HTTP-Referer":"https://github.com/","X-Title":"SysML workflow enrichment"})
    def generate(self,prompt,max_tokens,log=None,wid=None,num=None):
        body={"model":self.model,"messages":[{"role":"user","content":prompt}],"temperature":TEMPERATURE,"max_tokens":max_tokens,"reasoning_effort":"none","stream":False}
        if self.provider: body["provider"]={"order":[self.provider],"allow_fallbacks":False}
        r=self.session.post("https://openrouter.ai/api/v1/chat/completions",json=body,timeout=self.timeout)
        if r.status_code>=400: e=requests.HTTPError(f"HTTP {r.status_code}: {r.text[:500]}"); e.response=r; raise e
        p=r.json(); u=p.get("usage") or {}; m=(p.get("choices") or [{}])[0].get("message") or {}
        details=u.get("prompt_tokens_details") or u.get("input_token_details") or {}
        completion_details=u.get("completion_tokens_details") or u.get("output_tokens_details") or {}
        finish_reason=(p.get("choices") or [{}])[0].get("finish_reason")
        completion_tokens=u.get("completion_tokens",u.get("output_tokens"))
        reasoning_tokens=completion_details.get("reasoning_tokens")
        visible_tokens=(completion_tokens-reasoning_tokens if completion_tokens is not None and reasoning_tokens is not None else completion_tokens)
        content=m.get("content")
        if not isinstance(content,str):
            if log is not None:
                log.warning("%s call=%s empty_message_content finish_reason=%s message_keys=%s usage=%s provider=%s has_reasoning=%s has_reasoning_content=%s",
                            wid,num,finish_reason,
                            sorted(m.keys()),u,p.get("provider"),
                            "reasoning" in m,"reasoning_content" in m)
            raise ValueError("OpenRouter response contained no text content")
        if log is not None:
            log.info("%s call=%s finish_reason=%s completion_tokens=%s reasoning_tokens=%s visible_content_tokens=%s max_tokens=%s actual_provider=%s",
                     wid,num,finish_reason,completion_tokens,reasoning_tokens,visible_tokens,max_tokens,p.get("provider") or p.get("model"))
        return {"text":content,"finish_reason":finish_reason,"max_tokens":max_tokens,"input_tokens":u.get("prompt_tokens",u.get("input_tokens")),"cached_input_tokens":details.get("cached_tokens",details.get("cache_read_tokens")),"output_tokens":completion_tokens,"reasoning_tokens":reasoning_tokens,"visible_content_tokens":visible_tokens,"total_tokens":u.get("total_tokens"),"cost":u.get("cost",p.get("cost")),"provider":p.get("provider") or p.get("model"),"raw":p}

def client_for(args):
    c=getattr(CLIENTS,"client",None)
    if c is None: c=OpenRouterClient(args.model,args.provider,args.timeout); CLIENTS.client=c
    return c
def retryable(e):
    if isinstance(e,(requests.Timeout,requests.ConnectionError)): return True
    r=getattr(e,"response",None); return bool(r is not None and r.status_code in {408,429,500,502,503,504})
def call_with_retry(client,prompt,retries,log,wid,num,workflow_attempt,model,requested_provider):
    api_retries=0
    initial_limit=CALL1_MAX_TOKENS if num==1 else CALL2_MAX_TOKENS
    for attempt in range(retries+1):
        started=time.perf_counter()
        try:
            result=client.generate(prompt,initial_limit,log,wid,num)
            duration=time.perf_counter()-started
            log.info("%s call=%s workflow_attempt=%s api_attempt=%s model=%s requested_provider=%s actual_provider=%s duration=%.3f input_tokens=%s completion_tokens=%s reasoning_tokens=%s visible_content_tokens=%s finish_reason=%s max_tokens=%s status=success",
                     wid,num,workflow_attempt,attempt+1,model,requested_provider or "auto",result.get("provider"),duration,result.get("input_tokens"),result.get("output_tokens"),result.get("reasoning_tokens"),result.get("visible_content_tokens"),result.get("finish_reason"),result.get("max_tokens"))
            return result,duration,api_retries
        except Exception as e:
            if attempt>=retries or not retryable(e):
                response=getattr(e,"response",None); status=response.status_code if response is not None else None
                log.error("%s call=%s workflow_attempt=%s api_attempt=%s model=%s requested_provider=%s http_status=%s status=failed error=%s",wid,num,workflow_attempt,attempt+1,model,requested_provider or "auto",status,e); raise
            api_retries+=1; response=getattr(e,"response",None); ra=response.headers.get("Retry-After") if response is not None else None
            delay=float(ra) if ra else min(60,2**attempt)+random.random(); response=getattr(e,"response",None); status=response.status_code if response is not None else None
            log.warning("%s call=%s workflow_attempt=%s api_attempt=%s http_status=%s retry_delay=%.2f error=%s",wid,num,workflow_attempt,attempt+1,status,delay,e); time.sleep(delay)
    raise AssertionError

def priced(result,args):
    cost=result.get("cost")
    if cost is not None:return float(cost)
    cached_price=args.cached_input_price if args.cached_input_price is not None else args.input_price
    if args.input_price or args.output_price or cached_price:
        uncached=(result.get("input_tokens") or 0)-(result.get("cached_input_tokens") or 0)
        return (max(0,uncached)*args.input_price+(result.get("cached_input_tokens") or 0)*cached_price+(result.get("output_tokens") or 0)*args.output_price)/1_000_000
    return None

def process_job(state_path,row,args,log):
    db=connect(Path(state_path)); wid=row["workflow_id"]; source=json.loads(row["source_row_json"]); started=time.perf_counter(); call1=None; raw_call1=None
    try:
        if row["call2_completed"]:
            return wid, None
        if row["call1_completed"]: improved=row["improved_sysml"]
        else:
            prompt1_text=args.prompt1.format(sysml=source["sysml_model"],context=(source.get("user_prompt") or "").strip()[:CONTEXT_CHARS])
            if row["workflow_attempts"]>1: prompt1_text+=JSON_RETRY_REMINDER
            c1,d1,r1=call_with_retry(client_for(args),prompt1_text,args.api_retries,log,wid,1,row["workflow_attempts"],args.model,args.provider); raw_call1=c1["text"]; improved=apply_text_improvements(source["sysml_model"],parse_json_response(c1["text"])); update(db,wid,call1_completed=1,call1_result=c1["text"],improved_sysml=improved,call1_input_tokens=c1.get("input_tokens"),call1_cached_input_tokens=c1.get("cached_input_tokens"),call1_output_tokens=c1.get("output_tokens"),call1_total_tokens=c1.get("total_tokens"),call1_cost=priced(c1,args),call1_duration=d1,call1_api_retries=r1,call1_finish_reason=c1.get("finish_reason"),call1_max_tokens=c1.get("max_tokens"),call1_provider=c1.get("provider"),model=args.model,provider=c1.get("provider"))
        c2,d2,r2=call_with_retry(client_for(args),args.prompt2.format(sysml=improved),args.api_retries,log,wid,2,row["workflow_attempts"],args.model,args.provider); desc=c2["text"].strip()
        if not desc: raise ValueError("Call 2 returned an empty description")
        c1_tokens=(row["call1_total_tokens"] or 0) if row["call1_completed"] else (c1.get("total_tokens") or 0); c1_in=(row["call1_input_tokens"] or 0) if row["call1_completed"] else (c1.get("input_tokens") or 0); c1_out=(row["call1_output_tokens"] or 0) if row["call1_completed"] else (c1.get("output_tokens") or 0); c1_cost=(row["call1_cost"] or 0) if row["call1_completed"] else priced(c1,args)
        c2_cost=priced(c2,args)
        call1_duration = row["call1_duration"] if row["call1_completed"] else d1
        update(db,wid,call2_completed=1,detailed_description=desc,call2_input_tokens=c2.get("input_tokens"),call2_cached_input_tokens=c2.get("cached_input_tokens"),call2_output_tokens=c2.get("output_tokens"),call2_total_tokens=c2.get("total_tokens"),call2_cost=c2_cost,call2_duration=d2,call2_api_retries=r2,call2_finish_reason=c2.get("finish_reason"),call2_max_tokens=c2.get("max_tokens"),call2_provider=c2.get("provider"),total_duration=(call1_duration or 0)+d2,total_input_tokens=c1_in+(c2.get("input_tokens") or 0),total_output_tokens=c1_out+(c2.get("output_tokens") or 0),total_tokens=c1_tokens+(c2.get("total_tokens") or 0),total_cost=(c1_cost+c2_cost) if c1_cost is not None and c2_cost is not None else None,provider=c2.get("provider"),model=args.model)
        return wid,None
    except Exception as e:
        attempts=row["workflow_attempts"]; terminal=attempts>=args.workflow_attempts
        response=getattr(e,"response",None)
        update(db,wid,status="failed" if terminal else "pending",last_error=str(e),failed_at=now(),failed_metadata=json.dumps({"failed_call":2 if row["call1_completed"] or call1 else 1,"http_status":response.status_code if response is not None else None,"error":str(e),"workflow_attempt":attempts,"timestamp":now(),"raw_call1_response":raw_call1}))
        return wid,e
    finally: db.close()

def export_completed(db,path,fields):
    path.parent.mkdir(parents=True,exist_ok=True); tmp=path.with_name(path.name+f".{os.getpid()}.tmp")
    rows=db.execute("SELECT * FROM workflow_state WHERE status='completed' ORDER BY rowid").fetchall()
    with tmp.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction="ignore"); w.writeheader()
        for s in rows:
            out=json.loads(s["source_row_json"]); out.update(sysml_model=s["improved_sysml"],detailed_description=s["detailed_description"]); w.writerow(out)
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp,path)

def setup_log(path):
    path.parent.mkdir(parents=True,exist_ok=True); log=logging.getLogger("openrouter-enrichment"); log.setLevel(logging.INFO); log.handlers.clear(); h=RotatingFileHandler(path,maxBytes=10_000_000,backupCount=5,encoding="utf-8"); h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s")); log.addHandler(h); return log

def main():
    p=argparse.ArgumentParser(); p.add_argument("--input",type=Path,default=DEFAULT_INPUT); p.add_argument("--output",type=Path,default=DEFAULT_OUTPUT); p.add_argument("--state",type=Path,default=DEFAULT_STATE); p.add_argument("--log",type=Path,default=DEFAULT_LOG); p.add_argument("--dataset",default="SAP-SAM"); p.add_argument("--model",default=os.getenv("OPENROUTER_MODEL", "")); p.add_argument("--provider",default=os.getenv("OPENROUTER_PROVIDER") or None); p.add_argument("--concurrency",type=int,default=int(os.getenv("CONCURRENCY",DEFAULT_CONCURRENCY))); p.add_argument("--timeout",type=int,default=int(os.getenv("REQUEST_TIMEOUT",DEFAULT_TIMEOUT))); p.add_argument("--api-retries", "--retries",dest="api_retries",type=int,default=int(os.getenv("MAX_API_RETRIES",DEFAULT_API_RETRIES))); p.add_argument("--workflow-attempts",type=int,default=DEFAULT_WORKFLOW_ATTEMPTS); p.add_argument("--input-price",type=float,default=float(os.getenv("INPUT_PRICE_PER_MILLION","0"))); p.add_argument("--output-price",type=float,default=float(os.getenv("OUTPUT_PRICE_PER_MILLION","0"))); p.add_argument("--cached-input-price",type=float,default=None if not os.getenv("CACHED_INPUT_PRICE_PER_MILLION") else float(os.getenv("CACHED_INPUT_PRICE_PER_MILLION"))); p.add_argument("--limit",type=int); p.add_argument("--export-every",type=int,default=500); p.add_argument("--summary-every",type=float,default=30); p.add_argument("--retry-failed",action="store_true"); p.add_argument("--dry-run",action="store_true"); args=p.parse_args()
    if args.concurrency<1 or args.api_retries<0 or args.workflow_attempts<1 or args.export_every<1: p.error("concurrency, workflow-attempts and export-every must be positive; api-retries cannot be negative")
    if not args.model and not args.dry_run:p.error("--model or OPENROUTER_MODEL is required")
    fields,rows=load_rows(args.input); fields += [x for x in ["detailed_description"] if x not in fields]
    if args.dry_run:
        args.prompt1,args.prompt2 = select_prompts(args.dataset,args.input)
        fingerprint=dataset_fingerprint(rows); config={"dataset":args.dataset,"model":args.model,"provider":args.provider or "auto","temperature":TEMPERATURE,"call1_max_tokens":CALL1_MAX_TOKENS,"call2_max_tokens":CALL2_MAX_TOKENS}
        ro=read_only_db(args.state); counts={"completed":0,"pending":len(rows),"processing":0,"failed":0}; stored_model=stored_provider="<none>"; compatible=True
        if ro:
            try:
                counts.update(summary(ro)); current,compatible=metadata_check(ro,config,fingerprint,args.prompt1,args.prompt2)
                stored_model=json.loads(current.get("generation_identity","{}")).get("model","<none>")
                stored_provider=json.loads(current.get("generation_identity","{}")).get("provider","<none>")
            finally: ro.close()
        print(f"OPENROUTER ENRICHMENT\nDataset: {args.dataset}\nModel: {args.model or '<not configured>'}\nProvider: {args.provider or 'auto'}\nTotal workflows: {len(rows)}\nCompleted: {counts.get('completed',0)}\nPending: {counts.get('pending',0)}\nProcessing: {counts.get('processing',0)}\nFailed: {counts.get('failed',0)}\nStored model/provider: {stored_model} / {stored_provider}\nConfiguration compatible: {'yes' if compatible else 'no'}\nDataset fingerprint: {fingerprint}"); return
    args.prompt1,args.prompt2 = select_prompts(args.dataset,args.input)
    db=connect(args.state); init_db(db); config={"dataset":args.dataset,"model":args.model,"provider":args.provider or "auto","temperature":TEMPERATURE,"call1_max_tokens":CALL1_MAX_TOKENS,"call2_max_tokens":CALL2_MAX_TOKENS}
    metadata(db,config,dataset_fingerprint(rows),args.prompt1,args.prompt2); seed_db(db,rows,args.dataset)
    reconciled=reconcile_finished(db)
    if reconciled and args.output.exists():
        export_completed(db,args.output,fields)
    reset_stale(db)
    if args.retry_failed: db.execute("UPDATE workflow_state SET status='pending',workflow_attempts=0,last_error=NULL,failed_at=NULL,failed_metadata=NULL,updated_at=? WHERE status='failed'",(now(),))
    log=setup_log(args.log); print(f"OPENROUTER ENRICHMENT\nDataset: {args.dataset}\nModel: {args.model}\nProvider: {args.provider or 'auto'}\nConcurrency: {args.concurrency}\nTotal workflows: {len(rows)}\nState: {summary(db)}",flush=True)
    claimed_count=completed=failed_this_run=0; completed_since_export=0; last_summary=time.monotonic(); run_started=time.monotonic(); completion_times=[]; futures={}
    try:
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            while futures or (not STOP.is_set() and (args.limit is None or claimed_count<args.limit)):
                while not STOP.is_set() and len(futures)<args.concurrency and (args.limit is None or claimed_count<args.limit):
                    row=claim(db,f"worker-{claimed_count%args.concurrency}",args.limit-claimed_count if args.limit is not None else None)
                    if not row: break
                    claimed_count+=1; futures[pool.submit(process_job,str(args.state),row,args,log)]=row["workflow_id"]
                if not futures: break
                done,_=wait(tuple(futures),timeout=1,return_when=FIRST_COMPLETED)
                for f in done:
                    wid=futures.pop(f); wid,error=f.result();
                    if error:
                        failed_this_run+=1; state=db.execute("SELECT workflow_attempts FROM workflow_state WHERE workflow_id=?",(wid,)).fetchone()
                        print(f"[FAILED] {wid} | attempt={state['workflow_attempts'] if state else '?'} | {str(error)[:200]}",flush=True)
                    else:
                        update(db,wid,status="completed",completed_at=now()); completed+=1; completed_since_export+=1; completion_times.append(time.monotonic())
                        state=db.execute("SELECT total_duration,total_input_tokens,total_output_tokens,call1_input_tokens,call1_output_tokens,call1_finish_reason,call1_max_tokens,call1_duration,call1_provider,call2_input_tokens,call2_output_tokens,call2_finish_reason,call2_max_tokens,call2_duration,call2_provider FROM workflow_state WHERE workflow_id=?",(wid,)).fetchone()
                        elapsed=time.monotonic()-run_started; status=summary(db); global_completed=status.get("completed",0); window=min(300.0,elapsed); recent=[t for t in completion_times if t>=time.monotonic()-window]; rate=len(recent)/window*3600 if recent and window>0 else (completed/elapsed*3600 if completed and elapsed>0 else 0)
                        remaining=status.get("pending",0)+status.get("processing",0); eta=remaining/rate*3600 if rate else 0
                        print(f"[{global_completed}/{len(rows)} | {global_completed/len(rows)*100:.1f}%] ✓ {wid} | {state['total_duration'] or 0:.1f}s | in={state['total_input_tokens'] or 0} out={state['total_output_tokens'] or 0} | {rate:.0f} workflows/h | ETA {time.strftime('%H:%M:%S',time.gmtime(eta))}",flush=True)
                        print(f"  Call 1: in={state['call1_input_tokens']} out={state['call1_output_tokens']} finish={state['call1_finish_reason']} max_tokens={state['call1_max_tokens']} duration={state['call1_duration'] or 0:.1f}s provider={state['call1_provider']}",flush=True)
                        print(f"  Call 2: in={state['call2_input_tokens']} out={state['call2_output_tokens']} finish={state['call2_finish_reason']} max_tokens={state['call2_max_tokens']} duration={state['call2_duration'] or 0:.1f}s provider={state['call2_provider']}",flush=True)
                        if completed_since_export>=args.export_every: export_completed(db,args.output,fields); completed_since_export=0
                if time.monotonic()-last_summary>=args.summary_every:
                    s=summary(db); elapsed=time.monotonic()-run_started; window=min(300.0,elapsed); recent=[t for t in completion_times if t>=time.monotonic()-window]; rate=len(recent)/window*3600 if recent and window>0 else (completed/elapsed*3600 if completed and elapsed>0 else 0); pending=s.get("pending",0); eta=(pending+s.get("processing",0))/rate*3600 if rate else 0; acct=accounting_summary(db)
                    print("-"*70+f"\nProgress: {s.get('completed',0)}/{len(rows)} ({s.get('completed',0)/len(rows)*100:.1f}%)\nCompleted this run: {completed}\nFailed this run: {failed_this_run}\nPending: {pending}\nActive workers: {s.get('processing',0)}\nElapsed: {time.strftime('%H:%M:%S',time.gmtime(elapsed))}\nRecent throughput: {rate:.0f} workflows/hour\nAverage workflow time: {(elapsed/completed if completed else 0):.1f} s\nETA: {time.strftime('%H:%M:%S',time.gmtime(eta))}\nInput tokens: {acct['input_tokens']}\nOutput tokens: {acct['output_tokens']}\nTotal tokens: {acct['total_tokens']}\nCost: {acct['total_cost'] if acct['total_cost'] is not None else 'unavailable'}\nAPI retries: {acct['api_retries']}\n"+"-"*70,flush=True); last_summary=time.monotonic()
        export_completed(db,args.output,fields)
    finally: db.close()
    final=connect(args.state); print(f"Finished this run: claimed={claimed_count}; completed={completed}; state={summary(final)} accounting={accounting_summary(final)}",flush=True); final.close()

def stop_handler(signum,frame): print("Stopping gracefully; active requests will finish and state remains recoverable.",flush=True); STOP.set()
if __name__=="__main__": signal.signal(signal.SIGINT,stop_handler); signal.signal(signal.SIGTERM,stop_handler); main()
