"""AfA als Rechengröße (0.12.0) — keine Tabelle, keine Buchung, objektübergreifend.

`zahlung` trägt keine objekt_id: AfA gilt für das eine Objekt mit `afa_methode`
(objekt_anlegen/objekt_aendern lehnen ein zweites ab). Gebäude linear 3 % (§ 7 Abs. 4
Nr. 2 a) oder degressiv 5 % vom Restwert (§ 7 Abs. 5a), 33 AfA-Jahre ab Startjahr,
Wechsel auf linear = Restwert ÷ Restnutzungsdauer; nachträgliche AK prospektiv über
`zahlung.jahr`. Küche linear über 120 Monate ab der ersten bezahlten `AfA Küche`-Zahlung
(Q4/KONZEPT). Alles Integer-Cent, je Jahr kaufmännisch gerundet (ROUND_HALF_UP).
"""
from decimal import Decimal, ROUND_HALF_UP

from .core import Fehler
from .money import fmt_cent

AF_DAUER = 33            # 33 AfA-Jahre ab Startjahr (Raster 33 × 3 %; das letzte Jahr nimmt den Rest)
LINEAR_SATZ = Decimal("0.03")
DEGRESSIV_SATZ = Decimal("0.05")
KUECHE_MONATE = 120


def _rund(c) -> int:
    return int(Decimal(c).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _sum(conn, steuerart, jahl=None, bis=None, bezahlt=None):
    w, p = ["steuerart=?", "status='aktiv'"], [steuerart]
    if jahl is not None:
        w.append("jahr=?"); p.append(jahl)
    if bis is not None:
        w.append("jahr<=?"); p.append(bis)
    if bezahlt is not None:
        w.append("bezahlt=?"); p.append(bezahlt)
    r = conn.execute(f"SELECT COALESCE(SUM(betrag_cent),0) FROM zahlung WHERE {' AND '.join(w)}", p).fetchone()
    return r[0] or 0


def afa_objekt(conn) -> dict | None:
    """Das eine Objekt mit afa_methode (oder None)."""
    r = conn.execute("SELECT * FROM objekt WHERE afa_methode IS NOT NULL").fetchone()
    return dict(r) if r else None


def basis(conn, bodenwert_cent=None) -> dict:
    """{gebaeude_cent, kueche_cent}: Summe der AfA-Buchungen (status='aktiv', alle Jahre,
    inkl. offener Raten = Leitwert) − Bodenwert des AfA-Objekts (NULL = 0)."""
    o = afa_objekt(conn)
    if bodenwert_cent is None:
        bodenwert_cent = (o or {}).get("bodenwert_cent") or 0
    gebaeude = _sum(conn, "AfA Wohnung") - int(bodenwert_cent or 0)
    if gebaeude < 0:
        raise Fehler("Bodenwert größer als die AfA-Basis")
    return {"gebaeude_cent": gebaeude, "kueche_cent": _sum(conn, "AfA Küche")}


def _zusatz(conn, steuerart, ab_jahr: int) -> dict:
    """Nachträgliche AK je Jahr (zahlung.jahr > Startjahr, status='aktiv', unabhängig von bezahlt)."""
    out = {}
    for r in conn.execute("SELECT jahr, SUM(betrag_cent) AS s FROM zahlung WHERE steuerart=? AND status='aktiv' "
                          "AND jahr>? GROUP BY jahr", (steuerart, ab_jahr)):
        out[r["jahr"]] = r["s"] or 0
    return out


def _kuechen_start(conn):
    """(Monat, Jahr) der ersten bezahlten AfA-Küche-Zahlung (datum_zahlung) oder None."""
    r = conn.execute("SELECT MIN(datum_zahlung) AS d FROM zahlung WHERE steuerart='AfA Küche' "
                     "AND status='aktiv' AND bezahlt='ja' AND datum_zahlung IS NOT NULL").fetchone()
    if not r or not r["d"]:
        return None
    return int(str(r["d"])[:4]), int(str(r["d"])[5:7])


def _gebaeude_reihe(o, conn, startjahr, startmonat, bis_jahr):
    """Je Jahr (afa_wohnung_cent, restwert_cent, hinweis) für linear/degressiv(+Wechsel).
    Startbasis = alle AfA-Wohnung-Buchungen jahr <= Startjahr − Bodenwert; nachträgliche AK
    (jahr > Startjahr) erhöhen Restwert und linear-Basis prospektiv im Jahr ihres Entstehens."""
    methode = o["afa_methode"]
    wechsel = o.get("afa_wechsel_jahr")
    start_basis = _sum(conn, "AfA Wohnung", bis=startjahr) - (o.get("bodenwert_cent") or 0)
    if start_basis < 0:
        start_basis = 0
    zusatz = _zusatz(conn, "AfA Wohnung", startjahr)
    out, R, B, empfohlen = {}, start_basis, start_basis, None
    for i in range(AF_DAUER):                                  # 33 AfA-Jahre ab Startjahr
        jahr = startjahr + i
        if bis_jahr is not None and jahr > bis_jahr:
            break
        monate = 13 - startmonat if i == 0 else 12
        hinweis = []
        if jahr in zusatz:
            R += zusatz[jahr]
            B += zusatz[jahr]
            hinweis.append(f"AfA-Basis +{fmt_cent(zusatz[jahr])} €, AfA ab {jahr} neu")
        if methode == "linear" or (wechsel and jahr >= wechsel):
            if methode == "degressiv":
                restjahre = AF_DAUER - i
                if (wechsel and jahr == wechsel):
                    hinweis.append(f"Wechsel linear: Restwert ÷ {restjahre} Restjahre")
                afa = _rund(Decimal(R) / restjahre) if restjahre > 0 else R
            else:
                afa = _rund(Decimal(B) * LINEAR_SATZ * monate / 12)
            if i == AF_DAUER - 1 or R - afa <= 0:
                afa = R                                        # letztes Jahr nimmt den Rest (bis zur vollen Absetzung)
        else:
            afa = _rund(Decimal(R) * DEGRESSIV_SATZ * monate / 12)
            if i == AF_DAUER - 1:
                hinweis.append(f"Restwert {fmt_cent(R - afa)} € nach 33 Jahren — Wechseljahr eintragen")
            if empfohlen is None and R > 0 and Decimal(R) / (AF_DAUER - i) > DEGRESSIV_SATZ * R:
                empfohlen = jahr
        R -= afa
        out[jahr] = (afa, R, " · ".join(hinweis))
        if R <= 0:
            break
    return out, empfohlen


def _kueche_reihe(conn, bis_jahr):
    """Je Jahr afa_kueche_cent (R ÷ verbleibende Monate × Monate des Jahres; letztes Jahr Rest)."""
    start = _kuechen_start(conn)
    out = {}
    if not start:
        return out
    kjahr, kmonat = start
    basis_start = _sum(conn, "AfA Küche", bis=kjahr)
    zusatz = _zusatz(conn, "AfA Küche", kjahr)
    R, vergangen = basis_start, 0
    while vergangen < KUECHE_MONATE:
        # Kalenderjahr ab Startmonat zählen: bei Start April ist vergangen=9 schon das Folgejahr
        jahr = kjahr + (kmonat - 1 + vergangen) // 12
        if bis_jahr is not None and jahr > bis_jahr:
            break
        monate = min(13 - kmonat if vergangen == 0 else 12, KUECHE_MONATE - vergangen)
        if jahr in zusatz:
            R += zusatz[jahr]
        verbleibend = KUECHE_MONATE - vergangen
        afa = _rund(Decimal(R) / verbleibend * monate) if verbleibend > monate else R
        R -= afa
        out[jahr] = out.get(jahr, 0) + afa
        vergangen += monate
    return out


def jahresreihe(conn, bis_jahr=None) -> list[dict]:
    """[{jahr, afa_wohnung_cent, afa_kueche_cent, restwert_cent, hinweis}] ab Startjahr bis
    alles abgeschrieben ist (Gebäude 33 Jahre, Küche 120 Monate); leer ohne afa_methode."""
    o = afa_objekt(conn)
    if not o or not o.get("afa_methode") or not o.get("afa_beginn"):
        return []
    startjahr, startmonat = int(o["afa_beginn"][:4]), int(o["afa_beginn"][5:7])
    g, empfohlen = _gebaeude_reihe(o, conn, startjahr, startmonat, bis_jahr)
    k = _kueche_reihe(conn, bis_jahr)
    jahre = sorted(set(g) | set(k))
    out = []
    for jahr in jahre:
        afa_w, restw, hinweis = g.get(jahr, (0, None, ""))
        row = {"jahr": jahr, "afa_wohnung_cent": afa_w, "afa_kueche_cent": k.get(jahr, 0),
               "restwert_cent": restw, "hinweis": hinweis or None}
        out.append(row)
    return out


def jahreswerte_fuer(conn, jahr: int) -> dict:
    """{afa_wohnung_cent, afa_kueche_cent, afa_gesamt_cent} für ein Jahr (Nullen ohne AfA-Objekt)."""
    w = k = 0
    for r in jahresreihe(conn, bis_jahr=jahr):
        if r["jahr"] == jahr:
            w, k = r["afa_wohnung_cent"], r["afa_kueche_cent"]
            break
    return {"afa_wohnung_cent": w, "afa_kueche_cent": k, "afa_gesamt_cent": w + k}


def steuer_detail(conn, o: dict) -> dict | None:
    """Block „Steuer“ fürs Objekt-Detail; None, wenn weder afa_methode noch bodenwert_cent."""
    if not o.get("afa_methode") and o.get("bodenwert_cent") is None:
        return None
    hinweis = None
    try:
        b = basis(conn, bodenwert_cent=o.get("bodenwert_cent") or 0)
    except Fehler:
        # Detail bricht nie ab: Basis 0 anzeigen, der Hinweis nennt das Problem
        # (AfA-Wohnung-Buchungen fehlen noch oder der Bodenwert ist zu hoch)
        b = {"gebaeude_cent": 0, "kueche_cent": _sum(conn, "AfA Küche")}
        hinweis = "Bodenwert ist größer als die AfA-Basis (AfA-Wohnung-Buchungen fehlen noch?)"
    reihe = jahresreihe(conn) if o.get("afa_methode") else []
    summe = sum(r["afa_wohnung_cent"] + r["afa_kueche_cent"] for r in reihe)
    empfohlen = None
    if o.get("afa_methode") == "degressiv" and not o.get("afa_wechsel_jahr"):
        _, empfohlen = _gebaeude_reihe(o, conn, int(o["afa_beginn"][:4]), int(o["afa_beginn"][5:7]), None)
    return {
        "bodenwert_cent": o.get("bodenwert_cent"),
        "gebaeude_basis_cent": b["gebaeude_cent"],
        "kuechen_basis_cent": b["kueche_cent"],
        "afa_beginn": o.get("afa_beginn"),
        "afa_methode": o.get("afa_methode"),
        "afa_wechsel_jahr": o.get("afa_wechsel_jahr"),
        "empfohlenes_wechsel_jahr": empfohlen,
        "reihe": reihe,
        "restwert_cent": reihe[-1]["restwert_cent"] if reihe else None,
        "summe_afa_cent": summe,
        "hinweis": hinweis,
    }
