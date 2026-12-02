#!/usr/bin/env python3
"""Holt täglich Stellen der Bundesagentur für Arbeit, sammelt sie und prüft Thesen (Korrektivfunktion)."""
import base64, json, re, statistics, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "data"
BASE = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc"
_SHOWN = []
_SHOWN2 = []
VERSIONS = ["v6", "v4"]  # Suche: zuerst v6, sonst v4 (die funktionierende Version wird gemerkt)
HDR = {"X-API-Key": "jobboerse-jobsuche", "User-Agent": "job-dashboard/1.0"}
TODAY = date.today().isoformat()


def load(name, default):
    p = DATA / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def save(name, obj):
    DATA.mkdir(exist_ok=True)
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def get(url):
    err = None
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HDR), timeout=40) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            err = f"HTTP {e.code} {e.read()[:150]!r}"
            if e.code in (400, 403, 404):  # nicht vorübergehend, Wiederholen bringt nichts
                break
            time.sleep(2 * (i + 1))
        except Exception as e:
            err = e
            time.sleep(2 * (i + 1))
    print("Abruf fehlgeschlagen:", url, err, file=sys.stderr)
    return None


def get_search(q):
    for v in list(VERSIONS):
        d = get(f"{BASE}/{v}/jobs?{q}")
        if d is not None:
            VERSIONS.remove(v)
            VERSIONS.insert(0, v)
            if not _SHOWN:
                _SHOWN.append(1)
                print(f"DIAGNOSE Version={v} Typ={type(d).__name__} Schluessel={list(d)[:12] if isinstance(d, dict) else '-'}")
                print("DIAGNOSE Vorschau:", json.dumps(d, ensure_ascii=False)[:700])
            return d
    return None


def extract_items(d):
    """Findet die Stellenliste, egal wie die Schnittstelle sie nennt."""
    if isinstance(d, list):
        return [x for x in d if isinstance(x, dict)]
    for k in ("ergebnisliste", "stellenangebote", "jobs", "items", "results", "content"):
        if isinstance(d.get(k), list):
            return d[k]
    for v in d.values():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            return v
    return []


def search(was, region, pages=2):
    """Gibt (Treffer, ok) zurück. ok=False heißt: Abruf gescheitert, das ist KEIN Beleg für 'null Treffer'."""
    out = []
    for page in range(1, pages + 1):
        q = urllib.parse.urlencode({"angebotsart": 1, "was": was, "wo": region["wo"],
                                    "umkreis": region["umkreis"], "size": 50, "page": page, "pav": "false"})
        d = get_search(q)
        if d is None:
            return out, page > 1
        items = extract_items(d)
        out += items
        if len(items) < 50:
            break
        time.sleep(0.5)
    return out, True


def salary_from_text(txt):
    rng = re.findall(r"(\d{2,3}\.?\d{3})\s*(?:€|EUR|Euro)?\s*(?:-|–|bis)\s*(\d{2,3}\.?\d{3})\s*(?:€|EUR|Euro)", txt)
    vals = [(int(a.replace(".", "")), int(b.replace(".", ""))) for a, b in rng]
    if not vals:
        vals = [(int(a.replace(".", "")),) * 2 for a in re.findall(r"(\d{2,3}\.?\d{3})\s*(?:€|EUR|Euro)", txt)]
    vals = [v for v in vals if 25000 <= v[0] <= 250000 and 25000 <= v[1] <= 250000]
    return [min(v[0] for v in vals), max(v[1] for v in vals)] if vals else None


REF_RX = re.compile(r"^\d{4,6}-[\w-]+-[SAB]$")


def pick(s, *keys):
    for k in keys:
        v = s.get(k)
        if v:
            return v
    return ""


def item_ref(s):
    r = pick(s, "refnr", "referenznummer", "hashId", "stellenangebotsId", "id", "kennziffer")
    if r:
        return str(r)
    for v in s.values():
        if isinstance(v, str) and REF_RX.match(v):
            return v
    return "x" + str(abs(hash((pick(s, "stellenangebotsTitel", "titel"), str(s.get("arbeitgeber"))))))


