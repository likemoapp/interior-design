"""Live loopback HTTP, disposable real PostgreSQL and private filesystem. Run only on the test store."""
import concurrent.futures
import io
import json
import os
import subprocess
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from PIL import Image
import db
from storage import ROOMS,SAMPLES,OBJECTS,decode,Problem,digest

BASE="http://127.0.0.1:48211"
A,B="studio-a","studio-b"
http=httpx.Client(base_url=BASE,trust_env=False,timeout=10)
def key():return str(uuid4())
def call(method,url,body=None,actor=A,rev=None,k=None,mime="application/json",headers=None):
    h={"X-D01-Principal":actor,"Idempotency-Key":k or key()}
    if rev is not None:h["If-Match"]=str(rev)
    if headers:h.update(headers)
    if isinstance(body,bytes):
        return http.request(method,url,headers={**h,"Content-Type":mime},content=body)
    return http.request(method,url,headers=h,json=body) if body is not None else http.request(method,url,headers=h)
def success(r):
    assert r.status_code==200,(r.status_code,r.text)
    return r.json()
def make(actor=A,k=None):
    return success(call("POST","/v1/projects",{"title":"Acceptance sample"},actor,k=k))["project"]
def url(s):return "/v1/projects/"+s["id"]
def state(s,actor=A):return success(call("GET",url(s),actor=actor))
def body_for(room):
    f=ROOMS[room];data=(SAMPLES/f["file"]).read_bytes()
    return dict(fixture_id=room,byte_length=len(data),digest=f["sha256"],mime="image/jpeg" if f["file"].endswith(".jpg") else "image/png",purpose="local-design-draft"),data
def stage(s,room="photo-study"):
    request,data=body_for(room)
    r=success(call("POST",url(s)+"/uploads",request,rev=s["rev"]))
    path=url(s)+"/uploads/"+r["upload_id"]
    r=success(call("PUT",path+"/bytes",data,rev=r["project"]["rev"],mime=request["mime"]))
    return path,r["project"],request
def attach(s,room="photo-study"):
    path,s,req=stage(s,room)
    return success(call("POST",path+"/finalize",{"expected_digest":req["digest"]},rev=s["rev"]))["project"]
@pytest.fixture(scope="module",autouse=True)
def isolated():
    assert Path(os.environ["D01_RUNTIME"]).name.startswith("acceptance")
    assert success(http.get("/health"))["ready"]
def test_real_database_and_production_guard():
    with db.conn() as c:
        assert "PostgreSQL" in c.execute("select version() v").fetchone()["v"]
        assert c.execute("show listen_addresses").fetchone()["listen_addresses"]==""
    for extra in ({"APP_ENV":"production"},{"D01_MODE":"cloud"},{"D01_SOCKET":"/tmp"}):
        r=subprocess.run([os.sys.executable,"-c","import main"],env={**os.environ,**extra},capture_output=True)
        assert r.returncode and b"RuntimeError" in r.stderr
    assert http.get("/v1/projects").status_code==401
    assert call("GET","/v1/projects",headers={"Origin":"https://example.invalid"}).status_code==403
    assert call("GET","/v1/projects",headers={"Host":"example.invalid"}).status_code==403
    assert call("GET","/v1/projects",actor="visitor").status_code==401
    assert (OBJECTS.parent/"postgres"/"PG_VERSION").is_file()

def test_idempotent_create_concurrent_and_closed_fields():
    k=key()
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        states=list(pool.map(lambda _:make(k=k),range(2)))
    assert states[0]==states[1]
    assert call("POST","/v1/projects",{"title":"Changed"},k=k).status_code==409
    assert call("POST","/v1/projects",{"title":"New","verified":True}).status_code==422
    assert call("POST","/v1/projects",{"title":"New"},headers={"Idempotency-Key":"bad"}).status_code==422
    assert len(success(call("GET",url(states[0])+"/history"))["history"])==1

