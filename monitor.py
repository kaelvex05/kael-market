"""Check WoW Forever announcements. Store links, times and rule matches only."""
from datetime import datetime, timezone
import hashlib, html, json, re, time, urllib.request
from pathlib import Path

FORUM="https://us.forums.blizzard.com/en/wow/t/"
TOPIC=FORUM+"2403040"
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
    return dict(ts=stamp,title=plain(title)[:120],url=url,source=source,codes=codes(body),revision=hashlib.sha256(plain(body).encode()).hexdigest()[:16])
def forum():
    topic=json.loads(get(TOPIC+".json"))
    if "forever" not in topic["title"].lower():raise ValueError("wrong topic")
    return dated(topic,TOPIC)
def dated(topic,link):
    rows=[]
    for p in topic["post_stream"]["posts"]:
        if p["post_number"]!=1 and not p.get("staff") and not p.get("moderator") and not p.get("admin"):continue
        if p["post_number"]==1:
            parts=re.split(r"((?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, 20\d{2})",plain(p["cooked"]))
            for i in range(1,min(len(parts)-1,15),2):
                ts=int(datetime.strptime(parts[i],"%B %d, %Y").replace(tzinfo=timezone.utc).timestamp())
                rows.append(record(ts,"Forever hotfixes · "+parts[i],link,parts[i+1],"Blizzard"))
        else:
            rows.append(record(iso(p["created_at"]),topic["title"],link+"/"+str(p["post_number"]),p["cooked"],"Blizzard"))
    if not any(p["url"]==link for p in rows):raise ValueError("dated hotfix format changed")
    return rows
def blues():
    base="https://us.forums.blizzard.com/en/wow/"
    cat=352  # Official Forever forum. Independent of the current hotfix thread.
    feed=json.loads(get(base+"c/"+str(cat)+".json"))
    topics=feed["topic_list"]["topics"]
    staff={p["id"] for p in feed.get("users",[]) if p.get("moderator") or p.get("admin") or p.get("primary_group_name") in ["Blizzard","Community"]}
    print("Forum category",cat,"read",len(topics),"entries, known staff",len(staff))
    rows=[]
    if not topics:raise ValueError("empty forum category")
    examined=0
    for item in topics:
        if item["id"]==2403040 or not item.get("posters"):continue
        if not (any(author["user_id"] in staff for author in item["posters"]) or item.get("pinned") or "forever" in item["title"].lower()):continue
        link=FORUM+str(int(item["id"]))
        try:
            doc=json.loads(get(link+".json"))
        except (OSError,ValueError) as error:
            print("Thread unavailable",item["id"],type(error).__name__)
            continue
        examined+=1
        posts=doc["post_stream"]["posts"]
        if not posts:continue
        author=posts[0]
        if (author.get("staff") or author.get("moderator") or author.get("admin")) and "hotfix" in doc["title"].lower():
            try:
                rows.extend(dated(doc,link))
                continue
            except ValueError:
                pass  # Undated announcements still use the staff post timestamp.
        for p in posts:
            if not (p.get("staff") or p.get("moderator") or p.get("admin")):continue
            rows.append(record(iso(p.get("updated_at") or p["created_at"]),doc["title"],link+"/"+str(int(p["post_number"])),p["cooked"],"Blizzard staff"))
    if not examined:raise ValueError("no candidate threads readable")
    return rows
def update(old,now):
    rows=old.get("posts",[])[:]
    checked=dict(old.get("checked",{}))
    for name,worker in (("Blizzard",forum),("Blue",blues)):
        try:
            new=worker()
            print(name,"read",len(new),"entries")
            bykey={(r["url"],r["ts"]):r for r in rows}
            for entry in new:
                prior=bykey.get((entry["url"],entry["ts"]),{})
                # Alert again for edits to an already active dated bulletin.
                if prior.get("revision") and prior["revision"]!=entry["revision"] and now-entry["ts"]<604800:
                    entry["changed"]=now
                elif prior.get("changed"):entry["changed"]=prior["changed"]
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
