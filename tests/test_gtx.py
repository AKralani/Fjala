import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import gtx, jobs
from backend.main import app
from backend.engine import translate
from backend.hybrid import candidates, judge, prepare, selection_record, translate_group
from backend.providers import Compatible
from backend.schema import Request, Settings, Source
from backend.store import setup


@pytest.fixture
def req(tmp_path, monkeypatch):
    monkeypatch.setenv("FJALA_DB",str(tmp_path/"test.sqlite3"))
    monkeypatch.setattr(gtx,"_next",0)
    monkeypatch.setattr(gtx.time,"sleep",lambda delay:None)
    monkeypatch.setattr(jobs.workers,"submit",lambda run,job:run(job))
    setup()
    return Request(settings=Settings(provider="llama.cpp",url="http://localhost:8089/v1",
                                     mode="Google GTX",model="Gemma"),
                   primary=Source(language="English",text="Good day!"),
                   secondary=[Source(language="Italian",text="Buongiorno!"),
                              Source(language="Spanish",text="DISABLED",enabled=False)])


def test_hybrid_cache_and_selection(req,monkeypatch):
    sent=[]
    def google(client,lang,text,target):
        sent.append((lang,text))
        return {"en":"Ditë të mbarë!","it":"Mirëdita!"}[lang]
    def judge(self,model,prompt,structured):
        assert model=="Gemma" and "DISABLED" not in prompt
        assert "Good day!" in prompt and "Buongiorno!" in prompt
        assert structured["properties"]["1"]["enum"]==["1","1!","2","2!"]
        return '{"1":"2!"}'
    monkeypatch.setattr(gtx,"_fetch",google)
    monkeypatch.setattr(Compatible,"generate",judge)
    for _ in range(2):
        r=translate(req)
        assert r["flagged"] and r["translation"]==r["candidates"][1]["translation"]=="Mirëdita!"
    assert sent==[("en","Good day!"),("it","Buongiorno!")]
    with TestClient(app) as client:
        client.post("/api/memory",json={"request":req.model_dump(),"translation":"Mirëdita!"}).raise_for_status()
        monkeypatch.setattr(gtx,"translate_many",lambda *_:pytest.fail("cache should bypass model and Google"))
        monkeypatch.setattr(Compatible,"generate",lambda *_:pytest.fail("memory should bypass model"))
        assert translate(req)["memory"]


@pytest.mark.parametrize("bad",['{"1":"3"}','{"1":"new text"}','{}','not json'])
def test_cannot_generate_or_choose_wrong_speaker_count(req,monkeypatch,bad):
    req.primary.text="<i>-Good day!</i>\r\n-Hi!"
    monkeypatch.setattr(gtx,"_fetch",lambda client,lang,text,target:text)
    def judge(self,model,prompt,schema):
        assert schema["properties"]["1"]["enum"]==["1","1!"]
        return bad
    monkeypatch.setattr(Compatible,"generate",judge)
    with pytest.raises(gtx.Unavailable):
        translate_group([req],True)


def test_reject_unapproved_offline_or_remote_judge(req,monkeypatch):
    monkeypatch.setattr(gtx,"_fetch",lambda *_:pytest.fail("network"))
    req.settings.mode="Fast"
    with pytest.raises(ValueError):
        translate_group([req])
    req.settings.mode="Google GTX"
    req.settings.url="https://remote.invalid"
    with pytest.raises(ValueError):
        translate_group([req])


def test_srt_speaker_layout_protected_spans(req,monkeypatch):
    req.primary.text="{\\an8}<i>-Hello {name}</i>\r\n-Bye!"
    req.secondary=[]
    def google(client,lang,text,target):
        assert text=="Hello\nBye!"
        return "Tung\nMirupafshim!"
    monkeypatch.setattr(gtx,"_fetch",google)
    monkeypatch.setattr(Compatible,"generate",lambda *_:'{"1":"1"}')
    r=translate_group([req],True)[0]
    assert r["translation"]=="{\\an8}<i>-Tung {name}</i>\r\n-Mirupafshim!"


