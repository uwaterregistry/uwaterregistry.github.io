#!/usr/bin/env python3
"""UWR daily updater. python scripts/update.py [--build]
Fetches UWR registry, UWR XPRESS, MitiX, India water news -> data/*.json -> index.html, llms.txt, sitemap.xml.
--build re-renders from saved data without network."""
from concurrent.futures import ThreadPoolExecutor
import json,os,re,sys,time,html as H,datetime as dt,pathlib,urllib.parse as P,urllib.request as U,xml.etree.ElementTree as ET,email.utils as EU
from water_index import update as update_water_index
R=pathlib.Path(__file__).resolve().parent.parent;D=R/"data";D.mkdir(exist_ok=True)
TODAY=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
SITE="https://uwaterregistry.github.io/";XP="https://uwrxpress.uwaterregistry.io/";REG="https://www.uwaterregistry.io/";MX="https://www.miti-x.io/"
CAMPUS="https://uwaterregistry.github.io/campus-water-credits/"
NET=True
LAST_INDEX=(0.057,"2026-12-11")   # last confirmed Miti-X index, used only if the live value cannot be read
def get(u,hd=None):return U.urlopen(U.Request(u,headers={"User-Agent":"UWR-site-updater/1.0 (info@uwaterregistry.io)",**(hd or {})}),timeout=30).read().decode("utf8","replace")
def jl(n,d=None):
    try:return json.loads((D/n).read_text())
    except Exception:return d
def save(n,o):(D/n).write_text(json.dumps(o,indent=1,ensure_ascii=False)+"\n")
def txt(s):return re.sub(r"\s+"," ",H.unescape(re.sub(r"<[^>]+>"," ",s))).strip()
def num(s):return float(s.replace(",",""))
def blocks(h,pat):
    ms=list(re.finditer(r'<a[^>]+href="([^"]*%s[^"]*)"[^>]*>(.*?)</a>'%pat,h,re.S))
    for i,m in enumerate(ms):yield H.unescape(m.group(1)),txt(m.group(2)),txt(h[m.end():ms[i+1].start() if i+1<len(ms) else len(h)])
# ---- sources (best-effort HTML adapters: prefer a JSON endpoint if UWR publishes one) ----
def xpress():
    out={}
    for u,t,r in blocks(get(XP+"ProjectListing"),r"ProjectListing/Details\?id="):
        p=re.search(r"INR\s*([\d,.]+)",r);a=re.search(r"Available ROUs:\s*([\d,]+)",r)
        if t and p and a and u not in out:out[u]={"title":t,"url":P.urljoin(XP,u),"price_inr":num(p[1]),"available_rous":int(num(a[1]))}
    return list(out.values())
def mitix():
    t=txt(get(MX));i=re.search(r"price index\W*(?:Live\W*)?\$\s*([\d.]+)",t,re.I)
    s=re.search(r"([\d,]+)\s*Total Water Credits ROUs sold",t,re.I);m=re.search(r"([\d,]+)\s*Total MitiW tokens minted",t,re.I)
    L=[{"project_id":int(a),"usd_per_rou":num(b),"quantity":int(num(c)),"vintage":int(d)} for a,b,c,d in re.findall(r"Project ID:\s*(\d+)\s*\$\s*([\d.]+)\s*/RoU\s*([\d,]+)\s*(\d{4})",t)]
    old=(jl("mitix.json",{}) or {}).get("data") or {};v=num(i[1]) if i else 0;asof=TODAY
    if v<=0:   # the page can show a $0.000 placeholder until its script loads: never publish that
        v,asof=(old["index_usd"],old.get("index_as_of") or LAST_INDEX[1]) if old.get("index_usd",0)>0 else LAST_INDEX
    if not L:L=old.get("listings",[])
    assert s or m or i
    return {"index_usd":v,"index_as_of":asof,"rous_sold":int(num(s[1])) if s else None,"tokens_minted":int(num(m[1])) if m else None,"listings":L}
TYPES="Ground Water Projects|ETP/STP With Gainful End Use|Groundwater Projects|Rainwater Harvesting|Water Saving Activities|Water Conservation|Desalination|Aquifer Sustainable Yield Improvement"
def listing(path="RouListing"):
    out={};total=None
    for pg in range(1,9):
        h=get(REG+path+("?page=%d"%pg if pg>1 else ""));total=total or re.search(r"There are (\d+) RoU projects",txt(h));n=0
        for u,t,r in blocks(h,r"Registry/Details\?id="):
            k=re.search(r"UWR ID Number:\s*(\d+)",t)
            if not k or k[1] in out:continue
            y=re.findall(r"(?:Start|End) Year\s*(\d{4})",r);c=re.search(r"Province/State\s*(.*?)\s*Type(?:\s*(%s))?"%TYPES,r);sm=re.match(r"(.*?)\s*Start Year",r)
            out[k[1]]={"uwr_id":int(k[1]),"title":re.sub(r"\s*\(UWR ID Number:.*","",t),"url":P.urljoin(REG,u),"status":sm[1] if sm else "","start_year":int(y[0]) if y else None,"end_year":int(y[1]) if len(y)>1 else None,"location":c[1].strip(" .;") if c else "","type":(c[2] or "") if c else ""};n+=1
        if not n:break
    return {"total":int(total[1]) if total else len(out),"items":sorted(out.values(),key=lambda x:-x["uwr_id"])}
def registry():return listing("RouListing")   # stage 3: credits issued, live balances after internal transfers
def pipeline():return listing("RouListing/projectcllist")   # stage 1: registered, awaiting audit
def news():
    """Combine first-party UWR Medium posts with external water reporting."""
    old=(jl("news.json",{}) or {}).get("data") or [];out={}
    def category(title,description=""):
        t=(title+" "+description).lower()
        rules=[("Water credits & finance",("water credit","water credits","water finance","water stewardship","rou standard","miti-x","mitiw","uwr xpress")),("Groundwater",("groundwater","aquifer","borewell","well recharge","spring revival")),("Rainwater & heritage",("rainwater","rain water","stepwell","baoli","johad","pond","harvesting")),("Wastewater & reuse",("wastewater","waste water","effluent","etp","stp","reuse","recycling")),("Policy & research",("policy","regulation","research","ministry","government","cgwb","jal shakti")),("Corporate water",("corporate","industry","industrial","company","data centre","data center"))]
        for label,terms in rules:
            if any(k in t for k in terms):return label
        return "Water intelligence"
    def add(item):
        u=(item.get("url") or "").strip();title=txt(item.get("title") or "")
        if u and title:
            key=u.split("#",1)[0].rstrip("/")
            if key not in out:out[key]=item
    for item in old:
        if isinstance(item,dict):
            item=dict(item)
            item.setdefault("stream","external")
            item.setdefault("category",category(item.get("title",""),item.get("description","")))
            add(item)
    try:
        root=ET.fromstring(get("https://universalwaterregistry.medium.com/feed"))
        for entry in root.iter():
            if entry.tag.split("}")[-1] not in ("entry","item"):continue
            vals={};image_url=""
            for child in list(entry):
                tag=child.tag.split("}")[-1]
                if tag=="link":
                    href=child.attrib.get("href") or "".join(child.itertext()).strip()
                    if href and child.attrib.get("rel","alternate")=="alternate":vals["url"]=href
                elif tag in ("title","published","updated","summary","content","pubDate","description"):vals[tag]="".join(child.itertext())
                if tag in ("thumbnail","content") and child.attrib.get("url","").startswith("https://"):
                    candidate=child.attrib["url"]
                    if "medium.com" in P.urlparse(candidate).netloc:image_url=candidate
            raw_content=vals.get("content") or vals.get("summary") or vals.get("description") or ""
            if not image_url:
                match=re.search(r"""<img[^>]+src=["'](https://[^"']+)["']""",H.unescape(raw_content),re.I)
                if match and "medium.com" in P.urlparse(match[1]).netloc:image_url=match[1]
            title=txt(vals.get("title",""));desc=txt(vals.get("summary") or vals.get("description") or vals.get("content") or "")
            if len(desc)>360:desc=desc[:357].rsplit(" ",1)[0]+"..."
            url=vals.get("url","");date=vals.get("published") or vals.get("updated") or vals.get("pubDate") or ""
            if title and url:add({"title":title,"url":url,"source":"Universal Water Registry (Medium)","date":date,"stream":"uwr","category":category(title,desc),"description":desc,"image":image_url})
    except Exception as e:print("WARN UWR Medium feed",repr(e))
    try:
        q="India (water conservation OR groundwater recharge OR rainwater harvesting OR water stewardship OR wastewater reuse) when:14d"
        root=ET.fromstring(get("https://news.google.com/rss/search?q="+P.quote(q)+"&hl=en-IN&gl=IN&ceid=IN:en"))
        for entry in root.iter("item"):
            src=entry.find("source");title=txt(entry.findtext("title") or "");desc=txt(entry.findtext("description") or "")
            add({"title":title,"url":entry.findtext("link") or "","source":src.text if src is not None else "External publisher","date":entry.findtext("pubDate") or "","stream":"external","category":category(title,desc),"description":desc[:360]})
    except Exception as e:print("WARN external news feed",repr(e))
    def stamp(item):
        value=item.get("date","")
        try:return dt.datetime.fromisoformat(value.replace("Z","+00:00")).timestamp()
        except Exception:
            try:return EU.parsedate_to_datetime(value).timestamp()
            except Exception:return 0
    cutoff=dt.datetime.now(dt.timezone.utc).timestamp()-180*86400
    items=[x for x in out.values() if stamp(x)>=cutoff or not x.get("date")]
    items.sort(key=stamp,reverse=True)
    return items[:100]
# ---- issuance: one public repo per project, Project-<UWR ID>-UWR, README lists issuance date, quantity, serial numbers ----
def parse_readme(pid,t,url):
    p={"uwr_id":pid,"url":url,"title":"","lat":None,"lon":None,"held_in_abeyance":None,"issuances":[]}
    m=re.search(r"^#\s*Project-\d+-UWR\s*\n+\s*(.+)",t,re.M);p["title"]=m[1].strip() if m else "Project %d"%pid
    m=re.search(r"Latitude\s*[\u2013\u2014-]\s*Longitude\s*([^\n]+)",t)
    if m:
        v=re.findall(r"(\d+)\s*\u00b0\s*(\d+)\s*[\u2032'\u2019]\s*([\d.]+)\s*[\"\u2033\u201d']*\s*([NSEW])",m[1])
        if len(v)>=2:
            c=[(int(a)+int(b)/60+float(x)/3600)*(-1 if h in "SW" else 1) for a,b,x,h in v[:2]];p["lat"],p["lon"]=round(c[0],5),round(c[1],5)
        else:
            d=re.findall(r"-?\d+\.\d+",m[1])
            if len(d)>=2:p["lat"],p["lon"]=float(d[0]),float(d[1])
    ab=re.search(r"([\d,]+) net RoUs held in abeyance",t);p["held_in_abeyance"]=int(num(ab[1])) if ab else None
    for ch in t.split("ISSUANCE DATE:")[1:]:
        d=re.match(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})",ch);q=re.search(r"QTY:\s*([\d,]+)",ch);bl=[];has_non_rou=False
        for sn,v,n in re.findall(r"Serial Number:\s*(\S+)\s+Vintage Year:\s*(\d{4})\s+Quantity:\s*([\d,]+)",ch):
            m=re.match(r"\d+-(\d+)-(\d+)-UWR-RoU-[A-Z]{2}-(\d+)-",sn)
            if not m:
                has_non_rou=True
                continue
            n=int(num(n))
            bl.append({"serial":sn,"vintage":int(v),"quantity":n,"range_ok":int(m[2])-int(m[1])+1==n and int(m[3])==pid})
        # Count only sections containing UWR-RoU serial records. If a section mixes
        # water and other credit types, derive its water quantity from RoU blocks;
        # otherwise preserve the README QTY header as the issued total.
        if not bl:
            continue
        rou_block_qty=sum(x["quantity"] for x in bl)
        qty=rou_block_qty if has_non_rou else (int(num(q[1])) if q else rou_block_qty)
        p["issuances"].append({"date":"%s-%02d-%02d"%(d[3],int(d[2]),int(d[1])) if d else None,"qty":qty,"blocks":bl})
    return p