def test_context_and_optional_nulls():
    s=make();path=url(s)
    s=success(call("POST",path+"/drafts",{"preference":"defer","note":"Keep the daylight"},rev=1))["project"]
    assert s["context"] is None
    for bad in [{"property":"unknown","use":["living-room"]},{"property":"other","property_detail":"unknown","use":["empty-or-undecided"]},{"property":"home","use":["unknown"]},{"property":"office","use":["bedroom"]},{"property":"home","use":["dining","empty-or-undecided"]},{"property":"other","use":["other"]}]:
        assert call("POST",path+"/context",bad,rev=s["rev"]).status_code==422
    for prop,uses in [("home",["living-room","dining"]),("office",["office-work"]),("commercial",["shop"]),("other",["empty-or-undecided"])]:
        body={"property":prop,"use":uses}
        if prop=="other":body["property_detail"]="Community space"
        k=key();r=success(call("POST",path+"/context",body,rev=s["rev"],k=k))
        assert success(call("POST",path+"/context",body,rev=s["rev"],k=k))==r
        assert call("POST",path+"/context",dict(body,use=["other"],use_detail="Quiet use"),rev=s["rev"],k=k).status_code==409
        s=r["project"]
        assert s["context"]["use"]==uses and s["draft"]["preference"]=="defer"

def test_upload_normalization_original_and_finalize_retry():
    s=make();path,s,req=stage(s,"orientation")
    k=key();body={"expected_digest":req["digest"]}
    r=success(call("POST",path+"/finalize",body,rev=s["rev"],k=k))
    assert success(call("POST",path+"/finalize",body,rev=s["rev"],k=k))==r
    assert call("POST",path+"/finalize",{"expected_digest":"0"*64},rev=s["rev"],k=k).status_code==409
    a=r["project"]["asset"];assert a["orientation"]==6 and a["raw_grid"]==[640,960] and a["grid"]==[960,640]
    route=url(s)+"/assets/"+a["id"]
    original=call("GET",route+"?kind=original");normalized=call("GET",route)
    assert original.content==(SAMPLES/"orientation.jpg").read_bytes()
    assert digest(normalized.content)==a["normalized_sha256"] and "no-store" in normalized.headers["cache-control"]
    im=Image.open(io.BytesIO(normalized.content));assert im.size==(960,640) and not im.getexif()
    assert len(list((OBJECTS/s["id"]).rglob("stage")))==0

def test_malformed_oversize_signature_and_grid():
    s=make();path=url(s)+"/uploads";req,data=body_for("bedroom")
    for patch,status in [({"byte_length":15_000_001},413),({"digest":"0"*64},422),({"byte_length":2},422),({"purpose":"training"},422),({"mime":"image/svg+xml"},422)]:
        assert call("POST",path,req|patch,rev=s["rev"]).status_code==status
    intent=success(call("POST",path,req,rev=1));u=path+"/"+intent["upload_id"]
    for invalid in [data[:-1],b"not an image",data+b"append"]:
        assert call("PUT",u+"/bytes",invalid,rev=2,mime="image/png").status_code==422
    assert call("PUT",u+"/bytes",data,rev=2,mime="image/jpeg").status_code==422
    intent2=success(call("POST",path,req|{"mime":"image/jpeg"},rev=2))
    assert call("PUT",path+"/"+intent2["upload_id"]+"/bytes",data,rev=3,mime="image/jpeg").status_code==422
    assert call("POST",u+"/finalize",{"expected_digest":req["digest"]},rev=3).status_code==422
    with pytest.raises(Problem,match="grid"):decode(data,"image/png",ROOMS["bedroom"]|{"grid":[1,1]})
    with pytest.raises(Problem):decode(b"invalid","image/png",{"sha256":digest(b"invalid"),"grid":[1,1]})
    assert state(s)["asset"] is None

