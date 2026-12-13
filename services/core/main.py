from typing import Annotated, Literal
from uuid import UUID, uuid4
import json
from pathlib import Path
import psycopg
from psycopg.types.json import Jsonb
from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
import db
from capabilities import capabilities
from storage import OBJECTS, ROOMS, LIMIT, Problem, check_store, atomic, check, decode, digest, sample

db.config()
check_store()
app=FastAPI(title="Atelier Room AI · D01",version="1.0",docs_url=None,redoc_url=None,openapi_url=None)
Text=Annotated[str,Field(min_length=1,max_length=160)]
Hash=Annotated[str,Field(pattern=r"^[0-9a-f]{64}$")]
TAX=json.loads((Path(__file__).resolve().parents[2]/"contracts/context.json").read_text())
class Closed(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True,str_strip_whitespace=True)
class Create(Closed):
    title:Text="Untitled room"
class Upload(Closed):
    fixture_id:Text
    mime:Literal["image/png","image/jpeg","image/webp"]
    byte_length:Annotated[int,Field(gt=0)]
    digest:Hash
    purpose:Literal["local-design-draft"]
class Finalize(Closed):
    expected_digest:Hash
class Context(Closed):
    property:Literal["home","office","commercial","other"]
    use:Annotated[list[Text],Field(min_length=1,max_length=9)]
    property_detail:Text|None=None
    use_detail:Text|None=None
    @model_validator(mode="after")
    def distinct(self):
        if any(value and value.casefold()=="unknown" for value in (self.property_detail,self.use_detail)):
            raise ValueError("Unknown is unconfirmed.")
        if not all(u in TAX[self.property] for u in self.use):
            raise ValueError("Use does not belong to this property.")
        if (self.property=="other")!=bool(self.property_detail) or ("other" in self.use)!=bool(self.use_detail):
            raise ValueError("Describe the Other choice within its context answer.")
        if len(set(self.use))!=len(self.use) or ("empty-or-undecided" in self.use and len(self.use)>1):
            raise ValueError("Confirm distinct uses, or choose undecided on its own.")
        return self
class Draft(Closed):
    source_grid_id:str|None=None
    style:Text|None=None
    colour:Text|None=None
    finish:Text|None=None
    note:Annotated[str,Field(max_length=1000)]=""
    preference:Literal["custom","skip","defer"]="skip"
class Shortlist(Closed):
    simulation_ref:Text
    saved:bool
class Empty(Closed):pass

def failure(status,reason,current_rev=None):
    trace=str(uuid4())
    return JSONResponse({"error":reason,"code":status,"trace":trace,"current_rev":current_rev},status_code=status,headers={"Cache-Control":"private, no-store"})
@app.middleware("http")
async def local_only(r:Request,call_next):
    if r.client.host not in ("127.0.0.1","::1") or r.headers.get("host") not in ("127.0.0.1:48211","localhost:48211"):
        return failure(403,"Local studio access only.")
    if r.headers.get("origin") not in (None,"http://127.0.0.1:48210","http://localhost:48210"):
        return failure(403,"Open the local studio directly.")
    if r.method in ("POST","PUT"):
        length=r.headers.get("content-length","")
        if not length.isdigit():return failure(411,"Specify the upload size.")
        if int(length)>(LIMIT if r.method=="PUT" else 8192):return failure(413,"Request exceeds the local limit.")
    res=await call_next(r)
    res.headers["Cache-Control"]="private, no-store"
    res.headers["X-Content-Type-Options"]="nosniff"
    res.headers["X-Request-ID"]=str(uuid4())
    return res
@app.exception_handler(Problem)
async def problem(r,e):return failure(e.status,e.reason,e.current_rev)
@app.exception_handler(RequestValidationError)
async def invalid(r,e):return failure(422,"Check the required fields and allowed choices.")
@app.exception_handler(OSError)
@app.exception_handler(psycopg.Error)
async def unavailable(r,e):return failure(503,"Local storage is unavailable. Retry with the same request after recovery.")
def living(context):
    return context and context["property"]=="home" and "living-room" in context["use"]

def principal(x_d01_principal:str|None=Header(default=None)):
    check(x_d01_principal in ("studio-a","studio-b"),401,"Choose a local development identity.")
    return x_d01_principal
