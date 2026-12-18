"""Check WoW Forever announcements. Store links, times and rule matches only."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import html, json, re, time, urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

FORUM="https://us.forums.blizzard.com/en/wow/t/"
TOPIC=FORUM+"2403040"
TRACKER="https://www.warcrafttavern.com/blue-tracker/forever/rss/"
# Codes are stable across the website and the in-game reader.
patterns={
 "H":r"\b(herbs?|herbalism|black lotus|gromsblood|golden sansam|dreamfoil|silversage|plaguebloom|icecap|demonsage|marefoil)\b",
 "M":r"\bmana potions?\b",
 "A":r"\b(flasks?|potions?|elixirs?|alchemy)\b",
 "O":r"\b(mining|ore|ores|thorium|mithril|smelting)\b",
 "L":r"\b(leather|skinning|hides?|leatherworking)\b",
 "C":r"\b(cloth|runecloth|mageweave|silk cloth|linen cloth)\b",
 "E":r"\b(disenchant\w*|enchanting materials|arcane dust|nexus crystal|eternal essence|illusion dust)\b",
 "F":r"\b(food|fish|fishing|cooking)\b",
 "R":r"\b(pattern|recipes?|formula|schematic|plans|bind-on-pickup)\b",
 "G":r"\bauction house\b.{0,65}\b(fee|deposit|cut|commission|tax)\b"
}
effect=re.compile(r"increas|decreas|more often|less often|drop|bonus|harvest|yield|reduc|double|craft|gather|no longer|chance|reagent|sell for|availability|cost|rate|require|auction house|amount|spawn",re.I)
def plain(text):
    return " ".join(html.unescape(re.sub(r"<[^>]*>"," ",text)).split())
def codes(body):
    found=set()
    for chunk in re.split(r"</(?:li|p|h[1-6])>|<br\s*/?>|(?<=[.!?])\s+",body,flags=re.I):
        s=plain(chunk).lower()
        if not effect.search(s):continue
        for code,pattern in patterns.items():
            if re.search(pattern,s):
                if code=="A" and ("mana potion" in s or "writ" in s):continue
                if code=="F" and "mana potion" in s:continue
                found.add(code)
    return "".join(sorted(found))
def get(url):
    req=urllib.request.Request(url,headers={"User-Agent":"KaelMarket/1.0 (+https://github.com/kaelvex05/kael-market)"})
    with urllib.request.urlopen(req,timeout=15) as response:
        return response.read(5000000)
def iso(s):return int(datetime.fromisoformat(s.replace("Z","+00:00")).timestamp())
def record(stamp,title,url,body,source):
    return dict(ts=stamp,title=plain(title)[:120],url=url,source=source,codes=codes(body))
def forum():
    topic=json.loads(get(TOPIC+".json"))
    if "forever" not in topic["title"].lower():raise ValueError("wrong topic")
    rows=[]
    for p in topic["post_stream"]["posts"]:
        if p["post_number"]!=1 and not p.get("staff") and not p.get("moderator") and not p.get("admin"):continue
        if p["post_number"]==1:
            parts=re.split(r"((?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, 20\d{2})",plain(p["cooked"]))
            for i in range(1,min(len(parts)-1,15),2):
                ts=int(datetime.strptime(parts[i],"%B %d, %Y").replace(tzinfo=timezone.utc).timestamp())
                rows.append(record(ts,"Forever hotfixes · "+parts[i],TOPIC,parts[i+1],"Blizzard"))
        else:
            rows.append(record(iso(p["created_at"]),topic["title"],TOPIC+"/"+str(p["post_number"]),p["cooked"],"Blizzard"))
    if not rows:raise ValueError("no staff posts")
    return rows
def blues():
    base="https://us.forums.blizzard.com/en/wow/"
    cat=int(json.loads(get(TOPIC+".json"))["category_id"])
    feed=json.loads(get(base+"c/"+str(cat)+".json"))
    topics=feed["topic_list"]["topics"]
    staff={p["id"] for p in feed.get("users",[]) if p.get("moderator") or p.get("admin") or p.get("primary_group_name") in ["Blizzard","Community"]}
    print("Forum category",cat,"read",len(topics),"entries, known staff",len(staff))
    rows=[]
    for item in topics:
        if item["id"]==2403040 or not item.get("posters"):continue
        if not (item["posters"][0]["user_id"] in staff or item.get("pinned") or "forever" in item["title"].lower()):continue
        link=FORUM+str(int(item["id"]))
        doc=json.loads(get(link+".json"))
        for p in doc["post_stream"]["posts"]:
            if not (p.get("staff") or p.get("moderator") or p.get("admin")):continue
            rows.append(record(iso(p.get("updated_at") or p["created_at"]),doc["title"],link+"/"+str(int(p["post_number"])),p["cooked"],"Blizzard staff"))
    return rows
def tracker():
    data=get(TRACKER).decode("utf-8","replace")
    links=re.findall(r'href="(https://www.warcrafttavern.com/blue-tracker/[^"]+)"',data)
    if "<rss" not in data:
        raise ValueError("HTML "+str(len(links))+" links "+str([x.split("blue-tracker/")[-1] for x in links][:6])[:85])
    root=ET.fromstring(data)
    rows=[]
    for node in root.findall(".//item")[:30]:
        url=node.findtext("link","")
        if not url.startswith(("https://www.warcrafttavern.com/","https://us.forums.blizzard.com/","https://eu.forums.blizzard.com/")):continue
        body=node.findtext("{http://purl.org/rss/1.0/modules/content/}encoded") or node.findtext("description","")
        title=node.findtext("title","")
        rows.append(record(int(parsedate_to_datetime(node.findtext("pubDate")).timestamp()),title,url,title+". "+body,"Forever blue tracker"))
    if not rows:raise ValueError("no tracker records")
    return rows
def update(old,now):
    rows=old.get("posts",[])[:]
    checked=dict(old.get("checked",{}))
    for name,worker in (("Blizzard",forum),("Blue",blues),("Tracker",tracker)):
        try:
            new=worker()
            print(name,"read",len(new),"entries")
            rows.extend(new)
            checked[name]=now
        except Exception as error:
            print(name,"unavailable",type(error).__name__,str(error)[:120])
    if now not in checked.values():raise RuntimeError("All sources unavailable. Preserving the last good check.")
    unique={(r["url"],r["ts"]):r for r in rows if now-14*86400<r["ts"]<=now+300}
    return {"checked":checked,"posts":sorted(unique.values(),key=lambda r:-r["ts"])[:48]}
if __name__=="__main__":
    out=Path("news.json")
    old=json.loads(out.read_text()) if out.exists() else {}
    out.write_text(json.dumps(update(old,int(time.time())),ensure_ascii=False,indent=2)+"\n")