@pytest.mark.parametrize("dash",["-","- ","–","— "])
def test_speaker_split_matches_only_dialogue(req,dash):
    req.secondary[0].text="Ehi! "+dash+"Ciao!"
    req.primary.text="- Hey!\r\n- Bye!"
    values={("en","Hey!"):"Hej!",("en","Bye!"):"Çao!",("it","Ehi!"):"Hej!",
            ("it","Ciao!"):"Tung!",("en","Hello again!"):"Përshëndetje përsëri!"}
    alt=candidates(prepare(req,True),values)[1]
    assert alt["eligible"] and alt["translation"]=="- Hej!\r\n- Tung!"
    req.primary.text="Hello\r\nagain!"
    assert not candidates(prepare(req,True),values)[1]["eligible"]
    req.secondary[0].text="È -10 oggi a New-York"
    assert len(prepare(req,True)["sources"][1][2])==1


def test_context_survives_split_without_extra_requests(req,monkeypatch):
    req.settings.context=740
    records={str(i):dict(originals=[["English","a"*150]],choices={"1":"b"*190}) for i in (1,2)}
    seen=[]
    def local(self,model,prompt,schema):
        seen.append(prompt)
        return json.dumps({key:"1" for key in schema["properties"]})
    monkeypatch.setattr(Compatible,"generate",local)
    assert judge(req.settings,records,{"1":("Outside","Second"),"2":("First","After")})=={"1":"1","2":"1"}
    assert len(seen)==2 and "Outside" in seen[0] and "Second" in seen[0]
    assert "First" in seen[1] and "After" in seen[1]


@pytest.mark.parametrize("source,primary,other,following",[
    ("Are you coming","A po vjen","A po vjen me mua sonte?",'with me tonight?'),
    ("She told me","Ajo më tha","Ajo më tha se nuk do të vinte.","she wouldn't come."),
])
def test_possible_continuations_stay_available_manually(source,primary,other,following):
    options=[dict(source=source,translation=primary,eligible=True,language="English"),
             dict(source="ref",translation=other,eligible=True,language="Italian")]
    assert selection_record(options)["choices"]=={"1":primary,"2":other}
    assert selection_record(options,following)["choices"]=={"1":primary}
    assert options[1]["eligible"] and options[1]["boundaryRisk"]


def test_subtitle_context_does_not_reach_google_or_cross_cue_gap(req,monkeypatch):
    req.settings.review_group_size=1
    req.secondary=[]
    prompts=[]
    sent=[]
    def local(self,model,prompt,schema):
        prompts.append(prompt)
        return '{"1":"1"}'
    monkeypatch.setattr(Compatible,"generate",local)
    monkeypatch.setattr(gtx,"_fetch",lambda client,lang,text,target:sent.append(text) or "Tung")
    mapping=dict(primary=dict(language="English",field="text",key="id"),settings=req.settings.model_dump())
    raw=b"1\n00:00:01,000 --> 00:00:02,000\nOne\n\n2\n00:00:03,000 --> 00:00:04,000\nTwo\n\n9\n00:00:05,000 --> 00:00:06,000\nNine\n"
    with TestClient(app) as client:
        client.post("/api/jobs",data={"mapping":json.dumps(mapping)},files={"files":("test.srt",raw)}).raise_for_status()
    assert sent==["One","Two","Nine"]
    assert '"next_context":"Two"' in prompts[0]
    assert '"previous_context":"One"' in prompts[1] and "Nine" not in prompts[1]
    assert "previous_context" not in prompts[2]


def test_backoff_then_split_and_cache(req,monkeypatch):
    calls=[]
    def get(client,url,params):
        assert url==gtx.URL and params["tl"]=="sq" and params["client"]=="gtx"
        calls.append(params["q"])
        if len(calls)==1:
            return httpx.Response(503)
        return httpx.Response(200,json=[[[params["q"].replace("\n"," ")+"!"]]])
    monkeypatch.setattr(httpx.Client,"get",get)
    pairs=[("en","one"),("en","two")]
    for _ in range(2):
        assert gtx.translate_many(pairs)=={("en","one"):"one!",("en","two"):"two!"}
    assert calls==["one\ntwo","one\ntwo","one","two"]