Actor=Annotated[str,Depends(principal)]
Key=Annotated[UUID,Header(alias="Idempotency-Key")]
Rev=Annotated[int,Header(alias="If-Match",ge=1)]
@app.get("/v1/capabilities")
def available(actor:Actor):return capabilities()
@app.get("/health")
def health():
    with db.conn() as c:
        c.execute("SELECT 1 FROM migrations WHERE version='002_immutable_draft_history.sql'").fetchone() or check(False,503,"Migrate the local database.")
    return {"ready":True,"mode":"local fixtures only"}
@app.get("/v1/projects")
def projects(actor:Actor,cursor:UUID|None=None,limit:int=Query(50,ge=1,le=100)):
    with db.conn() as c:
        rows=c.execute("SELECT id,title,rev FROM projects WHERE owner=%s AND NOT deleted AND (%s::uuid IS NULL OR id>%s) ORDER BY id LIMIT %s",(actor,cursor,cursor,limit+1)).fetchall()
    return dict(projects=rows[:limit],next_cursor=str(rows[limit-1]["id"]) if len(rows)>limit else None)
@app.post("/v1/projects")
def create(body:Create,actor:Actor,key:Key):
    def insert(c,p,row):
        c.execute("INSERT INTO projects(id,owner,title,rev) VALUES(%s,%s,%s,1)",(p,actor,body.title))
    return db.mutate(actor,None,"create",key,None,body.model_dump(),insert)
@app.get("/v1/projects/{p}")
def get(p:UUID,actor:Actor):
    with db.conn() as c:return db.snapshot(c,db.project(c,actor,p))
@app.get("/v1/projects/{p}/history")
def history(p:UUID,actor:Actor,cursor:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=100)):
    with db.conn() as c:
        db.project(c,actor,p)
        rows=c.execute("SELECT rev,action,ts,snapshot FROM history WHERE project=%s AND rev>%s ORDER BY rev LIMIT %s",(p,cursor,limit+1)).fetchall()
        return dict(history=rows[:limit],next_cursor=rows[limit-1]["rev"] if len(rows)>limit else None)
@app.post("/v1/projects/{p}/uploads")
def intent(p:UUID,body:Upload,actor:Actor,key:Key,rev:Rev):
    def begin(c,p,row):
        f=ROOMS.get(body.fixture_id)
        check(not row["source"],409,"This project already has an original. Start a new project.")
        check(body.byte_length<=LIMIT,413,"The sample exceeds the upload limit.")
        check(f and f["sha256"]==body.digest,422,"Select an authorized bundled sample.")
        check(body.byte_length==len(sample(f["file"])),422,"Declared size differs from the sample.")
        u=uuid4()
        stamp=c.execute("INSERT INTO uploads(project,id,fixture,digest,mime,size,expires) VALUES(%s,%s,%s,%s,%s,%s,now()+interval '30 minutes') RETURNING expires",(p,u,body.fixture_id,body.digest,body.mime,body.byte_length)).fetchone()["expires"]
        return dict(upload_id=str(u),expires=stamp.isoformat())
    return db.mutate(actor,p,"upload-intent",key,rev,body.model_dump(),begin)
def uploaded(c,p,u):
    v=c.execute("SELECT *, expires>now() AS current FROM uploads WHERE project=%s AND id=%s",(p,u)).fetchone()
    check(v,404,"Upload unavailable for this project.")
    check(v["current"] and not v["finalized"],409,"Upload expired or already finalized. Reopen the project.")
    return v
@app.put("/v1/projects/{p}/uploads/{u}/bytes")
async def put(p:UUID,u:UUID,r:Request,actor:Actor,key:Key,rev:Rev):
    with db.conn() as c:db.project(c,actor,p)
    data=bytearray()
    async for chunk in r.stream():
        check(len(data)+len(chunk)<=LIMIT,413,"Upload exceeds the byte limit.")
        data.extend(chunk)
    raw=bytes(data)
    sha=digest(raw)
    mime=r.headers.get("content-type")
    def save(c,p,row):
        v=uploaded(c,p,u)
        check(v["mime"]==mime and v["size"]==len(raw) and v["digest"]==sha,422,"The selected bytes or MIME differ from this upload.")
        decode(raw,mime,ROOMS[v["fixture"]])
        atomic(OBJECTS/str(p)/str(u)/"stage",raw)
        c.execute("UPDATE uploads SET received=true WHERE project=%s AND id=%s",(p,u))
        return {"received":len(raw)}
    return db.mutate(actor,p,"bytes/"+str(u),key,rev,dict(sha=sha,mime=mime),save)
