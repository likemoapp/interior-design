import json
import os

from pathlib import Path
from hashlib import sha256
from uuid import UUID, uuid4

import psycopg
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from storage import OBJECTS, Problem, check, check_store

def config():
    if os.environ.get("D01_MODE")!="local" or any(os.environ.get(k,"").lower() in ("prod","production") for k in ("APP_ENV","ENVIRONMENT","NODE_ENV")):
        raise RuntimeError("The two development identities require explicit local mode.")
    sock=os.environ.get("D01_SOCKET","")
    if not Path(sock).is_absolute() or not Path(sock).is_dir() or Path(sock).stat().st_uid!=os.getuid() or Path(sock).stat().st_mode & 0o077:
        raise RuntimeError("Use a private user-owned PostgreSQL socket directory.")
    return make_conninfo(host=sock,port=48212,dbname="atelier",user="d01",connect_timeout=3)

def conn():
    return psycopg.connect(config(),row_factory=dict_row)

def migrate():
    with conn() as c:
        c.execute("SELECT pg_advisory_xact_lock(508811)")
        c.execute("CREATE TABLE IF NOT EXISTS migrations(version text PRIMARY KEY,digest text NOT NULL)")
        for path in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
            checksum=sha256(path.read_bytes()).hexdigest()
            row=c.execute("SELECT digest FROM migrations WHERE version=%s",(path.name,)).fetchone()
            if row:
                check(row["digest"]==checksum,503,"Migration checksum differs.")
            else:
                c.execute(path.read_text())
                c.execute("INSERT INTO migrations VALUES (%s,%s)",(path.name,checksum))

def project(c, actor, pid, lock=False):
    sql="SELECT * FROM projects WHERE id=%s AND owner=%s AND NOT deleted"
    row=c.execute(sql+(" FOR UPDATE" if lock else ""),(pid,actor)).fetchone()
    check(row,404,"Project unavailable. Open your project list.")
    return row

def snapshot(c,row):
    asset=None
    if row["source"]:
        a=c.execute("SELECT * FROM assets WHERE project=%s AND id=%s",(row["id"],row["source"])).fetchone()
        asset=dict(id=str(a["id"]),fixture=a["fixture"],simulation_ref="authored:"+str(a["id"]) if a["metadata"]["has_simulation"] else None,**a["metadata"])
    return dict(id=str(row["id"]),title=row["title"],rev=row["rev"],context=row["context"],draft=row["draft"],
                asset=asset,shortlist="authored:"+str(row["shortlist"]) if row["shortlist"] else None)

def mutate(actor,pid,op,key,rev,body,fn):
    fingerprint=sha256(json.dumps([rev,body],sort_keys=True,separators=(",",":")).encode()).hexdigest()
    scope=str(pid or "create")
    with conn() as c:
        c.execute("SELECT pg_advisory_xact_lock_shared(508812)")
        c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",(actor+scope+op+str(key),))
        prior=c.execute("SELECT * FROM receipts WHERE actor=%s AND scope=%s AND op=%s AND key=%s",(actor,scope,op,key)).fetchone()
        if prior:
            if op!="delete":project(c,actor,prior["project"])
            check(prior["fingerprint"]==fingerprint,409,"This retry key already belongs to different input.")
            return prior["response"]
        row=project(c,actor,pid,True) if pid else None
        if row:
            if row["rev"]!=rev:
                raise Problem(409,"The project changed. Reopen the latest revision before saving.",row["rev"])
        target=pid or uuid4()
        result=fn(c,target,row) or {}
        if not pid:
            head=1
        else:
            head=c.execute("UPDATE projects SET rev=rev+1 WHERE id=%s RETURNING rev",(pid,)).fetchone()["rev"]
        if op=="delete":
            state={"id":str(target),"rev":head,"deleted":True}
        else:
            state=snapshot(c,project(c,actor,target))
        c.execute("INSERT INTO history(project,rev,action,actor,snapshot) VALUES(%s,%s,%s,%s,%s)",(target,head,op,actor,Jsonb(state)))
        response={"project":state,**result}
        c.execute("INSERT INTO receipts VALUES(%s,%s,%s,%s,%s,%s,%s)",(actor,scope,op,key,fingerprint,target,Jsonb(response)))
    return response

def sweep():
    """Collect unreferenced files, including writes whose DB transaction rolled back."""
    check_store()
    removed=0
    with conn() as c:
        c.execute("SELECT pg_advisory_xact_lock(508812)")
        keep=set()
        for a in c.execute("SELECT a.* FROM assets a JOIN projects p ON p.id=a.project WHERE NOT p.deleted"):
            for name in (["original","normalized","simulation"] if a["metadata"]["has_simulation"] else ["original","normalized"]):
                keep.add(OBJECTS/str(a["project"])/str(a["id"])/name)
        for u in c.execute("SELECT u.* FROM uploads u JOIN projects p ON p.id=u.project WHERE NOT p.deleted AND received AND NOT finalized AND expires>now()"):
            keep.add(OBJECTS/str(u["project"])/str(u["id"])/"stage")
        for row in c.execute("SELECT id FROM projects"):
            folder=OBJECTS/str(row["id"])
            if not folder.is_dir() or folder.is_symlink():continue
            for obj in folder.iterdir():
                try:
                    UUID(obj.name)
                except ValueError:
                    continue
                if not obj.is_dir() or obj.is_symlink():continue
                for path in obj.iterdir():
                    if path.is_file() and path not in keep:
                        path.unlink()
                        removed+=1
                if not any(obj.iterdir()):obj.rmdir()
            if not any(folder.iterdir()):folder.rmdir()
    return removed

if __name__=="__main__":
    import sys
    if sys.argv[1:]==["sweep"]:
        print("Unreferenced objects removed:",sweep())
    else:
        migrate()
        print("PostgreSQL migrations verified.")