def test_rate_limit_pause_resume_and_override(req,monkeypatch):
    calls=[]
    original=httpx.Client.get
    def get(client,url,params=None,**kwargs):
        if url!=gtx.URL:
            return original(client,url,params=params,**kwargs)
        calls.append(params["sl"])
        if calls==["en","it"]:
            return httpx.Response(429)
        return httpx.Response(200,json=[[["Tung" if params["sl"]=="en" else "Mirëdita"]]])
    monkeypatch.setattr(httpx.Client,"get",get)
    monkeypatch.setattr(Compatible,"generate",lambda *_:'{"1":"2"}')
    mapping=dict(primary=dict(language="English",field="en"),secondary=[dict(language="Italian",field="it")],
                 settings=req.settings.model_dump())
    with TestClient(app) as client:
        job=client.post("/api/jobs",data={"mapping":json.dumps(mapping)},
                        files={"files":("d.csv",b"en,it\nHi,Ciao\n")}).json()
        status=client.get("/api/jobs").json()[0]
        assert status["state"]=="Paused" and status["failed"]==0 and "Google limited" in status["pauseReason"]
        monkeypatch.setattr(gtx,"_next",0)
        client.post(f"/api/jobs/{job}/resume").raise_for_status()
        assert calls==["en","it","it"]
        assert client.get("/api/jobs").json()[0]["done"]==1
        assert "Mirëdita" in client.get(f"/api/jobs/{job}/export").text
        url=f"/api/jobs/{job}/entries/0/select/"
        assert client.post(url+"9").status_code==400
        assert client.post(url+"0").json()["override"]==0
        assert "Tung" in client.get(f"/api/jobs/{job}/export").text


def test_timeout_retries_only_local_selection(req,monkeypatch):
    from backend.providers import ModelTimeout
    calls=[]
    sent=[]
    def local(self,model,prompt,schema):
        calls.append(schema["required"])
        if len(calls)==1:
            raise ModelTimeout("timed out")
        return json.dumps({k:"1" for k in schema["required"]})
    monkeypatch.setattr(Compatible,"generate",local)
    monkeypatch.setattr(gtx,"_fetch",lambda _,lang,text,target:sent.append(lang) or "Ditë e mirë!")
    assert len(translate_group([req,req,req,req],True))==4
    assert calls==[["1","2","3","4"],["1","2"],["3","4"]]
    assert sent==["en","it"]


def test_router_loading_allowance_only_on_cold_requests(req,monkeypatch):
    from backend import providers
    providers.reset_warm_model()
    read=[]
    def send(self,request,**kw):
        read.append(request.extensions["timeout"]["read"])
        return httpx.Response(200,request=request,json={})
    monkeypatch.setattr(httpx.Client,"send",send)
    client=Compatible(req.settings)
    client.call("/models")
    for model in ["testA","testA","testB"]:
        client.call("/chat/completions",{"model":model})
    assert read==[5,900,300,900]
    providers.reset_warm_model()


def test_memory_pressure_reports_the_local_cause_and_clears_wait(req,monkeypatch):
    from backend import providers
    def send(self,request,**kw):
        assert providers.inference_status(1234)["model"]=="Gemma"
        assert providers.inference_status(4321) is None
        return httpx.Response(500,request=request,json={"error":"std::bad_alloc"})
    monkeypatch.setattr(httpx.Client,"send",send)
    token=providers.batch_job.set(1234)
    try:
        with pytest.raises(ValueError,match="ran out of memory"):
            Compatible(req.settings).call("/chat/completions",{"model":"Gemma"})
        assert providers.inference_status(1234) is None
    finally:
        providers.batch_job.reset(token)