def item_ort(s):
    for loc in s.get("stellenlokationen") or []:
        a = (loc or {}).get("adresse") or {}
        if a.get("ort"):
            return a["ort"]
    return (s.get("arbeitsort") or {}).get("ort", "") or s.get("ort", "")


def item_employer(s):
    a = pick(s, "arbeitgeber", "arbeitgebername", "arbeitgeberName", "firmenname", "firma")
    return a.get("name", "") if isinstance(a, dict) else a


def item_salary(s):
    von, bis = s.get("gehaltsspanneVon"), s.get("gehaltsspanneBis")
    art = str(s.get("verguetungsangabe") or "").upper()
    if (not von and not bis) or "STUND" in art:
        return None
    f = 12 if "MONAT" in art else 1
    return [int((von or bis) * f), int((bis or von) * f)]


def collect(cfg, jobs, history):
    seen, all_ok = set(), True
    history[:] = [h for h in history if h["datum"] != TODAY]
    for region in cfg["regionen"]:
        for rolle in cfg["rollen"]:
            terms = rolle["was"] if isinstance(rolle["was"], list) else [rolle["was"]]
            items, ok = [], True
            for t in terms:
                it, o = search(t, region)
                items += it
                ok = ok and o
            if not ok:
                all_ok = False
                continue
            rx = re.compile(rolle["regex"], re.I)
            matched = set()
            for s in items:
                if not _SHOWN2:
                    _SHOWN2.append(1)
                    print("DIAGNOSE Felder einer Stelle:", sorted(s))
                ref, ort = item_ref(s), item_ort(s)
                titel = pick(s, "stellenangebotsTitel", "titel", "beruf")
                if not titel or not rx.search(titel):
                    continue
                if any(x.lower() in ort.lower() for x in cfg["ausschluss_orte"]):
                    continue
                matched.add(ref)
                j = jobs.setdefault(ref, {
                    "titel": titel, "arbeitgeber": item_employer(s), "ort": ort,
                    "url": f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{ref}",
                    "veroeffentlicht": pick(s, "veroeffentlichungsdatum", "aktuelleVeroeffentlichungsdatum", "modifikationsTimestamp"),
                    "first_seen": TODAY, "regionen": [], "rollen": [], "gehalt": None, "gehalt_geprueft": True})
                j["gehalt"] = item_salary(s) or j.get("gehalt")
                j["last_seen"] = TODAY
                if region["name"] not in j["regionen"]:
                    j["regionen"].append(region["name"])
                if rolle["name"] not in j["rollen"]:
                    j["rollen"].append(rolle["name"])
                seen.add(ref)
            print(f"{rolle['name']} / {region['name']}: roh={len(items)}, passend={len(matched)}")
            history.append({"datum": TODAY, "region": region["name"], "rolle": rolle["name"],
                            "treffer": len(matched), "roh": len(items)})
    for ref, j in jobs.items():
        if ref in seen:
            j["aktiv"] = True
        elif all_ok:
            j["aktiv"] = False


def fetch_gehalt(jobs, cap=80):
    n = 0
    for ref, j in jobs.items():
        if j.get("gehalt_geprueft") or not j.get("aktiv") or n >= cap:
            continue
        d = get(f"{BASE}/v4/jobdetails/{urllib.parse.quote(base64.urlsafe_b64encode(ref.encode()).decode())}")
        n += 1
        if d is not None:
            j["gehalt"] = salary_from_text(json.dumps(d, ensure_ascii=False))
            j["gehalt_geprueft"] = True
        time.sleep(0.4)