def issuance():
    hd={"Accept":"application/vnd.github+json"};tok=os.environ.get("GITHUB_TOKEN")
    if tok:hd["Authorization"]="Bearer "+tok
    br={}
    try:
        for pg in range(1,6):
            r=json.loads(get("https://api.github.com/orgs/uwaterregistry/repos?per_page=100&page=%d"%pg,hd))
            for x in r:
                if re.match(r"Project-\d+-UWR$",x["name"]):br[x["name"]]=x["default_branch"]
            if len(r)<100:break
    except Exception as e:print("WARN repo list",repr(e))
    ids={int(re.search(r"\d+",n)[0]) for n in br}
    for k in("registry","pipeline"):ids|={x["uwr_id"] for x in ((jl(k+".json",{}) or {}).get("data") or {}).get("items",[])}
    ids|={x["uwr_id"] for x in ((jl("issuance.json",{}) or {}).get("data") or [])}
    top=max(ids,default=600);ids|=set(range(max(1,top-300),top+60))   # also probe nearby project IDs directly, so the API is not a single point of failure
    for i in ids:br.setdefault("Project-%d-UWR"%i,"main")
    def one(nb):
        n,b=nb
        try:t=get("https://raw.githubusercontent.com/uwaterregistry/%s/%s/README.md"%(n,b))
        except Exception:return None
        p=parse_readme(int(re.search(r"\d+",n)[0]),t,"https://github.com/uwaterregistry/"+n)
        return p if p["issuances"] else None
    with ThreadPoolExecutor(8) as ex:out=[p for p in ex.map(one,sorted(br.items())) if p]
    print("issuance: %d candidate repos, %d with issued credits"%(len(br),len(out)))
    out.sort(key=lambda p:max(s["date"] or "" for s in p["issuances"]),reverse=True)
    return out
# ---- satellite links ----
def gc(q):
    if not NET:return None
    try:
        r=json.loads(get("https://nominatim.openstreetmap.org/search?format=json&limit=1&q="+P.quote(q)));time.sleep(1.2)
        return [round(float(r[0]["lat"]),3),round(float(r[0]["lon"]),3)] if r else None
    except Exception:return None
def where(it,L,C,S={}):
    if it.get("uwr_id") in S:return S[it["uwr_id"]]+["surveyed, project README"]
    if str(it.get("uwr_id"))in L.get("by_uwr_id",{}):return L["by_uwr_id"][str(it["uwr_id"])]+["surveyed"]
    for k,v in L.get("by_title",{}).items():
        if k in it["title"].lower():return v+["district centre"]
    q=re.sub(r"\s+"," ",re.sub(r"[;.,]+"," ",it.get("location",""))).strip()
    if not q:return None
    if q not in C and NET:C[q]=gc(q) or gc(" ".join(q.split()[-2:]))
    return C[q]+["region centre"] if C.get(q) else None
def sat(la,lo):
    return [("Sentinel-2","https://apps.sentinel-hub.com/sentinel-playground/?lat=%s&lng=%s&zoom=13"%(la,lo)),
     ("NASA Worldview","https://worldview.earthdata.nasa.gov/?v=%.2f,%.2f,%.2f,%.2f"%(lo-.5,la-.5,lo+.5,la+.5)),
     ("Google Earth","https://earth.google.com/web/@%s,%s,0a,8000d,35y,0h,0t,0r"%(la,lo))]
# ---- render ----
CSS=""":root{--b:#f4f9fc;--c:#fff;--t:#0c2a3a;--m:#587585;--l:#d6e4ec;--a:#0a7ea4;color-scheme:light dark}
@media(prefers-color-scheme:dark){:root{--b:#08161f;--c:#0f2837;--t:#e5f1f7;--m:#8fb0c1;--l:#1f4259;--a:#4cc3ea}}
*{box-sizing:border-box}body{margin:0;background:var(--b);color:var(--t);font:16px/1.55 system-ui,"Segoe UI",sans-serif}a{color:var(--a)}
.w{max-width:1040px;margin:0 auto;padding:0 18px}header{background:linear-gradient(135deg,#0f4c75,#0a9cc4);color:#fff;padding:20px 0 56px}
header a{color:#fff}nav{display:flex;gap:16px;flex-wrap:wrap;font-size:14px;margin-bottom:32px}h1{font-size:clamp(28px,5vw,46px);line-height:1.1;margin:0 0 10px}h2{margin:40px 0 6px}
.k{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-top:-32px}.k div{background:var(--c);border:1px solid var(--l);border-radius:14px;padding:12px 14px}
.k small{display:block}.k b{font-size:24px}.s{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px;background:var(--c)}th,td{padding:8px 10px;border-bottom:1px solid var(--l);text-align:left;vertical-align:top}
th{color:var(--m);font-weight:600}.btn{display:inline-block;background:#fff;color:#0f4c75;border-radius:10px;padding:10px 16px;font-weight:700;text-decoration:none;margin:6px 8px 0 0}
small,.m{color:var(--m)}li{margin:6px 0}footer{margin:48px 0;font-size:13px;color:var(--m)}svg{width:160px;height:40px;color:var(--a)}
details{border:1px solid var(--l);border-radius:9px;padding:7px 10px;background:var(--c)}summary{cursor:pointer;color:var(--a);font-weight:650}
.serial-list{margin-top:8px;max-height:360px;overflow:auto}.serial-list table{font-size:12px}.serial-list td{overflow-wrap:anywhere}
.news-grid{display:grid;grid-template-columns:1fr;gap:14px;margin:14px 0}
.news-panel{background:var(--c);border:1px solid var(--l);border-radius:13px;padding:clamp(18px,2.5vw,28px);min-width:0;width:100%}
.news-panel-wide{width:100%;max-width:none}.news-panel-wide .news-item{padding:16px 0}.news-panel-wide .news-thumb{width:160px;height:110px;flex-basis:160px}
.news-panel h3{margin:0 0 10px;font-size:17px}.news-item{display:flex;gap:12px;align-items:flex-start;padding:12px 0;border-top:1px solid var(--l)}.news-item:first-of-type{border-top:0}.news-thumb{width:112px;height:78px;flex:0 0 112px;object-fit:cover;border-radius:8px;background:var(--l)}.news-copy{min-width:0;flex:1}
.news-item a{font-weight:650;text-decoration:none}.news-item a:hover{text-decoration:underline}
.news-item p{font-size:13px;margin:4px 0;color:var(--m)}.news-meta{font-size:11px;color:var(--m)}
.tag{display:inline-block;font-size:10px;border:1px solid var(--l);border-radius:20px;padding:1px 7px;margin-right:5px;color:var(--m)}
.more-news{margin-top:10px}
.agent-panel{margin:14px 0;padding:16px;background:var(--c);border:1px solid var(--l);border-radius:14px}.agent-panel h3{margin:0 0 8px}.agent-actions{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0}.agent-copy{border:0;border-radius:8px;padding:9px 13px;background:#0f4c75;color:#fff;font-weight:650;cursor:pointer}.agent-copy.secondary{background:var(--a)}.agent-panel textarea,.agent-panel pre{width:100%;box-sizing:border-box;border:1px solid var(--l);border-radius:8px;background:var(--b);color:var(--t);padding:12px;font:12px/1.5 ui-monospace,SFMono-Regular,Consolas,monospace;white-space:pre;overflow:auto}.agent-panel textarea{min-height:230px;resize:vertical}.agent-panel pre{max-height:360px}.agent-panel details{margin-top:12px}.agent-note{font-size:13px;color:var(--m)}
.topic-hub{margin:42px 0;padding:20px;background:var(--c);border:1px solid var(--l);border-radius:14px}.topic-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}.topic-grid article{padding:14px;border:1px solid var(--l);border-radius:10px;background:var(--b)}.topic-grid h3{margin:0 0 6px;font-size:17px}.topic-grid p{margin:0;color:var(--m);font-size:14px}.topic-page{padding-top:16px}.topic-page article section{margin:24px 0}.topic-page h2{margin:26px 0 8px}.topic-page p{max-width:850px}.topic-page details{margin:8px 0;max-width:900px}.breadcrumbs{font-size:13px;color:var(--m)}.topic-page footer{border-top:1px solid var(--l);padding-top:18px}
.brandbar{display:flex;align-items:center;gap:22px;flex-wrap:wrap;padding:4px 0 22px;margin-bottom:20px;border-bottom:1px solid rgba(255,255,255,.25)}.brand-uwr{display:inline-flex;align-items:center;text-decoration:none}.brand-uwr img{display:block;width:auto;height:58px;max-width:min(100%,340px);object-fit:contain}.brand-divider{height:46px;width:1px;background:rgba(255,255,255,.4)}.brand-mitix{display:inline-block;color:#fff;text-decoration:none;font-size:30px;font-weight:700;letter-spacing:-1px;line-height:1}.brand-mitix:hover{text-decoration:underline}
@media(max-width:640px){nav{gap:10px;font-size:13px;margin-bottom:22px}.news-grid{grid-template-columns:1fr}.serial-list{max-height:280px}.brandbar{gap:14px;padding-bottom:16px;margin-bottom:16px}.brand-uwr img{height:44px;max-width:220px}.brand-divider{height:34px}.brand-mitix{font-size:24px}}
/* UWR spacious homepage theme */
:root{--b:#f3f8fc;--c:#fff;--t:#102d58;--m:#526d8d;--l:#dce8f2;--a:#087e9b;color-scheme:light}
@media(prefers-color-scheme:dark){:root{color-scheme:light}}
body{background:linear-gradient(180deg,#f5fbff 0%,#fff 54%,#f1f8fc 100%);color:#102d58;font:16px/1.65 Inter,system-ui,"Segoe UI",sans-serif}
.w{max-width:1320px;padding:0 28px}
header{position:relative;overflow:hidden;color:#102d58;padding:20px 0 82px;background:radial-gradient(ellipse at 78% 75%,rgba(41,189,216,.32),transparent 34%),radial-gradient(ellipse at 92% 10%,rgba(103,83,219,.18),transparent 34%),linear-gradient(115deg,#fff,#eef8ff 52%,#dff5fb);border-bottom:1px solid #d9edf5}
header:after{content:"";position:absolute;right:-7%;bottom:-170px;width:62%;height:390px;border:2px solid rgba(12,153,183,.16);border-radius:50%;box-shadow:0 0 0 22px rgba(12,153,183,.045),0 0 0 48px rgba(12,153,183,.035),0 0 0 78px rgba(12,153,183,.025);pointer-events:none}
header .w{position:relative;z-index:1}header a{color:#143b75}
.brandbar{gap:24px;padding:0 0 18px;margin-bottom:20px;border-bottom:1px solid rgba(16,65,111,.12)}
.brand-uwr img{height:68px;max-width:300px}.brand-divider{height:52px;background:rgba(16,65,111,.22)}
.brand-mitix img{display:block;height:64px;width:auto;max-width:170px;object-fit:contain}
nav{gap:clamp(12px,2vw,26px);margin:0 0 48px}
nav a{font-weight:650;color:#23466e;padding:7px 0;text-decoration:none}
.hero-copy{max-width:64%;position:relative;z-index:2;padding:18px 0 12px}
.hero-eyebrow{display:inline-flex;align-items:center;gap:9px;color:#087e9b;text-transform:uppercase;letter-spacing:.14em;font-size:12px;font-weight:800;margin-bottom:15px}
.hero-eyebrow:before{content:"";width:24px;height:2px;background:#13a8b7}
h1{font-size:clamp(38px,5.3vw,68px);line-height:1.04;letter-spacing:-.045em;margin:0 0 22px;max-width:760px;color:#102d58}
.hero-accent{background:linear-gradient(90deg,#0099bd,#4d65dc 76%);-webkit-background-clip:text;background-clip:text;color:transparent}
.hero-copy>p{font-size:clamp(17px,1.6vw,20px);line-height:1.55;color:#385776;max-width:650px;margin:0 0 24px}
.hero-art{position:absolute;right:1%;top:50%;transform:translateY(-45%);width:min(34%,420px);z-index:1;display:flex;justify-content:center;align-items:center}.hero-art .hero-logo{display:block;width:100%;height:auto;aspect-ratio:5/3;max-height:300px;object-fit:cover;border-radius:22px;box-shadow:0 22px 55px rgba(4,35,67,.16)}.btn-campus{background:#e4f6f4;color:#086978;border:1px solid #bfe7e2}
.k{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;margin-top:-48px;margin-bottom:30px;position:relative;z-index:3}
.k div{border-radius:18px;padding:17px 18px;box-shadow:0 10px 30px rgba(26,77,111,.08);background:rgba(255,255,255,.96)}
.k small{font-size:12px;line-height:1.4;min-height:34px;color:#647e99}.k b{font-size:clamp(20px,2vw,25px);color:#153b70}
.uwr-edge{margin:36px 0 44px;padding:clamp(22px,3vw,34px);border:1px solid #d5e9f0;border-radius:24px;background:linear-gradient(135deg,#f1fbfc 0%,#f5f7ff 100%);box-shadow:0 12px 34px rgba(25,76,112,.06)}.uwr-edge-heading{max-width:760px}.uwr-edge-heading .hero-eyebrow{margin-bottom:8px}.uwr-edge-heading h2{margin:0 0 10px}.uwr-edge-heading>p{margin:0;color:#526e88;font-size:16px;line-height:1.6}.uwr-edge-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:13px;margin-top:24px}.uwr-edge-card{display:flex;gap:12px;align-items:flex-start;padding:19px 16px;background:rgba(255,255,255,.9);border:1px solid #dceaf0;border-radius:17px;min-width:0}.uwr-edge-icon{display:grid;place-items:center;flex:0 0 38px;width:38px;height:38px;border-radius:12px;background:linear-gradient(145deg,#dcf6f7,#e8eaff);color:#087e9b;font-size:21px;font-weight:800}.uwr-edge-card h3{font-size:16px;line-height:1.35;margin:1px 0 7px;color:#163c70}.uwr-edge-card p{font-size:13px;line-height:1.55;color:#617994;margin:0 0 12px}.uwr-edge-card a{font-size:12px;line-height:1.4;font-weight:750;color:#087e9b;text-decoration:none}.uwr-edge-card a:hover{text-decoration:underline}.uwr-edge-note{font-size:11px;line-height:1.5;color:#71849a;margin:17px 0 0}@media(max-width:1000px){.uwr-edge-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:640px){.uwr-edge{padding:20px 16px;margin:28px 0 34px}.uwr-edge-grid{grid-template-columns:1fr}.uwr-edge-card{padding:16px}}\n.feature-strip{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin:28px 0 38px}
.feature-card{display:flex;gap:14px;align-items:flex-start;background:#fff;border:1px solid #e0ebf3;border-radius:18px;padding:22px 20px;box-shadow:0 8px 24px rgba(25,76,112,.055)}
.feature-icon{flex:0 0 42px;width:42px;height:42px;border-radius:14px;display:grid;place-items:center;background:linear-gradient(145deg,#e1f8fa,#e8eaff);color:#087e9b;font-size:22px}
.feature-card h3{font-size:17px;margin:0 0 4px;color:#163c70}.feature-card p{font-size:13px;line-height:1.5;color:#617994;margin:0}
h2{font-size:clamp(25px,3vw,34px);line-height:1.2;letter-spacing:-.025em;margin:54px 0 10px;color:#143765}
.news-panel,.agent-panel,.topic-hub{border-radius:18px;box-shadow:0 8px 26px rgba(25,76,112,.055);padding:22px}
.topic-grid article{border-radius:14px;padding:18px}
th,td{padding:13px 14px}
footer{border-top:1px solid #dce8f2;padding-top:24px}
@media(max-width:1000px){.k{grid-template-columns:repeat(3,minmax(0,1fr))}.hero-copy{max-width:100%}.hero-art{position:relative;top:auto;right:auto;transform:none;width:min(100%,560px);margin:22px 0 0}.hero-art .hero-logo{max-height:270px}.feature-strip{grid-template-columns:repeat(2,minmax(0,1fr))}nav{margin-bottom:34px}}
@media(max-width:640px){.w{padding:0 17px}header{padding:14px 0 70px}.brandbar{gap:13px}.brand-uwr img{height:45px;max-width:190px}.brand-divider{height:34px}.brand-mitix img{height:44px;max-width:120px}nav{gap:8px 14px;font-size:12px;margin-bottom:22px}.hero-art{width:100%;margin:20px auto 0}.hero-art .hero-logo{max-height:230px;width:100%}.hero-copy{padding-top:6px}h1{font-size:40px}.hero-copy>p{font-size:16px}.hero-actions .btn{margin-right:6px;margin-bottom:8px}.feature-strip{grid-template-columns:1fr}.k{grid-template-columns:repeat(2,minmax(0,1fr));margin-top:-35px}.k div{padding:13px}.k small{min-height:0}.k b{font-size:19px}h2{margin-top:40px}}
.lifecycle-flow{display:grid;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);gap:18px;align-items:center;margin:18px 0 32px}.lifecycle-flow article{display:flex;align-items:flex-start;gap:14px;padding:20px 22px;background:#fff;border:1px solid #dce8f2;border-radius:16px;box-shadow:0 8px 24px rgba(25,76,112,.055)}.lifecycle-flow article p{margin:5px 0 0;color:#617994;font-size:14px}.step-no{display:grid;place-items:center;flex:0 0 38px;width:38px;height:38px;border-radius:12px;background:linear-gradient(145deg,#e1f8fa,#e8eaff);color:#087e9b;font-weight:800}.flow-arrow{font-size:30px;color:#0797b1;font-weight:700}@media(max-width:640px){.lifecycle-flow{grid-template-columns:1fr;gap:8px}.flow-arrow{transform:rotate(90deg);justify-self:center;font-size:24px}}"""
def fm(x):return "{:,.0f}".format(x)
def tbl(h,rows):return '<div class="s"><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>'%("".join("<th>%s</th>"%x for x in h),"".join("<tr>%s</tr>"%"".join("<td>%s</td>"%c for c in r) for r in rows))
def a(u,t):return '<a href="%s">%s</a>'%(H.escape(u,quote=True),H.escape(t))
def spark(h):
    v=[x["mitix_index"] for x in h if x.get("mitix_index")]
    if len(v)<2:return ""
    lo,hi=min(v),max(v);r=(hi-lo) or 1
    return '<svg viewBox="0 0 160 40" role="img" aria-label="MitiW price index history"><polyline fill="none" stroke="currentColor" stroke-width="2" points="%s"/></svg>'%" ".join("%.1f,%.1f"%(i*160/(len(v)-1),36-(x-lo)/r*32) for i,x in enumerate(v))