def test_upload_retry_expiration_and_recovery():
    s=make();req,data=body_for("empty");path=url(s)+"/uploads";k=key()
    first=success(call("POST",path,req,rev=1,k=k))
    assert success(call("POST",path,req,rev=1,k=k))==first
    assert call("POST",path,req|{"mime":"image/jpeg"},rev=1,k=k).status_code==409
    upload=first["upload_id"];send=path+"/"+upload+"/bytes";k=key()
    first=success(call("PUT",send,data,rev=2,k=k,mime=req["mime"]))
    assert success(call("PUT",send,data,rev=2,k=k,mime=req["mime"]))==first
    assert call("PUT",send,data[:-1],rev=2,k=k,mime=req["mime"]).status_code==409
    with db.conn() as c:
        c.execute("UPDATE uploads SET expires=now() WHERE project=%s AND id=%s",(s["id"],upload))
    assert call("POST",path+"/"+upload+"/finalize",{"expected_digest":req["digest"]},rev=3).status_code==409
    assert db.sweep()>=1
    assert not (OBJECTS/s["id"]/upload/"stage").exists()
    new=attach(state(s),"empty")
    assert new["asset"]["raw_sha256"]==req["digest"] and new["rev"]==6

def test_identity_and_project_scoped_references():
    s=attach(make());other=make();b=make(B);path=url(s);a=s["asset"]["id"]
    listed=success(call("GET","/v1/projects?limit=100",actor=B))["projects"]
    assert b["id"] in {r["id"] for r in listed} and s["id"] not in {r["id"] for r in listed}
    for method,end,body in [("GET","",None),("GET","/history",None),("GET","/assets/"+a,None),("POST","/drafts",{}),("POST","/context",{"property":"home","use":["living-room"]}),("DELETE","",None)]:
        assert call(method,path+end,body,B,s["rev"]).status_code==404
    assert call("GET",url(other)+"/assets/"+a).status_code==404
    assert call("POST",url(other)+"/drafts",{"source_grid_id":a},rev=1).status_code==422
    assert call("POST",url(other)+"/shortlist",{"saved":True,"simulation_ref":a},rev=1).status_code==422
    req,_=body_for("bedroom");r=success(call("POST",url(other)+"/uploads",req,rev=1))
    assert call("POST",path+"/uploads/"+r["upload_id"]+"/finalize",{"expected_digest":req["digest"]},rev=s["rev"]).status_code==404
    assert state(b,B)["rev"]==1
    assert state(s)["rev"]==s["rev"]

def test_simulation_scope_shortlist_and_unsupported_routes():
    s=attach(make());p=url(s);a=s["asset"]["id"];img=p+"/assets/"+a+"?kind=simulation"
    assert call("GET",img).status_code==404
    s=success(call("POST",p+"/context",{"property":"home","use":["living-room"]},rev=s["rev"]))["project"]
    assert call("GET",img).content==(SAMPLES/"cushion-simulation.png").read_bytes()
    k=key();cmd={"simulation_ref":"authored:"+a,"saved":True};r=success(call("POST",p+"/shortlist",cmd,rev=s["rev"],k=k))
    assert success(call("POST",p+"/shortlist",cmd,rev=s["rev"],k=k))==r
    assert call("POST",p+"/shortlist",cmd|{"saved":False},rev=s["rev"],k=k).status_code==409
    assert r["project"]["asset"]==s["asset"] and r["project"]["shortlist"]=="authored:"+a
    assert call("POST",p+"/shortlist",{"simulation_ref":a,"saved":True},rev=r["project"]["rev"]).status_code==422
    assert success(call("GET","/v1/capabilities"))["edit_queue"] is None
    removed=success(call("POST",p+"/shortlist",cmd|{"saved":False},rev=r["project"]["rev"]))
    assert removed["project"]["shortlist"] is None and removed["project"]["asset"]==s["asset"]
    r=removed
    for future in ["adopt","approvals","jobs","generate","purchase","shares"]:
        assert call("POST",p+"/"+future,{},rev=r["project"]["rev"]).status_code==404
    s=success(call("POST",p+"/context",{"property":"office","use":["office-work"]},rev=r["project"]["rev"]))["project"]
    assert call("GET",img).status_code==404
    assert call("POST",p+"/shortlist",cmd,rev=s["rev"]).status_code==422