def analyze(jobs, history, cfg, insights):
    """Korrektivfunktion: prüft die Wunschkriterien gegen die gesammelten Daten und legt Erkenntnisse ab."""
    tage = len({h["datum"] for h in history})
    mint, ziel = cfg["min_beobachtungstage"], cfg["gehalt_ziel_min"]
    found, regs = {}, [r["name"] for r in cfg["regionen"]]
    for rolle in cfg["rollen"]:
        rn = rolle["name"]
        mine = [j for j in jobs.values() if rn in j["rollen"]]
        cnt = {r: sum(1 for j in mine if r in j["regionen"]) for r in regs}
        wo_ja = [r for r in regs if cnt[r] > 0]
        if tage >= 5:
            for r in regs:
                st = "belegt" if tage >= mint else "vorläufig"
                if cnt[r] == 0:
                    found[f"region|{rn}|{r}"] = (
                        f"„{rn}“ im Raum {r}: in {tage} Tagen keine einzige passende Anzeige.", st,
                        ("Gibt es dagegen in: " + ", ".join(wo_ja)) if wo_ja else "Auch in den anderen Regionen nichts: Titel oder Radius lockern.")
                elif tage >= mint and cnt[r] / (tage / 7) < 0.5:
                    found[f"region|{rn}|{r}"] = (
                        f"„{rn}“ im Raum {r}: nur {cnt[r]} Anzeige(n) in {tage} Tagen, also sehr selten.", "belegt",
                        "Nicht darauf warten, Radius oder Nachbarregionen mitnehmen.")
        if len(mine) >= 5:
            mitg = [j for j in mine if j["gehalt"]]
            if len(mitg) < 8:
                found[f"gehalt|{rn}|daten"] = (
                    f"„{rn}“: nur {len(mitg)} von {len(mine)} Anzeigen nennen ein Gehalt ({len(mitg)/len(mine):.0%}). "
                    f"Die Gehaltsthese lässt sich noch nicht prüfen.", "offen",
                    "Weiter sammeln. Bei Führungsrollen wird oft gar kein Gehalt genannt.")
            else:
                maxes = [j["gehalt"][1] for j in mitg]
                share, med = sum(m >= ziel for m in maxes) / len(maxes), statistics.median(maxes)
                st = "belegt" if len(maxes) >= 15 else "vorläufig"
                if share < 0.15:
                    found[f"gehalt|{rn}|ziel"] = (
                        f"„{rn}“: nur {share:.0%} der {len(maxes)} Anzeigen mit Gehalt erreichen {ziel:,} €. "
                        f"Mittlere Obergrenze: {med:,.0f} €.".replace(",", "."), st,
                        f"Zielband für diese Rolle eher um {round(med, -3):,.0f} € ansetzen.".replace(",", "."))
                else:
                    found[f"gehalt|{rn}|ziel"] = (
                        f"„{rn}“: {share:.0%} der {len(maxes)} Anzeigen mit Gehalt erreichen {ziel:,} €. "
                        f"Das Gehaltsziel ist realistisch.".replace(",", "."), st, "")
    for key, (text, st, empf) in found.items():
        old = insights.get(key)
        if not old:
            insights[key] = {"text": text, "status": st, "empfehlung": empf, "seit": TODAY,
                             "aktualisiert": TODAY, "verlauf": [{"datum": TODAY, "status": st}]}
        else:
            old.update(text=text, empfehlung=empf, aktualisiert=TODAY)
            if old["status"] != st:
                old["status"] = st
                old["verlauf"].append({"datum": TODAY, "status": st})
    for key, old in insights.items():
        if key not in found and old["status"] != "überholt":
            old["status"] = "überholt"
            old["verlauf"].append({"datum": TODAY, "status": "überholt"})
    return tage


def write_md(insights, tage):
    lines = [f"# Erkenntnisse (Stand {TODAY}, {tage} Beobachtungstage)", ""]
    for k, v in sorted(insights.items(), key=lambda kv: kv[1]["status"]):
        lines.append(f"- **{v['status']}**: {v['text']} {v['empfehlung']} (seit {v['seit']})")
    (DATA / "erkenntnisse.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    jobs, history, insights = load("jobs.json", {}), load("history.json", []), load("insights.json", {})
    collect(cfg, jobs, history)
    if not any(h["datum"] == TODAY for h in history):
        sys.exit("Alle Abfragen sind gescheitert, es wird nichts gespeichert. Siehe Meldungen oben.")
    tage = analyze(jobs, history, cfg, insights)
    save("jobs.json", jobs); save("history.json", history); save("insights.json", insights)
    write_md(insights, tage)
    print(f"{sum(1 for j in jobs.values() if j.get('aktiv'))} aktive Stellen, {len(insights)} Erkenntnisse")


if __name__ == "__main__":
    main()