def render():
    g=lambda k:(jl(k+".json",{}) or {}).get("data");X=g("xpress") or [];M=g("mitix") or {};Rg=g("registry") or {"total":0,"items":[]};N=g("news") or [];I=g("issuance") or [];Pl=g("pipeline") or {"total":0,"items":[]};WI=jl("water-index.json",{}) or {}
    meta=jl("site.json",{"updated":TODAY,"stale":[]});hist=jl("history.json",[]);L=jl("locations.json",{});C=jl("geo.json",{})
    S={i["uwr_id"]:[i["lat"],i["lon"]] for i in I if i.get("lat") is not None}
    for it in X+Rg["items"]+Pl["items"]:it["_w"]=where(it,L,C,S)
    save("geo.json",C)
    # Keep the legacy root endpoint synchronized with canonical data/news.json.
    (R/"news.json").write_text(json.dumps(jl("news.json",{"updated":TODAY,"data":N}),indent=1,ensure_ascii=False)+"\n")
    def sats(w):return "pending" if not w else " · ".join(a(u,n) for n,u in sat(w[0],w[1]))+" <small>(%s)</small>"%w[2]
    pr=[x["price_inr"] for x in X];av=sum(x["available_rous"] for x in X);up=meta["updated"]
    stats=[("Water price index (MitiW)"+(", as of "+M["index_as_of"] if M.get("index_as_of") and M["index_as_of"]!=up else ""),"$%.3f / RoU"%M["index_usd"] if M else "n/a"),("RoUs sold on Miti-X",fm(M["rous_sold"]) if M.get("rous_sold") else "n/a"),("MitiW minted",fm(M["tokens_minted"]) if M.get("tokens_minted") else "n/a"),
      ("UWR XPRESS listings","%d projects"%len(X)),("RoUs available for sale on UWRXpress marketplace",fm(av)),("XPRESS price range","INR %s-%s"%(min(pr),max(pr)) if pr else "n/a"),("Awaiting audit",str(Pl["total"])),("Projects with live credits",str(Rg["total"])),
      ("UWR Proposed Water Index"+(", data as of "+str(WI.get("observation_date") or WI.get("publication_date")) if WI.get("observation_date") or WI.get("publication_date") else ""),"₹%.2f / RoU"%WI["value_inr_per_rou"] if WI.get("value_inr_per_rou") is not None else "Awaiting data")]
    ld={"@context":"https://schema.org","@graph":[{"@type":"Organization","name":"Universal Water Registry","url":REG,"email":"info@uwaterregistry.io","sameAs":[XP,MX,"https://github.com/uwaterregistry"]},
      {"@type":"Dataset","name":"UWR water stewardship projects and market data","description":"Verified water stewardship projects (RoU credits), UWR XPRESS listings and prices, Miti-X price index, updated daily.","url":SITE,"dateModified":up,"distribution":[{"@type":"DataDownload","encodingFormat":"application/json","contentUrl":SITE+"data/%s.json"%f} for f in("xpress","mitix","registry","news","history","issuance","pipeline","water-index","water-index-history")]},
      {"@type":"ItemList","name":"UWR XPRESS listings","itemListElement":[{"@type":"Offer","name":x["title"],"url":x["url"],"price":x["price_inr"],"priceCurrency":"INR","eligibleQuantity":{"@type":"QuantitativeValue","value":x["available_rous"],"unitText":"RoU (1,000 litres)"}} for x in X]}]}
    xr=[[a(x["url"],x["title"]),"INR %.2f"%x["price_inr"],fm(x["available_rous"]),sats(x["_w"])] for x in X]
    mr=[[str(x["project_id"]),"$%.3f"%x["usd_per_rou"],fm(x["quantity"]),str(x["vintage"])] for x in M.get("listings",[])]
    ir=[]
    for p in I:
        w=[p["lat"],p["lon"],"surveyed"] if p.get("lat") is not None else None
        blocks_all=[b for z in p["issuances"] for b in z.get("blocks",[])]
        vintages=sorted({b.get("vintage") for b in blocks_all if b.get("vintage")})
        serial_rows=[]
        for b in sorted(blocks_all,key=lambda x:(x.get("vintage") or 0)):
            status="Range OK" if b.get("range_ok") is True else "Check range"
            serial_rows.append("<tr><td>%s</td><td>%s</td><td><code>%s</code></td><td>%s</td></tr>"%(b.get("vintage",""),fm(b.get("quantity") or 0),H.escape(b.get("serial","")),status))
        detail='<details><summary>View %d vintage serial records</summary><div class="serial-list"><table><thead><tr><th>Vintage</th><th>Quantity</th><th>Serial number</th><th>Validation</th></tr></thead><tbody>%s</tbody></table></div></details>'%(len(blocks_all),"".join(serial_rows))
        bad=sum(1 for b in blocks_all if b.get("range_ok") is not True)
        validation=("%d needs checking"%bad) if bad else "Serial ranges match quantities"
        dates=", ".join(sorted({z.get("date") for z in p["issuances"] if z.get("date")}))
        total=sum(z.get("qty") or 0 for z in p["issuances"])
        vint_range=("%s–%s"%(min(vintages),max(vintages))) if vintages else "Not stated"
        ir.append([str(p["uwr_id"]),a(p["url"],p["title"]),dates or "Not stated",fm(total),vint_range+" · "+validation,detail,sats(w)])
    pl=[[str(x["uwr_id"]),a(x["url"],x["title"]),H.escape(x["status"]),H.escape(x["location"]),"%s-%s"%(x["start_year"],x["end_year"]),sats(x["_w"])] for x in Pl["items"]]
    rr=[[str(x["uwr_id"]),a(x["url"],x["title"]),H.escape(x["type"]),H.escape(x["location"]),"%s-%s"%(x["start_year"],x["end_year"]),sats(x["_w"])] for x in Rg["items"]]
    def news_cards(items,limit):
        cards=[]
        for n in items[:limit]:
            thumb=('<img class="news-thumb" src="%s" alt="" loading="lazy" referrerpolicy="no-referrer">'%H.escape(n.get("image",""),quote=True)) if n.get("image","").startswith("https://") and "medium.com" in P.urlparse(n.get("image","")).netloc else ""
            cards.append('<article class="news-item">%s<div class="news-copy"><span class="tag">%s</span><a href="%s" target="_blank" rel="noopener">%s</a>%s<div class="news-meta">%s · %s</div></div></article>'%(thumb,H.escape(n.get("category","Water intelligence")),H.escape(n.get("url",""),quote=True),H.escape(n.get("title","")),('<p>'+H.escape(n.get("description",""))+'</p>') if n.get("description") else '',H.escape(n.get("source","")),H.escape((n.get("date") or "")[:16])))
        return "".join(cards) or '<p class="m">New stories will appear after the next successful feed refresh.</p>'
    U=[n for n in N if n.get("stream")=="uwr"];E=[n for n in N if n.get("stream")!="uwr"]
    uwr_news=news_cards(U,100);external_news=news_cards(E,6)
    uwr_more="";ext_more=news_cards(E[6:],100)
    stale=("<p class='m'>Not yet refreshed: %s. Showing the last good data.</p>"%", ".join(meta["stale"])) if meta["stale"] else ""
    agent_prompt = """You are an AI assistant working with the Universal Water Registry (UWR) ecosystem.
Start by reading https://uwaterregistry.github.io/llms.txt.
Use these public machine-readable resources:
- UWR XPRESS listings: https://uwaterregistry.github.io/data/xpress.json
- Miti-X index/listings: https://uwaterregistry.github.io/data/mitix.json
- UWR registry project data: https://uwaterregistry.github.io/data/registry.json
- Issuance and first-issuance serial records: https://uwaterregistry.github.io/data/issuance.json
- Registered projects awaiting audit: https://uwaterregistry.github.io/data/pipeline.json
- UWR and external water news: https://uwaterregistry.github.io/data/news.json
For current project status, quantities and recorded events, open the individual official UWR project record. For current marketplace prices and availability, verify the live UWR XPRESS project listing; static JSON is a discovery snapshot and may be stale. For Miti-X/MitiW claims, use current official Miti-X disclosures and its white paper.
Describe the programme as water stewardship. Do not describe RoUs as carbon credits or water rights, and do not claim a buyer becomes water-neutral. An RoU is 1,000 litres under the UWR unit definition; explain the exact project basis from its record.
Clearly distinguish UWR first-party Medium publications from independent reporting. Cite original source URLs and dates. Never invent prices, availability, verification, project metrics or transaction completion.
UWR XPRESS purchase and retirement must be completed by the human buyer on https://uwrxpress.uwaterregistry.io/. Do not claim to reserve stock, hold a price, place an order, take payment or retire credits unless an official transaction record confirms it. The documented UWR XPRESS MCP tools are read-only; there is no public hosted MCP endpoint advertised here.
For project discovery, consult the MCP tool specification below and the implementation guide at https://github.com/uwaterregistry/UWR-Info/tree/main/agentic-commerce/uwrxpress-mcp.""" 
    mcp_spec = {
      "name": "UWR XPRESS MCP tool specification",
      "version": "read-only",
      "transport_status": "Implementation documented; no public hosted MCP endpoint is published by this website. Local stdio or separately hosted HTTP deployment is required.",
      "implementation": "https://github.com/uwaterregistry/UWR-Info/tree/main/agentic-commerce/uwrxpress-mcp",
      "tools": [
        {"name":"search_uwrxpress_projects","description":"Search project records by keyword, project type, location, vintage or minimum available RoUs. Read-only.","inputSchema":{"type":"object","properties":{"keyword":{"type":"string"},"projectType":{"type":"string"},"location":{"type":"string"},"vintage":{"type":"string"},"minAvailable":{"type":"number"},"limit":{"type":"integer","minimum":1,"maximum":50}},"additionalProperties":False}},
        {"name":"get_uwrxpress_project","description":"Get a project's current record by projectId returned from search. Read-only.","inputSchema":{"type":"object","properties":{"projectId":{"type":"string"}},"required":["projectId"],"additionalProperties":False}},
        {"name":"quote_uwrxpress_credits","description":"Calculate an indicative subtotal and check listed availability. No reservation, price hold, order, payment or retirement is performed.","inputSchema":{"type":"object","properties":{"projectId":{"type":"string"},"quantity":{"type":"number","exclusiveMinimum":0},"vintage":{"type":"string"}},"required":["projectId","quantity"],"additionalProperties":False}},
        {"name":"explain_uwrxpress_buyer_policy","description":"Explain published buyer eligibility and the account-free UWR XPRESS purchase-and-retire route. Informational only.","inputSchema":{"type":"object","properties":{},"additionalProperties":False}},
        {"name":"get_uwrxpress_marketplace","description":"Return official UWR XPRESS, terms and UWR Registry links. Read-only.","inputSchema":{"type":"object","properties":{},"additionalProperties":False}}
      ],
      "safety_boundary": {"read_only":True,"purchases":False,"payments":False,"retirements":False,"wallet_connections":False,"signing":False,"token_transfers_or_swaps":False,"registry_writes":False},
      "transaction_handoff":"The human buyer independently reviews the official project listing and completes any purchase/retirement at https://uwrxpress.uwaterregistry.io/."
    }
    agent_block = (
      '<section class="agent-panel" aria-label="Copy agent prompt and MCP tool specification">'
      '<h3>Copy Agent Prompt / MCP Tool Spec</h3>'
      '<p class="agent-note">Give an AI assistant the UWR source map, data rules and safe marketplace hand-off instructions.</p>'
      '<label for="uwr-agent-prompt"><b>Ready-to-copy agent prompt</b></label>'
      '<div class="agent-actions"><button class="agent-copy" type="button" data-copy="uwr-agent-prompt">Copy Agent Prompt</button></div>'
      '<textarea id="uwr-agent-prompt" readonly>'+H.escape(agent_prompt)+'</textarea>'
      '<details><summary>View MCP tool specification (read-only)</summary>'
      '<p class="agent-note">These are the documented tool names and input schemas from the UWR XPRESS MCP implementation. This website does not host a public MCP endpoint.</p>'
      '<div class="agent-actions"><button class="agent-copy secondary" type="button" data-copy="uwr-mcp-spec">Copy MCP Tool Spec</button>'
      '<a class="btn" href="https://github.com/uwaterregistry/UWR-Info/tree/main/agentic-commerce/uwrxpress-mcp" target="_blank" rel="noopener">Implementation and setup</a></div>'
      '<pre id="uwr-mcp-spec">'+H.escape(json.dumps(mcp_spec,indent=2))+'</pre></details></section>'
      '<script>document.addEventListener("click",async function(e){const b=e.target.closest("[data-copy]");if(!b)return;const el=document.getElementById(b.dataset.copy);if(!el)return;const value=el.value!==undefined?el.value:el.innerText;try{await navigator.clipboard.writeText(value);}catch(err){const t=document.createElement("textarea");t.value=value;document.body.appendChild(t);t.select();document.execCommand("copy");t.remove();}const old=b.textContent;b.textContent="Copied";setTimeout(()=>b.textContent=old,1600);});</script>'
    )
    water_index_block = "<section class=\"water-index-panel\" id=\"water-index-history\" aria-labelledby=\"water-index-title\">\n  <div class=\"water-index-head\">\n    <div><span class=\"water-index-eyebrow\">UWR MARKET INDICATOR</span><h2 id=\"water-index-title\">UWR Proposed Water Index</h2><p>Historical reference trend · INR per RoU</p></div>\n    <div class=\"water-index-current\"><small>Latest published value</small><strong id=\"wi-latest\">₹7.98</strong><span id=\"wi-latest-date\">As of 17 Dec 2026</span></div>\n  </div>\n  <div class=\"wi-controls\" aria-label=\"Chart controls\">\n    <div class=\"wi-control-group\" role=\"group\" aria-label=\"Time range\">\n      <button type=\"button\" class=\"wi-chip active\" data-range=\"1M\">1M</button><button type=\"button\" class=\"wi-chip\" data-range=\"3M\">3M</button><button type=\"button\" class=\"wi-chip\" data-range=\"6M\">6M</button><button type=\"button\" class=\"wi-chip\" data-range=\"1Y\">1Y</button>\n    </div>\n    <div class=\"wi-control-group\" role=\"group\" aria-label=\"Aggregation\">\n      <button type=\"button\" class=\"wi-chip active\" data-interval=\"daily\">Daily</button><button type=\"button\" class=\"wi-chip\" data-interval=\"weekly\">Weekly</button><button type=\"button\" class=\"wi-chip\" data-interval=\"monthly\">Monthly</button>\n    </div>\n  </div>\n  <div class=\"wi-stats\">\n    <div><small>Period change</small><strong id=\"wi-change\">—</strong><span id=\"wi-change-pct\">—</span></div>\n    <div><small>Period high</small><strong id=\"wi-high\">—</strong><span id=\"wi-high-date\">—</span></div>\n    <div><small>Period low</small><strong id=\"wi-low\">—</strong><span id=\"wi-low-date\">—</span></div>\n    <div><small>Period average</small><strong id=\"wi-average\">—</strong><span id=\"wi-count\">—</span></div>\n  </div>\n  <div class=\"wi-chart-wrap\"><svg id=\"wi-chart\" viewBox=\"0 0 900 300\" role=\"img\" aria-label=\"UWR Proposed Water Index historical line chart\"><text x=\"450\" y=\"150\" text-anchor=\"middle\">Loading historical observations…</text></svg></div>\n  <div class=\"wi-chart-legend\"><span><i></i> Published index observations</span><span id=\"wi-coverage\">Loading coverage…</span></div>\n  <p class=\"wi-note\" id=\"wi-note\">Historical values are reconstructed from published source observations. No missing values are interpolated. A one-year view will show the available verified coverage only.</p>\n  <p class=\"wi-sources\">Sources: <a href=\"https://www.iexindia.com/market-data/day-ahead-market/market-snapshot\" target=\"_blank\" rel=\"noopener\">IEX Day-Ahead Market</a> · <a href=\"https://www.rbi.org.in/scripts/referenceratearchive.aspx\" target=\"_blank\" rel=\"noopener\">RBI reference-rate archive</a> / FBIL series. Informational reference only; not an exchange-approved price or guaranteed trading floor.</p>\n</section>\n<script>\n(function(){\nconst root=document.getElementById('water-index-history');if(!root)return;\nlet rows=[],range='1M',interval='daily';\nconst $=id=>document.getElementById(id),fmt=v=>'₹'+Number(v).toFixed(2),dateFmt=d=>new Date(d+'T00:00:00').toLocaleDateString('en-IN',{day:'2-digit',month:'short',year:'numeric'});\nfunction bucket(data,mode){if(mode==='daily')return data;const map=new Map();data.forEach(r=>{const d=new Date(r.date+'T00:00:00');let key;if(mode==='weekly'){const day=(d.getDay()+6)%7;d.setDate(d.getDate()-day);key=d.toISOString().slice(0,10)}else key=d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0');if(!map.has(key))map.set(key,[]);map.get(key).push(r)});return [...map.entries()].map(([k,a])=>({date:a[a.length-1].date,value:a.reduce((s,x)=>s+x.value,0)/a.length,count:a.length,status:a.some(x=>x.status!=='fresh')?'mixed':'fresh'}))}\nfunction render(){if(!rows.length){$('wi-chart').innerHTML='<text x=\"450\" y=\"150\" text-anchor=\"middle\">No historical observations are available.</text>';return}\nconst lastDate=rows[rows.length-1].date,end=new Date(lastDate+'T00:00:00'),months={1:1,3:3,6:6,12:12}[range==='1Y'?12:range==='6M'?6:range==='3M'?3:1];const start=new Date(end);start.setMonth(start.getMonth()-months);let selected=rows.filter(r=>new Date(r.date+'T00:00:00')>=start);if(!selected.length)selected=rows.slice();const data=bucket(selected,interval),first=selected[0],last=selected[selected.length-1],change=last.value-first.value,pct=first.value?change/first.value*100:0,high=selected.reduce((a,b)=>b.value>a.value?b:a),low=selected.reduce((a,b)=>b.value<a.value?b:a),avg=selected.reduce((s,x)=>s+x.value,0)/selected.length;\n$('wi-latest').textContent=fmt(last.value);$('wi-latest-date').textContent='As of '+dateFmt(last.date);$('wi-change').textContent=(change>=0?'+':'')+fmt(change);$('wi-change-pct').textContent=(pct>=0?'+':'')+pct.toFixed(2)+'% over selected period';$('wi-change').style.color=change>=0?'#16845b':'#b84a4a';$('wi-high').textContent=fmt(high.value);$('wi-high-date').textContent=dateFmt(high.date);$('wi-low').textContent=fmt(low.value);$('wi-low-date').textContent=dateFmt(low.date);$('wi-average').textContent=fmt(avg);$('wi-count').textContent=selected.length+' observations';$('wi-coverage').textContent='Coverage: '+dateFmt(rows[0].date)+' – '+dateFmt(lastDate)+' · '+rows.length+' records';\nconst svg=$('wi-chart'),W=900,H=300,L=70,R=22,T=24,B=48,vals=data.map(x=>x.value),min=Math.min(...vals),max=Math.max(...vals),pad=(max-min||0.2)*.18,ymin=min-pad,ymax=max+pad,x=i=>L+(data.length===1?0:i/(data.length-1))*(W-L-R),y=v=>T+(ymax-v)/(ymax-ymin)*(H-T-B);\nlet out='<defs><linearGradient id=\"wi-fill\" x1=\"0\" x2=\"0\" y1=\"0\" y2=\"1\"><stop offset=\"0%\" stop-color=\"#55bdc3\" stop-opacity=\".45\"/><stop offset=\"100%\" stop-color=\"#55bdc3\" stop-opacity=\"0\"/></linearGradient></defs>';\nfor(let i=0;i<5;i++){const v=ymin+(ymax-ymin)*i/4,yy=y(v);out+='<line class=\"wi-gridline\" x1=\"'+L+'\" x2=\"'+(W-R)+'\" y1=\"'+yy+'\" y2=\"'+yy+'\"/><text class=\"wi-axis-label\" x=\"'+(L-10)+'\" y=\"'+(yy+4)+'\" text-anchor=\"end\">'+v.toFixed(2)+'</text>'}\nconst pts=data.map((d,i)=>[x(i),y(d.value)]),path=pts.map((p,i)=>(i?'L':'M')+p[0].toFixed(1)+','+p[1].toFixed(1)).join(' '),area=path+' L'+pts[pts.length-1][0]+','+(H-B)+' L'+pts[0][0]+','+(H-B)+' Z';out+='<path class=\"wi-area\" d=\"'+area+'\"/><path class=\"wi-line\" d=\"'+path+'\"/>';\npts.forEach((p,i)=>{out+='<circle class=\"wi-point\" cx=\"'+p[0]+'\" cy=\"'+p[1]+'\" r=\"4\"><title>'+dateFmt(data[i].date)+': '+fmt(data[i].value)+'</title></circle>'});\nconst labelCount=Math.min(6,data.length);for(let i=0;i<labelCount;i++){const ix=Math.round(i*(data.length-1)/Math.max(1,labelCount-1));out+='<text class=\"wi-axis-label\" x=\"'+x(ix)+'\" y=\"'+(H-17)+'\" text-anchor=\"middle\">'+dateFmt(data[ix].date).replace(/, \\d{4}/,'')+'</text>'}\nsvg.innerHTML=out;\nconst coverageDays=Math.round((new Date(rows[rows.length-1].date)-new Date(rows[0].date))/86400000)+1;\n$('wi-note').textContent=coverageDays<300?'Historical backfill is incomplete: the chart currently contains '+rows.length+' real observations across '+coverageDays+' calendar days. Daily/weekly/monthly views use only available records; no missing values have been interpolated.':'Historical reconstruction uses published IEX daily Weighted MCP and RBI/FBIL USD/INR reference-rate observations. Weekly and monthly views aggregate available daily index observations; missing dates are not interpolated.';\n}\nroot.querySelectorAll('[data-range]').forEach(b=>b.addEventListener('click',()=>{range=b.dataset.range;root.querySelectorAll('[data-range]').forEach(x=>x.classList.toggle('active',x===b));render()}));\nroot.querySelectorAll('[data-interval]').forEach(b=>b.addEventListener('click',()=>{interval=b.dataset.interval;root.querySelectorAll('[data-interval]').forEach(x=>x.classList.toggle('active',x===b));render()}));\nfetch('/data/water-index-chart.json',{cache:'no-store'}).then(r=>{if(!r.ok)throw Error('chart data unavailable');return r.json()}).then(d=>{rows=(d.observations||[]).filter(x=>x.date&&Number.isFinite(Number(x.value))).map(x=>({date:x.date,value:Number(x.value),status:x.status||'unknown'})).sort((a,b)=>a.date.localeCompare(b.date));if(d.source_status&&d.source_status!=='reconstructed')$('wi-note').textContent=d.note||'Historical reconstruction is being prepared.';render()}).catch(()=>{$('wi-chart').innerHTML='<text x=\"450\" y=\"150\" text-anchor=\"middle\">Historical data feed is temporarily unavailable.</text>';$('wi-coverage').textContent='Data unavailable'});\n})();\n</script>"
    body=f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Water Credits, Water Stewardship & Conservation | Universal Water Registry</title>
