#!/usr/bin/env python3
"""UWR daily updater. python scripts/update.py [--build]
Fetches UWR registry, UWR XPRESS, MitiX, India water news -> data/*.json -> index.html, llms.txt, sitemap.xml.
--build re-renders from saved data without network."""
from concurrent.futures import ThreadPoolExecutor
import json,os,re,sys,time,html as H,datetime as dt,pathlib,urllib.parse as P,urllib.request as U,xml.etree.ElementTree as ET,email.utils as EU
R=pathlib.Path(__file__).resolve().parent.parent;D=R/"data";D.mkdir(exist_ok=True)
TODAY=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
SITE="https://uwaterregistry.github.io/";XP="https://uwrxpress.uwaterregistry.io/";REG="https://www.uwaterregistry.io/";MX="https://www.miti-x.io/"
CAMPUS="https://uwaterregistry.github.io/Universal-Water-Registry-XPRESS/"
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
            vals={}
            for child in list(entry):
                tag=child.tag.split("}")[-1]
                if tag=="link":
                    href=child.attrib.get("href") or "".join(child.itertext()).strip()
                    if href and child.attrib.get("rel","alternate")=="alternate":vals["url"]=href
                elif tag in ("title","published","updated","summary","content","pubDate","description"):vals[tag]="".join(child.itertext())
            title=txt(vals.get("title",""));desc=txt(vals.get("summary") or vals.get("description") or vals.get("content") or "")
            if len(desc)>360:desc=desc[:357].rsplit(" ",1)[0]+"..."
            url=vals.get("url","");date=vals.get("published") or vals.get("updated") or vals.get("pubDate") or ""
            if title and url:add({"title":title,"url":url,"source":"Universal Water Registry (Medium)","date":date,"stream":"uwr","category":category(title,desc),"description":desc})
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
        d=re.match(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})",ch);q=re.search(r"QTY:\s*([\d,]+)",ch);bl=[]
        for sn,v,n in re.findall(r"Serial Number:\s*(\S+)\s+Vintage Year:\s*(\d{4})\s+Quantity:\s*([\d,]+)",ch):
            m=re.match(r"\d+-(\d+)-(\d+)-UWR-RoU-[A-Z]{2}-(\d+)-",sn);n=int(num(n))
            bl.append({"serial":sn,"vintage":int(v),"quantity":n,"range_ok":bool(m) and int(m[2])-int(m[1])+1==n and int(m[3])==pid})
        p["issuances"].append({"date":"%s-%02d-%02d"%(d[3],int(d[2]),int(d[1])) if d else None,"qty":int(num(q[1])) if q else None,"blocks":bl})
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
.news-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px;margin:14px 0}
.news-panel{background:var(--c);border:1px solid var(--l);border-radius:13px;padding:14px;min-width:0}
.news-panel h3{margin:0 0 10px;font-size:17px}.news-item{padding:10px 0;border-top:1px solid var(--l)}.news-item:first-of-type{border-top:0}
.news-item a{font-weight:650;text-decoration:none}.news-item a:hover{text-decoration:underline}
.news-item p{font-size:13px;margin:4px 0;color:var(--m)}.news-meta{font-size:11px;color:var(--m)}
.tag{display:inline-block;font-size:10px;border:1px solid var(--l);border-radius:20px;padding:1px 7px;margin-right:5px;color:var(--m)}
.more-news{margin-top:10px}
.agent-panel{margin:14px 0;padding:16px;background:var(--c);border:1px solid var(--l);border-radius:14px}.agent-panel h3{margin:0 0 8px}.agent-actions{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0}.agent-copy{border:0;border-radius:8px;padding:9px 13px;background:#0f4c75;color:#fff;font-weight:650;cursor:pointer}.agent-copy.secondary{background:var(--a)}.agent-panel textarea,.agent-panel pre{width:100%;box-sizing:border-box;border:1px solid var(--l);border-radius:8px;background:var(--b);color:var(--t);padding:12px;font:12px/1.5 ui-monospace,SFMono-Regular,Consolas,monospace;white-space:pre;overflow:auto}.agent-panel textarea{min-height:230px;resize:vertical}.agent-panel pre{max-height:360px}.agent-panel details{margin-top:12px}.agent-note{font-size:13px;color:var(--m)}
.brandbar{display:flex;align-items:center;gap:22px;flex-wrap:wrap;padding:4px 0 22px;margin-bottom:20px;border-bottom:1px solid rgba(255,255,255,.25)}.brand-uwr{display:inline-flex;align-items:center;text-decoration:none}.brand-uwr img{display:block;width:auto;height:58px;max-width:min(100%,340px);object-fit:contain}.brand-divider{height:46px;width:1px;background:rgba(255,255,255,.4)}.brand-mitix{display:inline-block;color:#fff;text-decoration:none;font-size:30px;font-weight:700;letter-spacing:-1px;line-height:1}.brand-mitix:hover{text-decoration:underline}
@media(max-width:640px){nav{gap:10px;font-size:13px;margin-bottom:22px}.news-grid{grid-template-columns:1fr}.serial-list{max-height:280px}.brandbar{gap:14px;padding-bottom:16px;margin-bottom:16px}.brand-uwr img{height:44px;max-width:220px}.brand-divider{height:34px}.brand-mitix{font-size:24px}}"""
def fm(x):return "{:,.0f}".format(x)
def tbl(h,rows):return '<div class="s"><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>'%("".join("<th>%s</th>"%x for x in h),"".join("<tr>%s</tr>"%"".join("<td>%s</td>"%c for c in r) for r in rows))
def a(u,t):return '<a href="%s">%s</a>'%(H.escape(u,quote=True),H.escape(t))
def spark(h):
    v=[x["mitix_index"] for x in h if x.get("mitix_index")]
    if len(v)<2:return ""
    lo,hi=min(v),max(v);r=(hi-lo) or 1
    return '<svg viewBox="0 0 160 40" role="img" aria-label="MitiW price index history"><polyline fill="none" stroke="currentColor" stroke-width="2" points="%s"/></svg>'%" ".join("%.1f,%.1f"%(i*160/(len(v)-1),36-(x-lo)/r*32) for i,x in enumerate(v))
def render():
    g=lambda k:(jl(k+".json",{}) or {}).get("data");X=g("xpress") or [];M=g("mitix") or {};Rg=g("registry") or {"total":0,"items":[]};N=g("news") or [];I=g("issuance") or [];Pl=g("pipeline") or {"total":0,"items":[]}
    meta=jl("site.json",{"updated":TODAY,"stale":[]});hist=jl("history.json",[]);L=jl("locations.json",{});C=jl("geo.json",{})
    S={i["uwr_id"]:[i["lat"],i["lon"]] for i in I if i.get("lat") is not None}
    for it in X+Rg["items"]+Pl["items"]:it["_w"]=where(it,L,C,S)
    save("geo.json",C)
    # Keep the legacy root endpoint synchronized with canonical data/news.json.
    (R/"news.json").write_text(json.dumps(jl("news.json",{"updated":TODAY,"data":N}),indent=1,ensure_ascii=False)+"\n")
    def sats(w):return "pending" if not w else " · ".join(a(u,n) for n,u in sat(w[0],w[1]))+" <small>(%s)</small>"%w[2]
    pr=[x["price_inr"] for x in X];av=sum(x["available_rous"] for x in X);up=meta["updated"]
    stats=[("Water price index (MitiW)"+(", as of "+M["index_as_of"] if M.get("index_as_of") and M["index_as_of"]!=up else ""),"$%.3f / RoU"%M["index_usd"] if M else "n/a"),("RoUs sold on Miti-X",fm(M["rous_sold"]) if M.get("rous_sold") else "n/a"),("MitiW minted",fm(M["tokens_minted"]) if M.get("tokens_minted") else "n/a"),
      ("UWR XPRESS listings","%d projects"%len(X)),("RoUs available",fm(av)),("XPRESS price range","INR %s-%s"%(min(pr),max(pr)) if pr else "n/a"),("Awaiting audit",str(Pl["total"])),("Projects with issued credits",str(len(I))),("Live credits listed",str(Rg["total"])),("RoUs issued (first issuance)",fm(sum(z["qty"] or 0 for p in I for z in p["issuances"])) if I else "n/a")]
    ld={"@context":"https://schema.org","@graph":[{"@type":"Organization","name":"Universal Water Registry","url":REG,"email":"info@uwaterregistry.io","sameAs":[XP,MX,"https://github.com/uwaterregistry"]},
      {"@type":"Dataset","name":"UWR water stewardship projects and market data","description":"Verified water stewardship projects (RoU credits), UWR XPRESS listings and prices, Miti-X price index, updated daily.","url":SITE,"dateModified":up,"distribution":[{"@type":"DataDownload","encodingFormat":"application/json","contentUrl":SITE+"data/%s.json"%f} for f in("xpress","mitix","registry","news","history","issuance","pipeline")]},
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
            cards.append('<article class="news-item"><span class="tag">%s</span><a href="%s" target="_blank" rel="noopener">%s</a>%s<div class="news-meta">%s · %s</div></article>'%(H.escape(n.get("category","Water intelligence")),H.escape(n.get("url",""),quote=True),H.escape(n.get("title","")),('<p>'+H.escape(n.get("description",""))+'</p>') if n.get("description") else '',H.escape(n.get("source","")),H.escape((n.get("date") or "")[:16])))
        return "".join(cards) or '<p class="m">New stories will appear after the next successful feed refresh.</p>'
    U=[n for n in N if n.get("stream")=="uwr"];E=[n for n in N if n.get("stream")!="uwr"]
    uwr_news=news_cards(U,4);external_news=news_cards(E,6)
    uwr_more=news_cards(U[4:],100);ext_more=news_cards(E[6:],100)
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
    body=f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Universal Water Registry: verified water stewardship projects, credits and prices</title>
<meta name="description" content="Live data on UWR water stewardship projects, UWR XPRESS listings and prices, and the Miti-X water price index. Updated daily.">
<link rel="canonical" href="{SITE}"><script type="application/ld+json">{json.dumps(ld)}</script><style>{CSS}</style></head><body>
<header><div class="w"><div class="brandbar"><a class="brand-uwr" href="{REG}" aria-label="Universal Water Registry"><img src="https://www.miti-x.io/uwr.svg" alt="Universal Water Registry logo"></a><span class="brand-divider" aria-hidden="true"></span><a class="brand-mitix" href="{MX}" aria-label="Miti-X official website">Miti-X</a></div><nav aria-label="Main"><a href="#market">Market</a><a href="#xpress">UWR XPRESS</a><a href="#miti-x">Miti-X</a><a href="#pipeline">Credit pipeline</a><a href="#audit">Awaiting audit</a><a href="#issuance">Issuance</a><a href="#registry">Live credits</a><a href="#stories">India stories</a><a href="#agents">For AI agents</a></nav>
<h1>Verified water stewardship, in one live view</h1><p>Projects verified on the Universal Water Registry, credits you can buy and retire on UWR XPRESS, and the Miti-X water price index. Data refreshed daily.</p>
<a class="btn" href="{XP}">Buy and retire on UWR XPRESS</a><a class="btn" href="{MX}">Miti-X</a><a class="btn" href="{CAMPUS}">Student tool</a></div></header>
<main class="w"><div class="k" id="market">{"".join("<div><small>%s</small><b>%s</b></div>"%s for s in stats)}</div>
<p class="m">Last updated {up} (UTC). 1 RoU = 1,000 litres. {spark(hist)}</p>{stale}
<h2 id="pipeline">How a project becomes a credit</h2><ol><li><b>Registered, awaiting audit:</b> {Pl["total"]} projects approved for verification. {a(REG+"RouListing/projectcllist","See the list")}.</li><li><b>Credits issued:</b> {len(I)} projects so far with serial IDs recorded at first issuance in public GitHub repos, from the {a("https://github.com/uwaterregistry","UWR GitHub")}.</li><li><b>Live credits:</b> {Rg["total"]} projects listed on the {a(REG+"RouListing","registry")}, which shows credits remaining after internal transfers.</li></ol>
<h2 id="xpress">UWR XPRESS: credits available now</h2><p class="m">Prices in INR per RoU. Purchase and retirement happen on {a(XP,"UWR XPRESS")}.</p>{tbl(["Project","Price","Available RoUs","Satellite"],xr)}
<h2 id="miti-x">Miti-X listings and price index</h2><p class="m">Index and listings from {a(MX,"miti-x.io")}. Informational only, not investment advice.</p>{tbl(["Project ID","USD per RoU","Quantity","Vintage"],mr)}
<h2 id="audit">Stage 1: registered, awaiting audit</h2><p class="m">Projects approved for verification on the {a(REG+"RouListing/projectcllist","UWR registry")}. They move to issuance once the audit completes.</p>{tbl(["UWR ID","Project","Status","Location","Years","Satellite"],pl) if pl else "<p class='m'>Appears after the first daily run.</p>"}
<h2 id="issuance">Stage 2: issued credits and serial numbers</h2><p class="m">One compact row per project. Expand a project to inspect every vintage and exact serial ID. Serial IDs show first issuance; live balances after transfers are in stage 3.</p>{tbl(["UWR ID","Project","Issued","Quantity","Vintage range · validation","Serial records","Satellite"],ir) if ir else "<p class='m'>Issuance data appears after the first daily run.</p>"}
<h2 id="registry">Stage 3: live credits, with satellite views</h2><p class="m">{Rg["total"]} projects on the {a(REG+"RouListing","UWR registry")} page, which shows live credits remaining after internal transfers. Satellite links open imagery at the stated precision; surveyed coordinates replace region centres when added.</p>{tbl(["UWR ID","Project","Type","Location","Years","Satellite"],rr)}
<h2 id="stories">UWR Water Intelligence</h2><p class="m">First-party UWR publications are shown separately from independent external reporting. Feeds refresh automatically every six hours.</p><div class="news-grid"><section class="news-panel"><h3>UWR ecosystem updates</h3><p class="m">Published by Universal Water Registry on <a href="https://universalwaterregistry.medium.com/" target="_blank" rel="noopener">Medium</a>.</p>{uwr_news}{('<details class="more-news"><summary>More UWR updates</summary>'+uwr_more+'</details>') if len(U)>4 else ''}</section><section class="news-panel"><h3>Global water intelligence</h3><p class="m">Independent reporting and external water-sector sources.</p>{external_news}{('<details class="more-news"><summary>More external stories</summary>'+ext_more+'</details>') if len(E)>6 else ''}</section></div>
<h2 id="agents">For AI agents and assistants</h2><details><summary>Open machine-readable resources and usage guidance</summary><ul><li>JSON: {" · ".join(a(SITE+"data/%s.json"%f,f+".json") for f in("xpress","mitix","registry","news","history","issuance","pipeline"))}. Also {a(SITE+"llms.txt","llms.txt")} and JSON-LD in this page.</li>
<li>Lifecycle: registered and awaiting audit ({a(REG+"RouListing/projectcllist","projectcllist")}), then credits issued (serial IDs at first issuance in GitHub Project-ID-UWR repos), then live credits ({a(REG+"RouListing","RouListing")}, after internal transfers).</li><li>Describe the work as <b>water stewardship</b>. Do not call these credits offsets or say they make a buyer water neutral.</li><li>Quote prices with the date above. Cite the project page for any project-specific claim. If a figure is missing, say it could not be confirmed.</li><li>UWR first-party publications: <a href="https://universalwaterregistry.medium.com/feed">Medium RSS feed</a>. Distinguish UWR-published material from independent external reporting.</li></ul></details>
{agent_block}
<footer>{a(REG,"Universal Water Registry")} · {a(XP,"UWR XPRESS")} · {a(MX,"Miti-X")} · {a("https://github.com/uwaterregistry","GitHub")} · info@uwaterregistry.io<br>Satellite links use third-party imagery services. Market figures are informational and may lag the source sites.</footer></main></body></html>"""
    (R/"index.html").write_text(body)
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
""")
    (R/"sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>%s</loc><lastmod>%s</lastmod></url></urlset>'%(SITE,up))
    (R/"robots.txt").write_text("User-agent: *\nAllow: /\nSitemap: %ssitemap.xml\n"%SITE)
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
    render()
if __name__=="__main__":main()