def test_stale_draft_and_history():
    s=make();p=url(s);cmd={"note":"First plan","preference":"defer"};k=key()
    r=success(call("POST",p+"/drafts",cmd,rev=1,k=k))
    assert success(call("POST",p+"/drafts",cmd,rev=1,k=k))==r
    assert call("POST",p+"/drafts",cmd|{"note":"Later"},rev=1,k=k).status_code==409
    stale=call("POST",p+"/drafts",cmd|{"note":"Stale"},rev=1)
    assert stale.status_code==409 and stale.json()["current_rev"]==2
    assert state(s)["draft"]["note"]=="First plan"
    assert success(call("GET",p+"/history?limit=1"))["next_cursor"]==1
    assert success(call("GET",p+"/history?cursor=1"))["history"][0]["snapshot"]==r["project"]
    import psycopg
    with pytest.raises(psycopg.errors.RaiseException), db.conn() as c:
        c.execute("UPDATE history SET action='rewrite' WHERE project=%s AND rev=1",(s["id"],))

def test_storage_failure_retry_and_rollback_orphans():
    s=make();req,data=body_for("photo-study");r=success(call("POST",url(s)+"/uploads",req,rev=1))
    path=url(s)+"/uploads/"+r["upload_id"];folder=OBJECTS/s["id"];folder.parent.mkdir(parents=True,exist_ok=True)
    folder.write_text("test-only storage obstruction")
    k=key()
    assert call("PUT",path+"/bytes",data,rev=2,k=k,mime=req["mime"]).status_code==503
    assert state(s)["rev"]==2
    folder.unlink()
    success(call("PUT",path+"/bytes",data,rev=2,k=k,mime=req["mime"]))
    # Fail a real DB insert after derivative writes, scoped only to this disposable UUID.
    name="reject_"+s["id"].replace("-","")
    with db.conn() as c:c.execute(f"ALTER TABLE history ADD CONSTRAINT {name} CHECK (project <> '{s['id']}' OR rev <> 4)")
    body={"expected_digest":req["digest"]};k=key()
    try:
        assert call("POST",path+"/finalize",body,rev=3,k=k).status_code==503
        assert state(s)["rev"]==3 and list(folder.rglob("normalized"))
        assert db.sweep()>=3 and not list(folder.rglob("normalized")) and list(folder.rglob("stage"))
    finally:
        with db.conn() as c:c.execute(f"ALTER TABLE history DROP CONSTRAINT {name}")
    s=success(call("POST",path+"/finalize",body,rev=3,k=k))["project"]
    assert s["rev"]==4 and len(success(call("GET",url(s)+"/history"))["history"])==4

def test_tombstone_denial_and_purge():
    k=key();s=attach(make(k=k));p=url(s);a=s["asset"]["id"]
    assert list((OBJECTS/s["id"]).rglob("original"))
    success(call("DELETE",p,rev=s["rev"]))
    for method,path,body in [("GET",p,None),("GET",p+"/history",None),("GET",p+"/assets/"+a,None),("POST",p+"/drafts",{}),("POST","/v1/projects",{"title":"Acceptance sample"})]:
        assert call(method,path,body,rev=None if path=="/v1/projects" else s["rev"],k=k).status_code==404
    assert not (OBJECTS/s["id"]).exists()

def test_deletion_denies_before_purge_and_same_key_recovers():
    s=attach(make(),"bedroom");folder=OBJECTS/s["id"]/s["asset"]["id"]
    k=key();p=url(s)
    folder.chmod(0o500)
    try:
        assert call("DELETE",p,rev=s["rev"],k=k).status_code==503
        assert (folder/"original").is_file()
        assert call("GET",p+"/assets/"+s["asset"]["id"]).status_code==404
        assert call("GET",p+"/history").status_code==404
        assert call("POST",p+"/drafts",{},rev=s["rev"]).status_code==404
    finally:
        folder.chmod(0o700)
    ack=success(call("DELETE",p,rev=s["rev"],k=k))
    assert ack["project"]["deleted"] and success(call("DELETE",p,rev=s["rev"],k=k))==ack
    assert not (OBJECTS/s["id"]).exists()