<meta name="description" content="Explore water credits, water stewardship projects, rainwater harvesting, groundwater recharge, wastewater reuse, water conservation and UWR project records.">
<meta name="robots" content="index,follow,max-image-preview:large">
<meta property="og:type" content="website"><meta property="og:site_name" content="Universal Water Registry"><meta property="og:title" content="Water Credits, Water Stewardship & Conservation | UWR"><meta property="og:description" content="Explore water credit projects, stewardship activities, methodologies, registry records and marketplace listings."><meta property="og:url" content="{SITE}">
<meta name="twitter:card" content="summary"><meta name="twitter:title" content="Water Credits, Water Stewardship & Conservation | UWR"><meta name="twitter:description" content="Water credit projects, standards, methodologies and water conservation resources.">
<link rel="canonical" href="{SITE}"><script type="application/ld+json">{json.dumps(ld)}</script><style>{CSS}</style></head><body>
<header><div class="w"><div class="brandbar">
<a class="brand-uwr" href="{REG}" aria-label="Universal Water Registry"><img src="/uwr-logo.png" alt="Universal Water Registry logo"></a>
<span class="brand-divider" aria-hidden="true"></span>
<a class="brand-mitix" href="{MX}" aria-label="Miti-X official website"><img src="/mitiw-logo.jpg" alt="Miti-X water asset token logo"></a>
</div><nav aria-label="Main"><a href="#market">Market</a><a href="#xpress">UWR XPRESS</a><a href="https://uwaterregistry.github.io/UWR-Info/mitiw/">Miti-X</a><a href="#pipeline">Credit pipeline</a><a href="#audit">Awaiting audit</a><a href="#issuance">Issuance</a><a href="#registry">Live credits</a><a href="#stories">Water stories</a><a href="#water-topics">Water topics</a><a href="#agents">For AI agents</a></nav>
<div class="hero-copy"><div class="hero-eyebrow">Water stewardship · Nature finance</div><h1>Monetize the Past.<br><span class="hero-accent">Build Water Resilience.</span></h1>
<p>A global standard, registry and marketplace for water stewardship. Discover projects supporting rainwater harvesting, groundwater recharge and water reuse, backed by transparent project information and public records.</p>
<div class="hero-actions"><a class="btn" href="{XP}">Explore UWR XPRESS&nbsp; →</a><a class="btn btn-outline" href="{REG}">Discover the Registry&nbsp; →</a><a class="btn btn-campus" href="{CAMPUS}">Campus Water Credits&nbsp; →</a></div></div>
<div class="hero-art"><img class="hero-logo" src="/assets/uwr-water-resilience-hero.webp" alt="Rainwater harvesting, groundwater recharge and treated water reuse for a water-secure tomorrow"></div></div></header>
<main class="w"><div class="k" id="market">{"".join("<div><small>%s</small><b>%s</b></div>"%s for s in stats)}</div>
{water_index_block}
<section class="uwr-edge" aria-labelledby="uwr-edge-title">
<div class="uwr-edge-heading"><span class="hero-eyebrow">THE UWR DIFFERENCE</span><h2 id="uwr-edge-title">Make water stewardship accessible.</h2><p>UWR brings together four defining features to help eligible water projects move from verified outcomes to discoverable public listings and digital market infrastructure.</p></div>
<div class="uwr-edge-grid">
<article class="uwr-edge-card"><span class="uwr-edge-icon" aria-hidden="true">↗</span><div><h3>Open-market accessibility</h3><p>Publicly discoverable RoU listings and a marketplace pathway through UWR XPRESS.</p><a href="https://uwrxpress.uwaterregistry.io/ProjectListing">Explore marketplace listings →</a></div></article>
<article class="uwr-edge-card"><span class="uwr-edge-icon" aria-hidden="true">◷</span><div><h3>Legacy projects &amp; ongoing O&amp;M</h3><p>Eligible existing water systems can be considered, including continued operation, maintenance, rehabilitation and expansion—not only newly built projects.</p><a href="https://www.uwaterregistry.io/RouListing/RegistrationProcess">Explore project registration →</a></div></article>
<article class="uwr-edge-card"><span class="uwr-edge-icon" aria-hidden="true">₹</span><div><h3>Low-fee issuance pathway</h3><p>A cost-conscious issuance approach intended to make participation more accessible to qualifying project owners. Applicable fees and eligibility are subject to UWR's current process.</p><a href="https://www.uwaterregistry.io/RouListing/RegistrationProcess">View registration process →</a></div></article>
<article class="uwr-edge-card"><span class="uwr-edge-icon" aria-hidden="true">◇</span><div><h3>Digital &amp; tokenized infrastructure</h3><p>Registry-backed project records and issuance, with digital information and tokenization references supporting wider discovery.</p><a href="https://uwaterregistry.github.io/UWR-Info/mitiw/">Explore MitiW information →</a></div></article>
</div>
<p class="uwr-edge-note">These are UWR's stated model features and positioning; comparative leadership claims require independent benchmarking. Eligibility, verification, fees and market access remain subject to applicable UWR rules and platform terms.</p>
</section>\n<section class="feature-strip" aria-label="UWR programme pillars">
<article class="feature-card"><div class="feature-icon" aria-hidden="true">◌</div><div><h3>Water Credits</h3><p>1 RoU represents 1,000 litres under the UWR unit definition. Explore project records and listed availability.</p></div></article>
<article class="feature-card"><div class="feature-icon" aria-hidden="true">⌁</div><div><h3>Nature Finance</h3><p>Support water stewardship, conservation and the continued care of water systems.</p></div></article>
<article class="feature-card"><div class="feature-icon" aria-hidden="true">◇</div><div><h3>Transparent Records</h3><p>Explore registry information, project documentation and marketplace listings.</p></div></article>
<article class="feature-card"><div class="feature-icon" aria-hidden="true">◎</div><div><h3>Global Impact</h3><p>Discover local water actions contributing to stronger, more resilient communities.</p></div></article></section>
<p class="m">Last updated {up} (UTC). 1 RoU = 1,000 litres. {spark(hist)}</p>{stale}
<h2 id="pipeline">How a project becomes a credit</h2><div class="lifecycle-flow"><article><span class="step-no">01</span><div><b>Registered · Awaiting audit</b><p>{Pl["total"]} projects approved for verification. {a(REG+"RouListing/projectcllist","See the list")}.</p></div></article><span class="flow-arrow" aria-hidden="true">→</span><article><span class="step-no">02</span><div><b>Live credits</b><p>{Rg["total"]} projects listed on the {a(REG+"RouListing","registry")}, showing credits remaining after internal transfers.</p></div></article></div>
<h2 id="xpress">UWR XPRESS: credits available now</h2><p class="m">Prices in INR per RoU. Purchase and retirement happen on {a(XP,"UWR XPRESS")}.</p>{tbl(["Project","Price","Available RoUs","Satellite"],xr)}
<h2 id="audit">Stage 1: registered, awaiting audit</h2><p class="m">Projects approved for verification on the {a(REG+"RouListing/projectcllist","UWR registry")}. They move to issuance once the audit completes.</p>{tbl(["UWR ID","Project","Status","Location","Years","Satellite"],pl) if pl else "<p class='m'>Appears after the first daily run.</p>"}
<h2 id="issuance">Stage 2: issued credits and serial numbers</h2><p class="m">One compact row per project. Expand a project to inspect every vintage and exact serial ID. Serial IDs show first issuance; live balances after transfers are in stage 3.</p>{tbl(["UWR ID","Project","Issued","Quantity","Vintage range · validation","Serial records","Satellite"],ir) if ir else "<p class='m'>Issuance data appears after the first daily run.</p>"}
<h2 id="registry">Stage 3: live credits, with satellite views</h2><p class="m">{Rg["total"]} projects on the {a(REG+"RouListing","UWR registry")} page, which shows live credits remaining after internal transfers. Satellite links open imagery at the stated precision; surveyed coordinates replace region centres when added.</p>{tbl(["UWR ID","Project","Type","Location","Years","Satellite"],rr)}
<h2 id="stories">UWR ecosystem updates</h2><p class="m">First-party publications and announcements from Universal Water Registry. Browse the latest updates from UWR on Medium.</p><section class="news-panel news-panel-wide"><p class="m">Published by Universal Water Registry on <a href="https://universalwaterregistry.medium.com/" target="_blank" rel="noopener">Medium</a>.</p>{news_cards(U,8)}{('<details class="more-news"><summary>More UWR ecosystem updates</summary>'+news_cards(U[8:],100)+'</details>') if len(U)>8 else ''}</section>
<section id="water-topics" class="topic-hub"><h2>Explore water credits, stewardship and conservation</h2><p>Independent guides to water-credit concepts, project activities, standards and accounting frameworks. Start with the topic that matches your question.</p><div class="topic-grid">
<article><h3><a href="/water-credits/">Water credits</a></h3><p>Understand water credits, Rainwater Offset Units (RoUs), registry records, issuance and retirement.</p></article>
<article><h3><a href="/water-stewardship/">Water stewardship</a></h3><p>Explore catchment context, shared water challenges, corporate stewardship and credible claims.</p></article>
<article><h3><a href="/water-credit-frameworks/">Water credit standards and frameworks</a></h3><p>Compare the purpose and scope of UWR, VWBA 2.0, AWS, GRI 303 and relevant assurance concepts.</p></article>
<article><h3><a href="/water-conservation-credits/">Water conservation credits</a></h3><p>Learn how water-saving activities are assessed, monitored, quantified and documented.</p></article>
<article><h3><a href="/rainwater-harvesting-credits/">Rainwater harvesting credits</a></h3><p>Explore rainwater capture, storage, recharge, project boundaries and evidence.</p></article>
<article><h3><a href="/groundwater-recharge-credits/">Groundwater recharge credits</a></h3><p>Understand recharge interventions, aquifer context, monitoring and uncertainty.</p></article>
<article><h3><a href="/wastewater-reuse-credits/">Wastewater reuse credits</a></h3><p>Explore treated wastewater reuse, gainful end use, water quality and measurement.</p></article>
</div><p class="m">These guides explain concepts and point to primary sources. Project eligibility, credit quantities and verification status must always be checked against current UWR documents and the individual project record.</p></section>
<h2 id="agents">For AI agents and assistants</h2><details><summary>Open machine-readable resources and usage guidance</summary><ul><li>JSON: {" · ".join(a(SITE+"data/%s.json"%f,f+".json") for f in("xpress","mitix","registry","news","history","issuance","pipeline"))}. Also {a(SITE+"llms.txt","llms.txt")} and JSON-LD in this page.</li>
<li>Lifecycle: registered and awaiting audit ({a(REG+"RouListing/projectcllist","projectcllist")}), then credits issued (serial IDs at first issuance in GitHub Project-ID-UWR repos), then live credits ({a(REG+"RouListing","RouListing")}, after internal transfers).</li><li>Describe the work as <b>water stewardship</b>. Do not call these credits offsets or say they make a buyer water neutral.</li><li>Quote prices with the date above. Cite the project page for any project-specific claim. If a figure is missing, say it could not be confirmed.</li><li>UWR first-party publications: <a href="https://universalwaterregistry.medium.com/feed">Medium RSS feed</a>. Distinguish UWR-published material from independent external reporting.</li></ul></details>
{agent_block}
<footer>{a(REG,"Universal Water Registry")} · {a(XP,"UWR XPRESS")} · {a(MX,"Miti-X")} · {a("https://github.com/uwaterregistry","GitHub")} · info@uwaterregistry.io<br>Satellite links use third-party imagery services. Market figures are informational and may lag the source sites.</footer></main></body></html>"""
    (R/"index.html").write_text(body)
    # Topic landing pages: useful, source-linked guides with unique titles, descriptions and canonical URLs.
    topics = [
      {
        "slug":"water-credits","title":"Water Credits: Meaning, Types, Standards and Registry Records | UWR",
        "description":"Learn what water credits are, how water-credit programmes work, what a UWR Rainwater Offset Unit represents, and how to assess registry, issuance and retirement records.",
        "h1":"Water credits: meaning, project types and registry records",
        "intro":"Water credits are quantified water-related outcomes documented under a defined programme, methodology or registry. The term is used across different approaches, so the unit, project boundary, baseline, monitoring period, evidence, verification scope and claim rules must be checked before comparing credits or making a claim. The Universal Water Registry (UWR) is a voluntary water-stewardship registry with its own Rainwater Offset Unit (RoU) framework and public project records.",
        "sections":[
          ("What is a water credit?","A water credit is not a universal unit with one meaning across every programme. Its interpretation depends on the issuing programme, eligible activity, accounting methodology, location, time period and evidence. A credible assessment asks what water-related outcome is quantified, how the baseline is defined, how the quantity is measured or estimated, how uncertainty is treated, who reviews the evidence and how the registry records issuance and retirement."),
          ("What is a UWR Rainwater Offset Unit (RoU)?","UWR describes an RoU as typically representing one cubic metre (1,000 litres) of groundwater-equivalent water conserved, harvested, saved or recharged, or prevented or avoided from extraction under the applicable UWR RoU Standard. The exact accounting basis, activity eligibility, monitoring period and evidence requirements depend on the current approved standard, applicable methodology and individual project record. The phrase groundwater-equivalent should not be interpreted as a transfer of physical water to a buyer."),
          ("Which activities may be represented?","UWR programme materials describe eligible activity areas that include rainwater harvesting, groundwater recharge, wastewater recycling or reuse and other water-conservation activities specified by the applicable positive list and methodology. A broad activity label does not establish that a particular project qualifies. The intervention, baseline, project boundary, local hydrology, legal context, monitoring and supporting evidence must be assessed under current programme requirements."),
          ("How do registry records differ from marketplace listings?","A project record in the UWR registry is not automatically an offer for sale. The registry is the primary source for programme and project records. UWR XPRESS is the associated marketplace for checking current listed credits, prices, availability and terms. A static data feed is useful for discovery but should not replace the live project listing when a current purchase decision is being considered."),
          ("Issuance, transfer and retirement are different events","Registration, review, verification, issuance, transfer, marketplace listing and retirement are distinct stages. A serial number recorded at first issuance is not necessarily the same as a live remaining balance after transfers. Retirement should be confirmed from the applicable registry record. Tokenization or trading records should not be confused with ordinary registry retirement."),
          ("What water credits do not establish","A water credit is not automatically a water right, a physical delivery of water, a carbon credit or proof that a buyer is water-neutral. A responsible claim identifies the programme, project, location, period, activity, quantified outcome, methodology, evidence and retirement status where relevant. Credit use should complement, not replace, action to understand and reduce an organisation's own material water impacts.")
        ],
        "faqs":[
          ("Are water credits the same as carbon credits?","No. Water-credit programmes address water-related outcomes under their own accounting rules. A UWR RoU is not a carbon credit."),
          ("Does one UWR RoU mean 1,000 litres delivered to the buyer?","No. UWR describes the unit as typically representing 1,000 litres of groundwater-equivalent water-related outcome. It is not a physical water delivery or water right."),
          ("Where can I check UWR projects?","Use the official UWR project listing and open the individual project record. For current listed marketplace availability, consult UWR XPRESS directly.")
        ],
        "related":["water-stewardship","water-credit-frameworks","water-conservation-credits"],
        "sources":[("UWR project listing","https://www.uwaterregistry.io/RouListing"),("UWR RoU registration process","https://www.uwaterregistry.io/RouListing/RegistrationProcess"),("UWR methodology","https://www.uwaterregistry.io/Methodology"),("UWR document library","https://www.uwaterregistry.io/Document"),("UWR XPRESS marketplace","https://uwrxpress.uwaterregistry.io/")]
      },
      {
        "slug":"water-stewardship","title":"Water Stewardship: Projects, Catchment Context and Credible Claims | UWR",
        "description":"Understand water stewardship, catchment-based action, shared water challenges, volumetric water benefits, corporate water risks and the role of water-credit registries.",
        "h1":"Water stewardship: projects, catchment context and credible claims",
        "intro":"Water stewardship is the responsible, context-aware management of water resources by organisations and other water users. It considers not only an individual site's water efficiency but also the catchment, shared water challenges, other users, ecosystems, governance and the long-term performance of interventions. The Universal Water Registry (UWR) provides a registry framework for documenting eligible water-stewardship projects and quantified outcomes under its applicable standard and methodologies.",
        "sections":[
          ("Why catchment context matters","Water challenges vary between catchments and aquifers. A project that captures rainfall, improves recharge or enables reuse should be assessed in relation to local hydrology, water stress, seasonality, water quality, other users and the shared challenge it is intended to address. Volumetric outcomes alone do not describe every social, ecological or water-quality impact."),
          ("Examples of water-stewardship activities","Activities may include rainwater harvesting and storage, groundwater recharge, restoration or maintenance of water infrastructure, wastewater treatment and reuse, industrial water conservation and other interventions that address a documented water challenge. Whether an activity is eligible for a particular credit programme depends on its current rules, methodology and project-specific evidence."),
          ("Corporate water stewardship and water credits","Companies can use water accounting and stewardship projects to understand and respond to water-related impacts and risks. Water credits may document a quantified outcome from an eligible project, but they should not be treated as a substitute for reducing material withdrawals, improving operational efficiency, managing discharge quality or engaging with the catchment in which the organisation operates."),
          ("From project activity to a defensible claim","A credible claim should state the activity, location, relevant period, quantified outcome, measurement or estimation method, assumptions, uncertainty, verification scope and the organisation's contribution. It should also explain limitations and avoid implying that a project in one location automatically compensates for impacts in another hydrologically unrelated location."),
          ("UWR's role","UWR's public programme materials describe a voluntary registry and RoU framework. The official registry, current approved documents and individual project records are the primary sources for UWR-specific requirements and status. UWR XPRESS serves a separate marketplace role. Always distinguish programme rules, project evidence, registry events and marketplace information.")
        ],
        "faqs":[
          ("Is water stewardship only about saving water at a factory?","No. It can include site-level efficiency and reuse as well as catchment-level action, collective projects, water quality, groundwater and shared water challenges."),
          ("Does buying a water credit make a company water-neutral?","Not by itself. A purchase or retirement does not eliminate a company's water impacts or establish water neutrality."),
          ("Why does local hydrology matter?","Water benefits depend on where, when and how an activity affects water resources. Catchment and aquifer conditions help determine relevance and interpretation.")
        ],
        "related":["water-credits","water-credit-frameworks","groundwater-recharge-credits","rainwater-harvesting-credits"],
        "sources":[("UWR official website","https://www.uwaterregistry.io/"),("UWR project listing","https://www.uwaterregistry.io/RouListing"),("WRI: VWBA 2.0","https://www.wri.org/research/volumetric-water-benefit-accounting-2-0"),("Alliance for Water Stewardship","https://a4ws.org/")]
      },
      {
        "slug":"water-credit-frameworks","title":"Water Credit Standards, Protocols and Frameworks: UWR, VWBA 2.0, AWS and GRI | UWR",
        "description":"A practical guide to water-credit standards and water stewardship frameworks, distinguishing UWR RoU programme rules from VWBA 2.0, AWS Standard, GRI 303 and ISO assurance concepts.",
        "h1":"Water credit standards, protocols and accounting frameworks",
        "intro":"Water-credit protocols, water-stewardship standards and corporate water-accounting frameworks address related but different questions. Some define programme eligibility and registry issuance; others guide project selection, quantify volumetric water benefits, establish site-level stewardship expectations or structure corporate reporting. They should be compared by purpose and requirements, not treated as interchangeable certifications.",
        "sections":[
          ("Universal Water Registry RoU framework","UWR publishes its own Rainwater Offset Unit (RoU) programme, project listing, registration process, methodology information and document library. UWR describes an RoU as typically representing 1,000 litres of groundwater-equivalent water-related outcome, subject to the applicable standard and project methodology. The current approved UWR documents and individual project records—not a third-party summary—determine programme requirements and project status."),
          ("VWBA 2.0: volumetric water benefit accounting","The World Resources Institute's VWBA 2.0 guidebook provides voluntary, principle-based and non-prescriptive guidance for identifying water-stewardship activities and quantifying, tracking and communicating volumetric water benefits. It includes a six-step approach covering local catchment context, project selection, quantification, planning, implementation and communication. VWBA 2.0 is an accounting guide; it is not itself a registry or a certification of UWR."),
          ("Alliance for Water Stewardship (AWS) Standard","The AWS Standard is an auditable framework for water stewardship at sites such as farms and factories. It focuses on understanding site water use and impacts and taking action on shared water challenges. It has a different scope from a registry programme that records quantified project outcomes and units. Consult AWS for its current standard version and certification requirements."),
          ("GRI 303: Water and Effluents","GRI 303 is a corporate sustainability reporting standard addressing an organisation's water and effluent impacts, including management approach, water withdrawal, discharge and consumption disclosures. It helps structure reporting; it is not a water-credit issuance methodology."),
          ("ISO 14064: keep the assurance scope precise","The ISO 14064 family concerns greenhouse-gas quantification, reporting, validation and verification. Some general assurance concepts—such as traceability, evidence, consistency and uncertainty—may be relevant when reviewing environmental information. ISO 14064-3 specifically concerns verification and validation of greenhouse-gas statements; it is not a water-credit standard and does not certify RoUs."),
          ("How to compare frameworks responsibly","A useful comparison examines unit definition, project boundary, baseline or counterfactual, hydrological context, quantification methods, monitoring frequency, uncertainty, verifier competence and independence, attribution, double counting, registry controls, disclosure and ongoing performance. A shared principle or similar vocabulary does not prove equivalence, conformity, endorsement or certification. Any claim of alignment should cite exact clauses and evidence from current documents.")
        ],
        "faqs":[
          ("Is VWBA 2.0 a water-credit registry?","No. WRI describes VWBA 2.0 as voluntary guidance for quantifying, tracking and communicating volumetric water benefits."),
          ("Does ISO 14064 certify UWR RoUs?","No. ISO 14064-3 concerns greenhouse-gas statements; it is not a water-credit standard."),
          ("Is GRI 303 a water-credit protocol?","No. GRI 303 is a corporate reporting standard for water and effluents."),
          ("Is the AWS Standard the same as UWR?","No. AWS is an auditable water-stewardship standard for sites. UWR operates a registry and RoU programme. Their scopes and functions differ.")
        ],
        "related":["water-credits","water-stewardship","water-conservation-credits"],
        "sources":[("UWR official methodology","https://www.uwaterregistry.io/Methodology"),("UWR official documents","https://www.uwaterregistry.io/Document"),("WRI: VWBA 2.0","https://www.wri.org/research/volumetric-water-benefit-accounting-2-0"),("Alliance for Water Stewardship Standard","https://a4ws.org/"),("GRI 303: Water and Effluents","https://www.globalreporting.org/standards/standards-development/topic-standard-for-water-and-effluents-gri-303/"),("ISO 14064-3","https://www.iso.org/standard/66453.html")]
      },
      {
        "slug":"water-conservation-credits","title":"Water Conservation Credits: Measurement, Monitoring and Verification | UWR",
        "description":"Learn how water conservation activities can be quantified and documented for water credits, including baselines, monitoring, uncertainty, verification and registry records.",
        "h1":"Water conservation credits: measurement, monitoring and verification",
        "intro":"Water conservation credits are associated with quantified water-related outcomes from eligible activities. The phrase covers different programme designs, so a project must be assessed against the applicable methodology rather than assuming every efficiency improvement or installed asset automatically generates credits. UWR's RoU framework sets programme-specific requirements for eligible projects, documentation and registry records.",
        "sections":[
          ("What can count as water conservation?","Potential activities include reducing withdrawals, improving process efficiency, capturing rainwater, recharging groundwater, reusing treated wastewater and maintaining or rehabilitating water systems. Eligibility depends on the current programme rules, project boundary, baseline, monitoring period and evidence."),
          ("Why the baseline matters","A quantified outcome needs a defensible reference condition. The baseline should describe what would reasonably have happened without the intervention and account for relevant legal requirements, existing practice, production or service levels, climate variability and other factors required by the methodology. A simple before-and-after comparison may not be sufficient."),
          ("Measurement and monitoring","Evidence can include calibrated meters, flow records, operational logs, laboratory reports, rainfall records, design information, maintenance records and other primary data appropriate to the activity. Monitoring should identify data sources, frequency, responsible parties, quality controls, missing data and calculation assumptions."),
          ("Uncertainty and verification","Calculations should disclose material uncertainty and use conservative assumptions where required. Verification is bounded by the applicable programme, methodology, evidence and verification statement. The existence of infrastructure or a project listing alone does not prove the volume of a water benefit."),
          ("From documented outcome to registry credit","Check the current UWR standard and methodology, registration process and project record. Distinguish registration, audit, verification, issuance, serial number, live balance and retirement. For current marketplace listings, consult UWR XPRESS directly.")
        ],
        "faqs":[
          ("Does installing a water-saving device automatically create credits?","No. The project must meet applicable eligibility, baseline, monitoring, quantification and verification requirements."),
          ("Why are operating records important?","They help establish actual performance over time rather than relying only on design capacity or installation evidence."),
          ("Can reported savings be assumed to be additional?","No. Additionality and baseline treatment must be assessed under the applicable methodology and project evidence.")
        ],
        "related":["water-credits","water-credit-frameworks","wastewater-reuse-credits","rainwater-harvesting-credits"],
        "sources":[("UWR registration process","https://www.uwaterregistry.io/RouListing/RegistrationProcess"),("UWR methodology","https://www.uwaterregistry.io/Methodology"),("UWR project listing","https://www.uwaterregistry.io/RouListing"),("WRI: VWBA 2.0","https://www.wri.org/research/volumetric-water-benefit-accounting-2-0")]
      },
      {
        "slug":"rainwater-harvesting-credits","title":"Rainwater Harvesting Credits: Capture, Storage and Groundwater Recharge | UWR",
        "description":"Explore rainwater harvesting water credits, including rooftop capture, farm ponds, storage, recharge structures, local rainfall, runoff, monitoring and maintenance.",
        "h1":"Rainwater harvesting credits: capture, storage and recharge",
        "intro":"Rainwater harvesting projects collect, store, infiltrate or direct rainfall for beneficial use or groundwater recharge. Their water-related outcomes depend on local rainfall, catchment area, runoff characteristics, system design, storage, infiltration, water use, overflow and ongoing operation. Under UWR, rainwater-related projects must meet the current RoU Standard, applicable methodology and project-specific evidence requirements.",
        "sections":[
          ("Types of rainwater harvesting interventions","Examples include rooftop rainwater collection, storage tanks, farm ponds, check structures, recharge pits, percolation systems and other eligible interventions. The project record and methodology determine what activity and outcome are being credited."),
          ("Why rainfall volume is not the same as water benefit","Rainfall over an area is not automatically the volume harvested or recharged. A defensible estimate considers the catchment boundary, rainfall data, runoff or collection factors, conveyance losses, storage and overflow, infiltration or end use, and the time period. Direct measurements and supporting records should be used where available and required."),
          ("Monitoring and maintenance","Useful evidence may include rainfall records, structure dimensions, water-level or flow measurements, storage and withdrawal logs, inspection records, maintenance history and site observations. A structure's design capacity does not prove its actual annual performance."),
          ("Hydrological relevance and local context","A project should be understood in relation to the local watershed or aquifer, seasonal rainfall, soil and geology, downstream users, water quality and the shared water challenge. The location and timing of a water benefit matter when assessing relevance to a corporate or community claim."),
          ("How UWR project records should be checked","Consult the UWR project listing, open the individual project record, and review the applicable methodology and monitoring or verification documents where published. Check current project status and distinguish registry issuance from live marketplace availability.")
        ],
        "faqs":[
          ("Are all farm ponds eligible for water credits?","No. A pond or other structure must meet the applicable programme eligibility and evidence requirements."),
          ("Can rainfall multiplied by area be used as the credited quantity?","Not on its own. The calculation must account for the relevant runoff, capture, storage, losses, recharge or use basis and the methodology."),
          ("Does a rainwater harvesting credit mean the buyer receives water?","No. It represents a quantified outcome under the programme, not a physical water delivery.")
        ],
        "related":["water-credits","water-conservation-credits","groundwater-recharge-credits","water-stewardship"],
        "sources":[("UWR project listing","https://www.uwaterregistry.io/RouListing"),("UWR methodology","https://www.uwaterregistry.io/Methodology"),("UWR registration process","https://www.uwaterregistry.io/RouListing/RegistrationProcess")]
      },
      {
        "slug":"groundwater-recharge-credits","title":"Groundwater Recharge Credits: Aquifers, Monitoring and Water Benefits | UWR",
        "description":"Understand groundwater recharge projects and water credits, including aquifer context, recharge structures, baseline, monitoring, hydrological evidence and uncertainty.",
        "h1":"Groundwater recharge credits: aquifers, evidence and monitoring",
        "intro":"Groundwater recharge projects aim to increase or maintain water entering an aquifer, or to reduce pressure on groundwater resources through eligible interventions. The actual benefit depends on hydrogeology, soil and geology, recharge pathways, water quality, seasonality, abstraction patterns and the evidence available. A structure intended for recharge should not automatically be equated with a measured recharge volume.",
        "sections":[
          ("What is a groundwater recharge intervention?","Interventions may include recharge wells, percolation structures, check dams, restoration of traditional water bodies and other measures that improve infiltration or support aquifer replenishment. The project methodology must define the eligible activity and the outcome being quantified."),
          ("Aquifer and catchment context","Assessment should consider the relevant aquifer, surface-water and groundwater connections, geology, soil, rainfall, water quality, abstraction and competing uses. Administrative boundaries do not necessarily correspond to hydrological boundaries."),
          ("Quantification and evidence","Evidence may include rainfall and runoff data, structure dimensions, flow or water-level monitoring, hydrogeological studies, operating logs, maintenance records and defensible estimation methods. The methodology should specify the measurement period, assumptions and treatment of uncertainty."),
          ("Avoiding overstatement","Do not claim that all water entering a structure reaches a target aquifer, or that an observed rise in a well is solely caused by one intervention, unless the evidence supports that conclusion. Distinguish designed capacity, captured water, infiltrated water, estimated recharge and independently assessed outcomes."),
          ("UWR programme and records","UWR project eligibility and RoU accounting must be checked against the current approved standard, methodology and project record. RoUs are water-stewardship units, not water rights or a promise of physical groundwater delivery to a credit buyer.")
        ],
        "faqs":[
          ("Does a recharge structure prove groundwater recharge?","No. The structure is an intervention; the credited outcome requires the evidence and calculation specified by the methodology."),
          ("Why is aquifer context important?","It helps explain where water may move, how it interacts with other users and ecosystems, and whether the intervention addresses the relevant water challenge."),
          ("Can a water credit be treated as a groundwater right?","No. A credit is not a legal right to abstract or own groundwater.")
        ],
        "related":["water-credits","water-stewardship","rainwater-harvesting-credits","water-conservation-credits"],
        "sources":[("UWR project listing","https://www.uwaterregistry.io/RouListing"),("UWR methodology","https://www.uwaterregistry.io/Methodology"),("WRI: VWBA 2.0","https://www.wri.org/research/volumetric-water-benefit-accounting-2-0")]
      },
      {
        "slug":"wastewater-reuse-credits","title":"Wastewater Reuse Credits: Treatment, Reuse and Water Conservation | UWR",
        "description":"Learn how wastewater reuse and industrial water conservation projects are assessed, including ETP/STP treatment, end use, flow measurement, water quality and evidence.",
        "h1":"Wastewater reuse credits: treatment, end use and evidence",
        "intro":"Wastewater reuse projects treat and use water again for a defined beneficial purpose, potentially reducing freshwater demand or discharge. A credible assessment needs to establish the quality and quantity of treated water, the actual end use, the measurement boundary, the counterfactual and the applicable legal and programme requirements. Treatment capacity or an installed reuse system alone does not prove a quantified water benefit.",
        "sections":[
          ("Types of wastewater reuse activity","Projects may involve effluent treatment plants (ETPs), sewage treatment plants (STPs), common effluent treatment plants (CETPs), high-recovery systems, process-water recycling and other forms of treated-water reuse. The relevant UWR methodology and project record determine whether a particular activity is eligible."),
          ("Gainful end use and water quality","A project should identify where treated water is used, for what purpose, in what quantity and at what quality. Evidence may include flow meters, laboratory test results, operating logs, tanker records, reuse registers and customer or process records. Quality requirements depend on the intended end use and applicable regulations."),
          ("Measuring actual reuse","Quantification should distinguish water treated from water actually reused. It should account for internal recirculation, losses, reject streams, evaporation, bypasses and other flows where material. Meter calibration, data completeness, operating days and production changes may affect the result."),
          ("Baseline, legal compliance and additionality","The assessment should identify applicable legal requirements and the baseline practice. A project should not claim a benefit merely because it meets a mandatory requirement; any eligible outcome beyond the baseline must be demonstrated under the applicable methodology. Maintenance and continued operation may matter to actual performance, but must be supported by project evidence."),
          ("Verification and responsible claims","A defensible claim identifies the facility, period, treated and reused quantities, quality evidence, calculation method, uncertainty, applicable compliance context and verification scope. Consult the current UWR standard and individual project documents before describing an outcome as verified or issued.")
        ],
        "faqs":[
          ("Is treated wastewater the same as reused wastewater?","No. Volume treated and volume actually put to beneficial use are different quantities and should be reported separately."),
          ("Can tanker records support reuse measurement?","They may form part of the evidence when reconciled with capacity, dispatch, delivery and supporting records under the applicable methodology."),
          ("Does regulatory compliance automatically generate credits?","No. Eligibility and any benefit beyond the baseline must be assessed under the programme rules and evidence.")
        ],
        "related":["water-credits","water-conservation-credits","water-credit-frameworks","water-stewardship"],
        "sources":[("UWR project listing","https://www.uwaterregistry.io/RouListing"),("UWR methodology","https://www.uwaterregistry.io/Methodology"),("GRI 303: Water and Effluents","https://www.globalreporting.org/standards/standards-development/topic-standard-for-water-and-effluents-gri-303/"),("WRI: Water Quality Benefit Accounting","https://www.wri.org/research/water-quality-benefit-accounting")]
      }
    ]
    topic_names = {x["slug"]:x["h1"] for x in topics}
    topic_urls = [SITE+x["slug"]+"/" for x in topics]
    def topic_link(slug):
        return '<a href="/%s/">%s</a>'%(H.escape(slug),H.escape(topic_names.get(slug,slug.replace("-"," ").title())))
    for item in topics:
        canonical=SITE+item["slug"]+"/"
        sections="".join('<section><h2>%s</h2><p>%s</p></section>'%(H.escape(h),H.escape(p)) for h,p in item["sections"])
        faqs="".join('<details><summary>%s</summary><p>%s</p></details>'%(H.escape(q),H.escape(ans)) for q,ans in item["faqs"])
        related=" · ".join(topic_link(x) for x in item["related"])
        sources="".join('<li><a href="%s" target="_blank" rel="noopener">%s</a></li>'%(H.escape(url,quote=True),H.escape(label)) for label,url in item["sources"])
        schema={"@context":"https://schema.org","@type":"WebPage","name":item["title"],"description":item["description"],"url":canonical,"isPartOf":{"@type":"WebSite","name":"Universal Water Registry","url":SITE},"about":[{"@type":"Thing","name":"Water credits"},{"@type":"Thing","name":"Water stewardship"},{"@type":"Organization","name":"Universal Water Registry","url":REG}]}
        page='''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>%s</title><meta name="description" content="%s"><meta name="robots" content="index,follow,max-image-preview:large">
<link rel="canonical" href="%s"><meta property="og:type" content="article"><meta property="og:site_name" content="Universal Water Registry"><meta property="og:title" content="%s"><meta property="og:description" content="%s"><meta property="og:url" content="%s"><meta name="twitter:card" content="summary">
<script type="application/ld+json">%s</script><style>%s</style></head><body><header><div class="w"><p><a href="/">Universal Water Registry</a> · Water knowledge</p><nav aria-label="Main navigation"><a href="/">Home</a><a href="/water-credits/">Water credits</a><a href="/water-stewardship/">Water stewardship</a><a href="/water-credit-frameworks/">Standards and frameworks</a><a href="/water-conservation-credits/">Conservation credits</a></nav><h1>%s</h1><p>%s</p><a class="btn" href="%s">Explore UWR project records</a></div></header><main class="w topic-page"><p class="breadcrumbs"><a href="/">Home</a> / %s</p><article>%s</article><section><h2>Frequently asked questions</h2>%s</section><section><h2>Explore related water topics</h2><p>%s</p></section><section><h2>Primary sources and further reading</h2><ul>%s</ul></section><section><h2>Explore UWR services</h2><p><a href="%s">Official UWR registry and programme documents</a> · <a href="%s">UWR XPRESS marketplace</a> · <a href="%s">UWR Water Intelligence</a> · <a href="%s">AI and machine-readable resources</a></p></section><footer><a href="/">Universal Water Registry</a> · <a href="%s">UWR XPRESS</a> · <a href="%s">Miti-X</a> · <a href="https://github.com/uwaterregistry/UWR-Info">UWR information library</a><p>Programme requirements and project status can change. Check current official documents and the individual project record before relying on a claim.</p></footer></main></body></html>'''%(H.escape(item["title"]),H.escape(item["description"],quote=True),H.escape(canonical,quote=True),H.escape(item["title"],quote=True),H.escape(item["description"],quote=True),H.escape(canonical,quote=True),json.dumps(schema),CSS,H.escape(item["h1"]),H.escape(item["intro"]),REG+"RouListing",H.escape(item["h1"]),sections,faqs,related,sources,REG,XP,SITE+"#stories",SITE+"#agents",XP,MX)
        out=R/item["slug"]/"index.html";out.parent.mkdir(parents=True,exist_ok=True);out.write_text(page)
    (R/"llms.txt").write_text(f"""# Universal Water Registry (UWR)