@app.post("/v1/projects/{p}/uploads/{u}/finalize")
def finalize(p:UUID,u:UUID,body:Finalize,actor:Actor,key:Key,rev:Rev):
    def finish(c,p,row):
        v=uploaded(c,p,u)
        check(not row["source"] and v["received"] and v["digest"]==body.expected_digest,422,"Upload, source or digest differs. Review the project.")
        f=ROOMS[v["fixture"]]
        raw=(OBJECTS/str(p)/str(u)/"stage").read_bytes()
        norm,meta=decode(raw,v["mime"],f)
        aid=uuid4()
        folder=OBJECTS/str(p)/str(aid)
        atomic(folder/"original",raw)
        atomic(folder/"normalized",norm)
        meta["has_simulation"]=bool(f["simulation"])
        if f["simulation"]:
            picture=sample(f["simulation"])
            atomic(folder/"simulation",picture)
            meta["simulation_sha256"]=digest(picture)
        c.execute("INSERT INTO assets VALUES(%s,%s,%s,%s)",(p,aid,v["fixture"],Jsonb(meta)))
        c.execute("UPDATE projects SET source=%s WHERE id=%s",(aid,p))
        c.execute("UPDATE uploads SET finalized=true WHERE project=%s AND id=%s",(p,u))
        return {"asset_id":str(aid),"source_grid_id":str(aid)}
    result=db.mutate(actor,p,"finalize/"+str(u),key,rev,body.model_dump(),finish)
    db.sweep()
    return result
@app.get("/v1/projects/{p}/assets/{a}")
def image(p:UUID,a:UUID,actor:Actor,kind:Literal["original","normalized","simulation"]="normalized"):
    with db.conn() as c:
        row=db.project(c,actor,p,True)
        v=c.execute("SELECT metadata FROM assets WHERE project=%s AND id=%s",(p,a)).fetchone()
        check(v,404,"Asset unavailable for this project.")
        meta=v["metadata"]
        if kind=="simulation":check(meta["has_simulation"] and living(row["context"]),404,"Sample idea unavailable.")
        data=(OBJECTS/str(p)/str(a)/kind).read_bytes()
        expected=meta[{"original":"raw_sha256","normalized":"normalized_sha256","simulation":"simulation_sha256"}[kind]]
        check(digest(data)==expected,503,"Stored image differs. Recover the exact local fixture.")
    return Response(data,media_type=meta["mime"] if kind=="original" else "image/png")
@app.post("/v1/projects/{p}/context")
def context(p:UUID,body:Context,actor:Actor,key:Key,rev:Rev):
    def save(c,p,row):
        c.execute("UPDATE projects SET context=%s WHERE id=%s",(Jsonb(body.model_dump()),p))
    return db.mutate(actor,p,"context",key,rev,body.model_dump(),save)
@app.post("/v1/projects/{p}/drafts")
def draft(p:UUID,body:Draft,actor:Actor,key:Key,rev:Rev):
    def save(c,p,row):
        current=str(row["source"]) if row["source"] else None
        check(body.source_grid_id==current,422,"Draft belongs to a different source grid.")
        c.execute("UPDATE projects SET draft=%s WHERE id=%s",(Jsonb(body.model_dump()),p))
    return db.mutate(actor,p,"draft",key,rev,body.model_dump(),save)
@app.post("/v1/projects/{p}/shortlist")
def shortlist(p:UUID,body:Shortlist,actor:Actor,key:Key,rev:Rev):
    def save(c,p,row):
        check(row["source"] and "authored:"+str(row["source"])==body.simulation_ref,422,"Choose this project's simulated idea.")
        asset=db.snapshot(c,row)["asset"]
        check(asset["has_simulation"] and living(row["context"]),422,"Only the residential sample has a saved idea here.")
        c.execute("UPDATE projects SET shortlist=%s WHERE id=%s",(row["source"] if body.saved else None,p))
    return db.mutate(actor,p,"shortlist",key,rev,body.model_dump(),save)
@app.delete("/v1/projects/{p}")
def delete(p:UUID,actor:Actor,key:Key,rev:Rev):
    def remove(c,p,row):
        c.execute("UPDATE projects SET deleted=true WHERE id=%s",(p,))
    result=db.mutate(actor,p,"delete",key,rev,{},remove)
    db.sweep()
    return result