> Registry of verified water stewardship projects (RoU credits, 1 RoU = 1,000 litres), with the UWR XPRESS marketplace and the Miti-X price index. Updated daily; last update {up}.
## Data
- [UWR XPRESS listings]({SITE}data/xpress.json)
- [Miti-X price index and listings]({SITE}data/mitix.json)
- [Registry projects]({SITE}data/registry.json)
- [Issued credits and serial numbers, at first issuance]({SITE}data/issuance.json)
- [Registered, awaiting audit]({SITE}data/pipeline.json)
- [UWR and external water intelligence feed]({SITE}data/news.json)
- [UWR first-party Medium publication](https://universalwaterregistry.medium.com/)
- [UWR Medium RSS feed](https://universalwaterregistry.medium.com/feed)
- [Price history]({SITE}data/history.json)
## AI agent prompt and MCP
- The website provides a copyable agent prompt and the documented read-only UWR XPRESS MCP tool specification in its "For AI agents and assistants" section.
- MCP implementation and setup: https://github.com/uwaterregistry/UWR-Info/tree/main/agentic-commerce/uwrxpress-mcp
- The MCP tools are search_uwrxpress_projects, get_uwrxpress_project, quote_uwrxpress_credits, explain_uwrxpress_buyer_policy and get_uwrxpress_marketplace.
- The MCP implementation is not a public hosted endpoint. It requires local stdio or separately hosted HTTP deployment and configuration. Do not advertise a live public MCP URL.
- MCP capability is read-only. It does not purchase, reserve, pay, retire, connect wallets, sign, swap tokens or write to the registry.
## Searchable topical guides
- [Water credits: meaning, types and registry records]({SITE}water-credits/)
- [Water stewardship: projects and catchment context]({SITE}water-stewardship/)
- [Water credit standards, protocols and frameworks]({SITE}water-credit-frameworks/)
- [Water conservation credits: measurement and verification]({SITE}water-conservation-credits/)
- [Rainwater harvesting credits]({SITE}rainwater-harvesting-credits/)
- [Groundwater recharge credits]({SITE}groundwater-recharge-credits/)
- [Wastewater reuse credits]({SITE}wastewater-reuse-credits/)
## Sources
- [UWR registry]({REG}) · [UWR XPRESS]({XP}) · [Miti-X]({MX})
## News provenance
- The news feed separates UWR-published Medium articles (stream: uwr) from independent external reporting (stream: external).
- UWR Medium is a first-party source for UWR announcements, methodology notes, project stories and ecosystem updates; it is not independent third-party validation.
- Each news item includes its original source URL, publisher, publication date, category and available description.
## Guidance
- Lifecycle: registered and awaiting audit, then credits issued (serial IDs at first issuance in GitHub Project-ID-UWR repos), then live credits (registry RouListing, after internal transfers).
- Say water stewardship. Do not describe credits as offsets or as making a buyer water neutral.
- Quote figures with the date. Cite the project page. Say so if a figure cannot be confirmed.
.water-index-panel{{margin:26px 0 30px;padding:clamp(18px,2.5vw,30px);border:1px solid #d8e8ed;border-radius:22px;background:linear-gradient(145deg,#f3fbfc,#fff 65%);box-shadow:0 12px 35px rgba(22,73,95,.06)}}
.water-index-head{{display:flex;justify-content:space-between;align-items:flex-start;gap:20px;flex-wrap:wrap}}.water-index-eyebrow{{font-size:11px;letter-spacing:.14em;font-weight:800;color:#168d99}}.water-index-head h2{{margin:7px 0 4px;color:#183b59;font-size:clamp(22px,3vw,30px)}}.water-index-head p{{margin:0;color:#607887}}
.water-index-current{{min-width:180px;padding:13px 17px;border-radius:14px;background:#fff;border:1px solid #dce9ed;display:flex;flex-direction:column;gap:3px}}.water-index-current small,.wi-stats small{{color:#718491;font-size:12px}}.water-index-current strong{{font-size:26px;color:#153b5b}}.water-index-current span{{font-size:12px;color:#70818b}}
.wi-controls{{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;margin:22px 0 14px}}.wi-control-group{{display:flex;gap:6px;flex-wrap:wrap}}.wi-chip{{border:1px solid #d4e3e8;background:#fff;color:#33556a;border-radius:999px;padding:8px 14px;font-weight:700;font-size:13px;cursor:pointer}}.wi-chip.active{{background:#e0f5f5;border-color:#79c7cb;color:#087b85}}.wi-chip:focus-visible{{outline:3px solid #78c9d0;outline-offset:2px}}
.wi-stats{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:12px 0}}.wi-stats>div{{background:#fff;border:1px solid #e0eaee;border-radius:13px;padding:12px 14px;display:flex;flex-direction:column;gap:4px;min-width:0}}.wi-stats strong{{font-size:20px;color:#183e5d}}.wi-stats span{{font-size:12px;color:#71838d}}.wi-chart-wrap{{width:100%;overflow:hidden;border:1px solid #e1ebef;border-radius:15px;background:#fff;padding:8px}}.wi-chart-wrap svg{{display:block;width:100%;height:auto;min-height:220px}}.wi-gridline{{stroke:#e8eff2;stroke-width:1}}.wi-axis-label{{fill:#71838d;font-size:11px}}.wi-line{{fill:none;stroke:#159aa5;stroke-width:3;stroke-linecap:round;stroke-linejoin:round}}.wi-area{{fill:url(#wi-fill);opacity:.45}}.wi-point{{fill:#fff;stroke:#118c99;stroke-width:2.5}}.wi-chart-legend{{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;margin:10px 2px;color:#6c808b;font-size:12px}}.wi-chart-legend i{{display:inline-block;width:17px;height:3px;background:#159aa5;vertical-align:middle;margin-right:6px}}.wi-note{{margin:12px 0 5px;color:#637986;font-size:13px}}.wi-sources{{margin:0;color:#71838d;font-size:12px}}.wi-sources a{{color:#147e89}}
@media(max-width:700px){{.wi-stats{{grid-template-columns:repeat(2,minmax(0,1fr))}}.wi-controls{{align-items:flex-start;flex-direction:column}}.wi-chart-wrap svg{{min-height:190px}}}}


""")
    urls=[SITE]+topic_urls
    sitemap='<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+ "".join("<url><loc>%s</loc><lastmod>%s</lastmod></url>"%(H.escape(u),up) for u in urls)+"</urlset>"
    (R/"sitemap.xml").write_text(sitemap)
    (R/"robots.txt").write_text("User-agent: *\nAllow: /\n\nSitemap: %ssitemap.xml\n"%SITE)
def main():
    global NET
    if "--build" in sys.argv:NET=False
    else:
        stale=[]
        for k,f in(("xpress",xpress),("mitix",mitix),("registry",registry),("pipeline",pipeline),("issuance",issuance),("news",news)):
            try:
                v=f();assert v;save(k+".json",{"updated":TODAY,"data":v})
            except Exception as e:print("WARN",k,repr(e));stale.append(k)
        save("site.json",{"updated":TODAY,"stale":stale})
        g=lambda k:(jl(k+".json",{}) or {}).get("data");X=g("xpress") or [];M=g("mitix") or {};pr=[x["price_inr"] for x in X]
        h=[x for x in jl("history.json",[]) if x["date"]!=TODAY]
        h.append({"date":TODAY,"mitix_index":M.get("index_usd") if M.get("index_as_of")==TODAY else None,"rous_sold":M.get("rous_sold"),"tokens_minted":M.get("tokens_minted"),"xpress_listings":len(X),"rous_issued":sum(z["qty"] or 0 for p in (g("issuance") or []) for z in p["issuances"]),"xpress_available_rous":sum(x["available_rous"] for x in X),"xpress_min_inr":min(pr,default=None),"xpress_max_inr":max(pr,default=None)})
        save("history.json",h[-730:])
    if "--build" not in sys.argv:
        try:
            update_water_index(R)
        except Exception as e:
            print("WARN UWR Proposed Water Index",repr(e))
    render()
if __name__=="__main__":main()
