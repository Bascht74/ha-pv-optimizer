"""
Rechnungstests - die variables:-Kette wird mit dem Harness ausgewertet und
gegen von Hand berechnete Erwartungswerte geprueft.

Jeder Test hier ist einer der Defekte, die aus Logbuch-Analysen kamen, oder
eine Invariante, deren Verletzung einen solchen Defekt bedeuten wuerde.
Bei einem roten Test steht im Namen, welche Regel gerissen ist.
"""
from __future__ import annotations

import datetime as dt
import json

import pytest

from conftest import plan_referenz, reserve_referenz, tage_aus_szenario, prognose_gleichmaessig, szenario, zeit
from ha_jinja import Zustand

# Gleichmaessige Prognose: 2,0 kW P50, 1,4 kW P10 -> Blend je Slot
# (2,0 x 0,5 + 1,4 x 0,5) x 0,5 h = 0,85 kWh.  Bei 20 Slots ab 08:00 endet
# das Ladefenster 17:30; mit 1 h Ladevorlauf sind die letzten 2 Slots weg.
KW = 2.0
BLEND = (KW * 0.5 + KW * 0.7 * 0.5) * 0.5
ABSCHLAG_MORGENS = 1 / 1.2


def test_kette_rendert_vollstaendig(blueprint, tag):
    ctx = szenario(blueprint, zeit(tag, 10, 5)).auswerten()
    assert isinstance(ctx["blockade_dyn"], dict) and "t" in ctx["blockade_dyn"]
    assert isinstance(ctx["target_p5"], (int, float))
    assert isinstance(ctx["fall_b_aktiv"], bool)
    assert isinstance(ctx["json_profil"], list) and len(ctx["json_profil"]) == 48


# --------------------------------------------------------------------------
# Morgen-Blockade: der Abschlag gehoert auf die PV, nicht auf den Ueberschuss
# --------------------------------------------------------------------------
def test_blockade_abschlag_auf_prognose_nicht_auf_ueberschuss(blueprint, tag):
    """
    (blend x f) - haus  statt  (blend - haus) x f.  Der Unterschied ist
    haus x (1 - f) je Slot - bei f = 1/1,2 also 16,7 % des Hausverbrauchs,
    die die alte Rechnung zu viel als verfuegbar auswies.
    """
    haus = 0.2
    h = szenario(blueprint, zeit(tag, 6, 30), soc=95.0,
                 forecast=prognose_gleichmaessig(tag, KW), profil_kwh=haus)
    d = h.auswerten(bis="blockade_dyn")["blockade_dyn"]

    # Ueberschuss gross, Bedarf klein -> T rastet an der Obergrenze 13:30 ein
    assert d["t"].startswith(f"{tag.isoformat()} 13:30"), d
    # ab 13:30 bis Fensterende 16:30 (17:00/17:30 = Ladevorlauf) sind es 7 Slots
    n = 7
    richtig = n * (BLEND * ABSCHLAG_MORGENS - haus)
    falsch = n * (BLEND - haus) * ABSCHLAG_MORGENS
    assert d["u_ab_t"] == pytest.approx(richtig, abs=0.02), \
        f"u_ab_t={d['u_ab_t']}, erwartet {richtig:.3f} (alte Rechnung ergaebe {falsch:.3f})"


def test_blockade_ohne_hausverbrauch_ist_reiner_abschlag(blueprint, tag):
    """Gegenprobe: bei haus = 0 sind beide Rechenwege gleich."""
    h = szenario(blueprint, zeit(tag, 6, 30), soc=95.0,
                 forecast=prognose_gleichmaessig(tag, KW), profil_kwh=0.0)
    d = h.auswerten(bis="blockade_dyn")["blockade_dyn"]
    assert d["u_ab_t"] == pytest.approx(7 * BLEND * ABSCHLAG_MORGENS, abs=0.02)


# --------------------------------------------------------------------------
# Realitaets-Check: der laufende Slot zaehlt anteilig auf die Ist-Seite
# --------------------------------------------------------------------------
def test_realitaets_check_zaehlt_laufenden_slot_anteilig(blueprint, tag):
    """
    20 min in den 10:00-Slot: vier volle Slots (08:00-09:30) plus 20/30 des
    laufenden. Ohne den Anteil ist der Nenner zu klein und der Faktor innerhalb
    jeder Halbstunde zu optimistisch - in der Richtung, die Ladung kostet.
    """
    h = szenario(blueprint, zeit(tag, 10, 20), forecast=prognose_gleichmaessig(tag, KW))
    t = h.auswerten(bis="trend_dict")["trend_dict"]
    erwartet = 4 * BLEND + BLEND * (20 / 30)
    assert t["blend_bisher"] == pytest.approx(erwartet, abs=0.005), \
        f"blend_bisher={t['blend_bisher']}, erwartet {erwartet:.3f} (ohne Anteil: {4 * BLEND:.3f})"


def test_realitaets_check_faktor_ist_ueber_die_halbstunde_konstant(blueprint, tag):
    """Anlage konstant bei 85 % der Prognose -> der Faktor saegt nicht mehr."""
    faktoren = []
    for minute in (0, 10, 20, 29):
        jetzt = zeit(tag, 14, minute)
        h = szenario(blueprint, jetzt, forecast=prognose_gleichmaessig(tag, KW))
        # Ist-Erzeugung = 85 % des bis jetzt prognostizierten Blends
        t = h.auswerten(bis="trend_dict")["trend_dict"]
        from ha_jinja import Zustand, Zustand
        pv = h.inputs["pv_erzeugung_heute_sensor"][0]
        h.states.tabelle[pv] = Zustand(pv, str(round(0.85 * t["blend_bisher"], 4)))
        faktoren.append(h.auswerten(bis="trend_faktor")["trend_faktor"])
    assert max(faktoren) - min(faktoren) < 0.005, f"Faktor saegt: {faktoren}"
    assert faktoren[0] == pytest.approx(0.85, abs=0.005)


# --------------------------------------------------------------------------
# Waermepumpen-Boost: Karenz nach einem Ende
# --------------------------------------------------------------------------
@pytest.mark.parametrize("idle_seit_s, erwartet", [
    (2, False),        # zwei Sekunden nach dem Watchdog-Ende: das war die Oszillation
    (1799, False),     # knapp unter der Anlaufdauer (00:30:00)
    (1801, True),      # Anlaufdauer vorbei
    (6 * 3600, True),  # regulaerer Abstand zwischen zwei Boosts
])
def test_boost_karenz(blueprint, tag, idle_seit_s, erwartet):
    h = szenario(blueprint, zeit(tag, 13, 33), boost_timer_idle_seit_s=idle_seit_s)
    assert h.auswerten(bis="wp_boost_karenz_ok")["wp_boost_karenz_ok"] is erwartet


# --------------------------------------------------------------------------
# Ladestrom-Simulation
# --------------------------------------------------------------------------
def test_sim_ampere_steigt_mit_dem_bedarf_oder_meldet_unerreichbar(blueprint, tag):
    """
    Mehr Bedarf darf nie weniger Strom ergeben. Die Suche liefert 0 als
    Sentinel fuer "kein Strom bis max_ampere deckt den Bedarf im Fenster" -
    dann muss ladefenster_reicht_nicht greifen und Fall B uebernehmen.
    """
    erreichbar, unerreichbar = [], []
    for soc in (90, 80, 70, 60):
        ctx = szenario(blueprint, zeit(tag, 10, 5), soc=soc).auswerten(bis="ladefenster_reicht_nicht")
        a = ctx["sim_a_fenster"]
        if a > 0:
            erreichbar.append(a)
        else:
            unerreichbar.append(soc)
            assert ctx["ladefenster_reicht_nicht"] is True, \
                f"SOC {soc}: Simulation liefert 0, aber ladefenster_reicht_nicht ist False"
    assert erreichbar == sorted(erreichbar), f"nicht monoton: {erreichbar}"
    assert len(erreichbar) >= 2, "Fixture zu schwach: fast alle Faelle unerreichbar"
    # Ist ein Bedarf unerreichbar, sind alle groesseren es auch (SOC absteigend = Bedarf aufsteigend)
    assert unerreichbar == sorted(unerreichbar, reverse=True), unerreichbar


def test_json_profil_fallback_bei_leerem_helfer(blueprint, tag):
    from ha_jinja import Zustand
    h = szenario(blueprint, zeit(tag, 10, 5))
    h.states.tabelle[h.inputs["hausverbrauch_json_text"]] = Zustand(h.inputs["hausverbrauch_json_text"], "")
    assert h.auswerten(bis="json_profil")["json_profil"] == [0.2] * 48


# --------------------------------------------------------------------------
# Hausverbrauchs-Hinweis in Prio 6 und Fall B
# --------------------------------------------------------------------------
# --------------------------------------------------------------------------
# Fall B
# --------------------------------------------------------------------------
def test_fall_b_bei_knappem_rest_aktiv(blueprint, tag):
    """Nachmittag, 3,5 kWh Platz, wenig PV-Rest -> Eskalation."""
    h = szenario(blueprint, zeit(tag, 15, 30), soc=89.0)
    assert h.auswerten(bis="fall_b_aktiv")["fall_b_aktiv"] is True


def test_fall_b_bei_grossem_ueberschuss_inaktiv(blueprint, tag):
    """Frueher Morgen, wenig Platz, viel PV voraus -> keine Eskalation."""
    h = szenario(blueprint, zeit(tag, 8, 5), soc=93.0, forecast=prognose_gleichmaessig(tag, 4.0))
    assert h.auswerten(bis="fall_b_aktiv")["fall_b_aktiv"] is False


# --------------------------------------------------------------------------
# Ladestrom in Zahlen, von Hand gerechnet: Kapazitaet 2 x 314 Ah x 51,2 V =
# 32,1536 kWh, P10 = P50, Haus 0,2 kWh je Halbstunde. 1 A laedt in einer
# Halbstunde 51,2 V x 0,5 h = 0,0256 kWh.
# --------------------------------------------------------------------------
def _pv_wie_prognose():
    """Nachmittags kuerzte der Realitaets-Check sonst auf die Haelfte, weil der Tageszaehler 0 meldet."""
    from conftest import fake_entity
    e = fake_entity("pv_erzeugung_heute_sensor", "sensor")
    return {e: Zustand(e, "999")}


@pytest.mark.parametrize("soc, offset, erwartet, grund", [
    (80.0, 2.0, 20, "6,43 kWh / (14 x 0,0256) = 17,9 -> 18 A bis 1 h vor Fensterende, + 2 A"),
    (80.0, 2.3, 21, "18 A + 2,3 A = 20,3 A, aufgerundet"),
    (96.0, 2.0, 7, "1,29 kWh / 0,3584 = 3,6 -> 4 A, + 2 A = 6 A, angehoben auf min_ampere 7 A"),
])
def test_zielstrom_fertigladen_mit_regelabweichung(blueprint, tag, soc, offset, erwartet, grund):
    """
    10:00, 4 kW von 08:00 bis 18:00: 16 Halbstunden mit je 1,8 kWh Ueberschuss, die PV
    limitiert nirgends. Gesucht ist der kleinste Strom, der den Bedarf bis 1 h vor
    Fensterende deckt; das volle Fenster ergaebe bei 80 % nur 15,7 -> 16 A, es gilt
    der groessere. Die Regelabweichung kommt obendrauf, weil der Wechselrichter unter
    dem Sollwert einregelt; aufgerundet aus demselben Grund.
    """
    from conftest import prognose
    fc = prognose(tag, [4.0] * 20, dt.time(8, 0), p10_anteil=1.0)
    ctx = szenario(blueprint, zeit(tag, 10, 0), soc=soc, forecast=fc, profil_kwh=0.2,
                   input_overrides={"regler_offset_a": offset}).auswerten(bis="target_p5")
    assert ctx["target_p5"] == erwartet, grund


def test_zielstrom_wo_die_pv_limitiert(blueprint, tag):
    """
    Ab 10:00 acht schwache Halbstunden (1,2 kW: 0,4 kWh Ueberschuss) vor acht starken
    (4 kW: 1,8 kWh). In den schwachen kommt nur der Ueberschuss an, wie hoch der Sollwert
    auch steht; den Rest tragen die sechs starken bis 1 h vor Fensterende:
    (12,86 - 8 x 0,4) / (6 x 0,0256) = 62,9 -> 63 A, + 2 A = 65 A.
    """
    from conftest import prognose
    fc = prognose(tag, [1.2] * 8 + [4.0] * 8, dt.time(10, 0), p10_anteil=1.0)
    ctx = szenario(blueprint, zeit(tag, 10, 0), soc=60.0, forecast=fc, profil_kwh=0.2).auswerten(bis="target_p5")
    assert ctx["benoetigt_kwh"] == pytest.approx(12.861, abs=0.001)
    assert ctx["sim_a_vorlauf"] == 63 and ctx["target_p5"] == 65


@pytest.mark.parametrize("kw, soc, erwartet, grund", [
    (2.0, 88.7, True, "Bedarf 3,633 x 1,2 = 4,36 kWh > Verfuegbar 4,8 - 0,48 = 4,32 kWh"),
    (2.0, 88.9, False, "Bedarf 3,569 x 1,2 = 4,28 kWh < 4,32 kWh"),
    (0.6, 96.8, True, "Bedarf 1,03 kWh ueber der Bagatellgrenze 1,0 kWh"),
    (0.6, 96.9, False, "Bedarf 0,997 kWh unter der Bagatellgrenze, trotz nur 0,6 kWh Rest-Ueberschuss"),
])
def test_kippstelle_von_fall_b(blueprint, tag, kw, soc, erwartet, grund):
    """
    15:00, Prognose ab 08:00 bis 18:00: sechs Halbstunden Rest mit je (kw x 0,5 - 0,2) kWh
    Ueberschuss, Puffer 10 % davon, hoechstens 1 kWh. Bei 2 kW kippt Fall B bei einer freien
    Kapazitaet von 4,32 / 1,2 = 3,6 kWh, also bei 88,8 %; die beiden anderen Gruende
    (Prognose, Ladefenster) greifen dort noch nicht.
    """
    from conftest import prognose
    fc = prognose(tag, [kw] * 20, dt.time(8, 0), p10_anteil=1.0)
    ctx = szenario(blueprint, zeit(tag, 15, 0), soc=soc, forecast=fc, profil_kwh=0.2,
                   zustands_overrides=_pv_wie_prognose()).auswerten(bis="fall_b_aktiv")
    assert ctx["fall_b_aktiv"] is erwartet, grund
    if kw == 2.0:
        assert ctx["puffer_fall_b"] == pytest.approx(0.48)
        assert not ctx["prognose_deckt_bedarf_nicht"] and not ctx["ladefenster_reicht_nicht"], \
            "sonst prueft das Szenario einen anderen Grund"


# --------------------------------------------------------------------------
# Kapazitaet = Batteriekapazitaet gesamt (Ah) x Nennspannung
# --------------------------------------------------------------------------
@pytest.mark.parametrize("ah", [314, 628.0, 990])
def test_kapazitaet_folgt_der_gesamtkapazitaet(blueprint, tag, ah):
    """
    51,2 V; freie_kwh geht mit derselben Kapazitaet in Blockade, Fall B und Prio 6 ein
    (Ladestand 84 % -> 16 % frei). 628.0 ist der Wert, den das Zahlenfeld der Oberflaeche
    liefern kann.
    """
    ctx = szenario(blueprint, zeit(tag, 10, 5), soc=84.0, input_overrides={"batterie_kapazitaet_ah": ah}).auswerten(bis="freie_kwh")
    assert ctx["pflicht_liste"] == []
    assert ctx["batterie_kapazitaet"] == pytest.approx(ah * 51.2 / 1000, abs=0.05)
    assert ctx["freie_kwh"] == pytest.approx(ah * 51.2 / 1000 * 0.16, abs=0.05)


def test_ohne_gesamtkapazitaet_bricht_der_start_ab(blueprint, tag):
    """
    Die Vorgabe 0 heisst "nicht eingetragen": Nach dem Reimport bricht der Start ab und
    nennt das Feld, statt still mit einer leeren Batterie zu rechnen.
    """
    from conftest import standard_inputs
    assert standard_inputs(blueprint)["batterie_kapazitaet_ah"] == 0
    h = szenario(blueprint, zeit(tag, 10, 5), input_overrides={"batterie_kapazitaet_ah": 0})
    assert h.auswerten(bis="pflicht_liste")["pflicht_liste"] == ["Batteriekapazität gesamt (Ah)"]


# --------------------------------------------------------------------------
# Boost-Start nur mit gueltigem Warmwasser-Sensor
# --------------------------------------------------------------------------
@pytest.mark.parametrize("ww_state, erwartet", [
    ("48.0", True),           # kalt, Export hoch, Timer idle -> Boost darf
    ("unavailable", False),   # Fallback 50 Grad laese sich als kalt - darf nicht
    ("unknown", False),
])
def test_boost_startet_nur_mit_gueltigem_warmwasser_sensor(blueprint, tag, ww_state, erwartet):
    from ha_jinja import Zustand
    h = szenario(blueprint, zeit(tag, 11, 5))
    g = h.inputs["grid_export_sensor"]
    h.states.tabelle[g] = Zustand(g, "-7000")            # 7 kW Einspeisung > Boost-Schwelle
    w = h.inputs["wp_temp_sensor"]
    h.states.tabelle[w] = Zustand(w, ww_state)
    assert h.auswerten(bis="wp_boost_startet_gleich")["wp_boost_startet_gleich"] is erwartet


# --------------------------------------------------------------------------
# Slot-Index des Verbrauchsprofils folgt dem Trigger, nicht der Uhr
# --------------------------------------------------------------------------
def _update_json_variablen(blueprint):
    schritt = next(s for s in blueprint["action"]
                   if isinstance(s, dict) and "if" in s and "update_json" in str(s["if"]))
    return {k: v for t in schritt["then"] if isinstance(t, dict) and "variables" in t for k, v in t["variables"].items()}


@pytest.mark.parametrize("trigger_hh, trigger_mm, verzug_min, erwartet", [
    (14, 0, 0, 27),    # puenktlich: Slot 13:30-14:00
    (14, 0, 17, 27),   # 17 Minuten in der Warteschlange: derselbe Slot, nicht 14:00-14:30
    (0, 0, 16, 47),    # Mitternachtslauf verspaetet: letzter Slot des Vortags
])
def test_slot_index_folgt_dem_trigger_nicht_der_uhr(blueprint, tag, trigger_hh, trigger_mm, verzug_min, erwartet):
    """
    mode: queued kann den Halbstundenlauf hinter andere Laeufe schieben. Der Slot,
    dessen Verbrauch verbucht wird, ist der vor der Trigger-Zeit - egal, wann der
    Lauf tatsaechlich rechnet. Sonst landet der Wert ab 15 Minuten Verzug im
    falschen Slot des EMA-Profils, an dem Blockade und Prio 6 haengen.
    """
    trigger_zeit = zeit(tag, trigger_hh, trigger_mm)
    h = szenario(blueprint, trigger_zeit + dt.timedelta(minutes=verzug_min), trigger_id="update_json")
    vars_ = _update_json_variablen(blueprint)
    ctx = {"trigger": {"id": "update_json", "now": trigger_zeit}}
    ctx.update(h._aufloesen({"var_hausverbrauch_json": vars_["var_hausverbrauch_json"]}, ctx))
    assert h._aufloesen(vars_["h_index"], ctx) == erwartet
    ist_mitternacht = h._aufloesen(vars_["ist_mitternachtslauf"], ctx)
    assert ist_mitternacht is (trigger_hh == 0), f"ist_mitternachtslauf={ist_mitternacht!r}"


# --------------------------------------------------------------------------
# Waermepumpen-Felder: Pflicht nur bei eingeschaltetem Boost
# --------------------------------------------------------------------------
@pytest.mark.parametrize("boost, fehlend_erwartet", [
    (False, []),
    (True, ["Warmwasserspeicher (Entität)", "Stellgröße: Einmal-Ladung (Button oder Schalter)"]),
])
def test_wp_felder_sind_nur_mit_boost_pflicht(blueprint, tag, boost, fehlend_erwartet):
    """
    Ein Standort ohne Waermepumpe laesst die Felder leer; mit Boost muessen sie
    belegt sein. Die Hysterese nicht: manche Integrationen bieten sie nur lesbar.
    """
    h = szenario(blueprint, zeit(tag, 10, 0), input_overrides={
        "wp_boost_aktiv": boost, "wp_water_heater": "", "wp_hysterese_number": "", "wp_boost_button": ""})
    fehlend = h.auswerten(bis="pflicht_liste")["pflicht_liste"]
    assert fehlend == fehlend_erwartet


# --------------------------------------------------------------------------
# Entlade-Untergrenze: nachts nur so tief, wie die naechsten Tage auffuellen
# --------------------------------------------------------------------------
# Erwartungswerte von Hand: Kapazitaet 32,15 kWh, Verbrauch 48 x 0,19 = 9,12 kWh/Tag,
# Wirkungsgrad 0,92, Vertrauen 1 / 0,7 / 0,5, P10 = P50, Mindest 50 %, Ziel 90 %.
def _tou(soc):
    from conftest import fake_entity
    return {fake_entity(f"wr_tou_{i}", "number"): Zustand(fake_entity(f"wr_tou_{i}", "number"), str(soc)) for i in range(1, 7)}


@pytest.mark.parametrize("lage, prognose, b_stern, f_soc", [
    ("Sommer: 40/40/40 kWh, alles wuerde einspeisen -> Minimum", (40, 40, 40), 192.7, 20),
    ("Herbst: 15/5/5 kWh, morgen 10,1 kWh Zwischenmaximum = 31,4 % -> 90 - 31,4 = 58,6 -> 55", (15, 5, 5), 31.4, 55),
    ("Dezember: 2/2/2 kWh, keine Auffuellung -> halten beim Ladestand 85", (2, 2, 2), 0.0, 85),
    ("Strecke: 3/30/30 kWh, Sonnentage ab uebermorgen (0,7 / 0,5) geben die Nacht davor frei: 27,7 -> 25", (3, 30, 30), 72.3, 25),
])
def test_entlade_untergrenze(blueprint, tag, lage, prognose, b_stern, f_soc):
    """
    Von Hand (Herbst): morgen in heutiger Form skaliert auf 15 kWh, Profil 0,19 kWh je Slot.
    Ueberschuss-Slots 09:00-17:30 (18 Slots): 14,70 kWh x 0,92 - 18 x 0,19 = 10,10 kWh Zwischenmaximum
    am Ende des PV-Tags; Tag 3/4 mit 5 kWh bleiben negativ. 10,10 / 32,15 = 31,4 %.
    Strecke: morgen ohne Ueberschuss, Tag 3 (0,7) 14,38 kWh, dessen Abend/Nacht -6,4 kWh,
    Tag 4 (0,5) +15,3 kWh bis zum Abend -> 23,24 kWh am Ende von Tag 4 = 72,3 %.
    """
    ctx = szenario(blueprint, zeit(tag, 21, 0), soc=85.0, prognose_tage_kwh=prognose).auswerten(bis="tou_schreiben")
    assert ctx["entlade_aktiv"] is True
    assert ctx["b_stern_pct"] == pytest.approx(b_stern, abs=0.1), lage
    assert ctx["f_soc"] == f_soc, lage
    ref = plan_referenz(zeit(tag, 21, 0), tage_aus_szenario(zeit(tag, 21, 0), prognose), [0.19] * 48,
                        kap_kwh=ctx["batterie_kapazitaet"], soc=85.0)
    assert ctx["b_stern_pct"] == pytest.approx(ref["b_pct"], abs=0.01) and ctx["f_soc"] == ref["f_soc"], lage


@pytest.mark.parametrize("soc, tou, erwartet", [
    (95.0, 20, False),   # weit ueber der Grenze: Register bleibt, bis es wirken kann
    (63.0, 20, False),   # 63 > 60 + 2: noch ein Lauf zu frueh
    (62.0, 20, True),    # 62 <= 60 + 2: jetzt schreiben, die Nacht laeuft auf die Grenze zu
    (62.0, 57, False),   # Aenderung 60 - 57 = 3 < 5 Punkte
])
def test_untergrenze_wird_nur_beim_annaehern_geschrieben(blueprint, tag, soc, tou, erwartet):
    """Morgen 14 kWh: Rohwert 61,4 -> Plan 60; der Ladestand liegt in allen Faellen ueber dem Rohwert (kein Halten)."""
    h = szenario(blueprint, zeit(tag, 21, 0), soc=soc, prognose_tage_kwh=(14, 5, 5), zustands_overrides={**_tou(tou), **_leistung(400)})
    ctx = h.auswerten(bis="tou_schreiben")
    assert 61 < ctx["f_roh"] < 62 and ctx["halten_fall"] is False
    assert ctx["f_soc"] == 60
    assert ctx["tou_schreiben"] is erwartet


def test_untergrenze_liegt_auf_dem_5er_raster(blueprint, tag):
    """Strecke: Einspeise-Kandidat 27,7 -> abgerundet 25, nicht 27; Halten bleibt am Ladestand (83), nicht 80."""
    ctx = szenario(blueprint, zeit(tag, 21, 0), soc=85.0, prognose_tage_kwh=(3, 30, 30)).auswerten(bis="f_soc")
    assert ctx["f_roh"] == pytest.approx(27.7, abs=0.1)
    assert ctx["f_soc"] == 25
    ctx = szenario(blueprint, zeit(tag, 21, 0), soc=83.0, prognose_tage_kwh=(2, 2, 2)).auswerten(bis="f_soc")
    assert ctx["f_roh"] == pytest.approx(90.0, abs=0.05)
    assert ctx["f_soc"] == 83


def _leistung(watt):
    from conftest import fake_entity
    e = fake_entity("battery_power_sensor", "sensor")
    return {e: Zustand(e, str(watt))}


def _tagesmax(soc):
    from conftest import fake_entity
    e = fake_entity("helper_max_soc_heute", "input_number")
    return {e: Zustand(e, str(soc))}


def test_halten_wird_erst_beim_entladen_geschrieben(blueprint, tag):
    """Dezember: Untergrenze 90 ueber dem Ladestand 85 -> Grenze = 85. Geschrieben, sobald die Batterie entlaedt; beim Laden nicht."""
    laedt = szenario(blueprint, zeit(tag, 21, 0), soc=85.0, prognose_tage_kwh=(2, 2, 2), zustands_overrides=_tou(20)).auswerten(bis="tou_schreiben")
    assert laedt["f_roh"] == pytest.approx(90.0, abs=0.05) and laedt["f_soc"] == 85 and laedt["halten_fall"] is True
    assert laedt["batterie_leistung"] == -1500 and laedt["tou_schreiben"] is False
    # Entladung mit 320 W, aber der Ladestand steht noch auf dem Tageshoechststand: ein Anlaufstoss, kein Halten
    stoss = szenario(blueprint, zeit(tag, 21, 0), soc=85.0, prognose_tage_kwh=(2, 2, 2), zustands_overrides={**_tou(20), **_leistung(320)}).auswerten(bis="tou_schreiben")
    assert stoss["entlaedt_nachhaltig"] is False and stoss["tou_schreiben"] is False
    # Ladestand 0.5 Punkte unter dem Tageshoechststand: die Entladung hat begonnen
    entlaedt = szenario(blueprint, zeit(tag, 21, 0), soc=85.0, prognose_tage_kwh=(2, 2, 2), zustands_overrides={**_tou(20), **_leistung(320), **_tagesmax(86)}).auswerten(bis="tou_schreiben")
    assert entlaedt["entlaedt_nachhaltig"] is True and entlaedt["tou_schreiben"] is True
    # Kein Halten-Fall (Plan 60 unter dem Ladestand 62): Schreiben haengt nicht an der Entladung,
    # eine ruhende Batterie genuegt
    plan = szenario(blueprint, zeit(tag, 21, 0), soc=62.0, prognose_tage_kwh=(14, 5, 5), zustands_overrides={**_tou(20), **_leistung(0)}).auswerten(bis="tou_schreiben")
    assert plan["halten_fall"] is False and plan["entlaedt_nachhaltig"] is False and plan["f_soc"] == 60 and plan["tou_schreiben"] is True


@pytest.mark.parametrize("soc, tou, watt, erwartet", [
    (62.0, 20, -1500, False),  # anheben 20 -> 60 beim Laden: wirkt nicht, wartet auf den naechsten Lauf
    (62.0, 20, -100, True),    # Grenze der Ladeleistung: 100 W gelten noch als ruhend
    (62.0, 20, 400, True),     # Entladen: jetzt wirkt die Grenze
    (64.0, 65, -1500, True),   # absenken 65 -> 60 bleibt beim Laden erlaubt (64 <= 65 + 2)
])
def test_untergrenze_wird_beim_laden_nicht_angehoben(blueprint, tag, soc, tou, watt, erwartet):
    """
    Mittags wandert der Plan mit dem Vorlauf-Vertrauen ueber eine 5-%-Stufe und zurueck;
    stand der Ladestand beim Laden im Vorlauf, sprang die Untergrenze 30 -> 35 -> 30.
    Plan wie oben: Rohwert 61,4 -> 60, Ladestand ueber dem Rohwert und im Vorlauf.
    """
    ctx = szenario(blueprint, zeit(tag, 21, 0), soc=soc, prognose_tage_kwh=(14, 5, 5),
                   zustands_overrides={**_tou(tou), **_leistung(watt)}).auswerten(bis="tou_schreiben")
    assert ctx["f_soc"] == 60 and ctx["halten_fall"] is False and ctx["unter_register"] is False
    assert ctx["tou_schreiben"] is erwartet


def test_untergrenze_wird_nicht_nachgezogen_wenn_der_wechselrichter_nicht_haelt(blueprint, tag):
    """Register 70, Ladestand 64.5 und die Batterie entlaedt: der Wechselrichter haelt nicht, die Grenze bleibt."""
    unten = szenario(blueprint, zeit(tag, 2, 0), soc=64.5, prognose_tage_kwh=(2, 2, 2), zustands_overrides={**_tou(70), **_leistung(400)}).auswerten(bis="tou_schreiben")
    assert unten["f_soc"] == 55 and unten["unter_register"] is True and unten["tou_schreiben"] is False
    # Ladestand am Register (Toleranz 1.5): Absenken auf den neuen Plan 45 bleibt erlaubt
    plan = szenario(blueprint, zeit(tag, 2, 0), soc=74.0, prognose_tage_kwh=(30, 30, 30), zustands_overrides={**_tou(75), **_leistung(400)}).auswerten(bis="tou_schreiben")
    assert plan["f_soc"] < 75 and plan["unter_register"] is False and plan["tou_schreiben"] is True


def test_trigger_untergrenze_verletzt(blueprint, tag):
    """Feuert bei Ladestand mehr als 3 Punkte unter dem Register und Entladung ueber 100 W."""
    from conftest import fake_entity
    trig = next(t for t in blueprint["trigger"] if t.get("id") == "untergrenze_verletzt")
    assert trig["for"] == "00:10:00"
    soc, tou, p = fake_entity("battery_soc_sensor", "sensor"), fake_entity("wr_tou_1", "number"), fake_entity("battery_power_sensor", "sensor")
    tv = {"tv_battery_soc": soc, "tv_wr_tou_1": tou, "tv_battery_power": p}
    # Eine gemeldete 0 ist ein fehlender Ladestand, kein Verstoss (dafuer gibt es den Notbetrieb).
    for soc_w, p_w, erwartet in ((66, 300, True), (66, -500, False), (68, 300, False), (66, 50, False), (0, 300, False)):
        h = szenario(blueprint, zeit(tag, 2, 0), soc=soc_w, zustands_overrides={**_tou(70), **_leistung(p_w)})
        assert h._aufloesen(trig["value_template"], dict(tv)) is erwartet, (soc_w, p_w)


# --------------------------------------------------------------------------
# Schatten-BMS: gerechnet wird in seiner Skala, der Wechselrichter bekommt seine
# eigene. Ohne zugewiesenen Sensor ist der Versatz 0 und nichts aendert sich.
# --------------------------------------------------------------------------
def _plan60(blueprint, tag, **kw):
    """Morgen 14 kWh: Rohwert 61,4 -> Plan 60, nachts beim Entladen. Register per Vorgabe."""
    tou = kw.pop("tou", 20)
    return szenario(blueprint, zeit(tag, 21, 0), prognose_tage_kwh=(14, 5, 5),
                    zustands_overrides={**_tou(tou), **_leistung(400)}, **kw).auswerten(bis="tou_schreiben")


def test_schatten_bms_verschiebt_den_registerwert(blueprint, tag):
    """
    Der Fall aus dem Betrieb: Plan 60 %, Schatten-BMS 62 %, Wechselrichter 50 %.
    Ins Register gehoeren 48, damit der Wechselrichter bei 60 % Schatten-Ladestand
    aufhoert zu entladen - er kennt nur sein eigenes BMS.
    """
    ctx = _plan60(blueprint, tag, soc=50.0, schatten_soc=62.0)
    assert ctx["schatten_gueltig"] is True
    assert ctx["soc_deye"] == 50.0 and ctx["aktueller_soc"] == 62.0 and ctx["soc_versatz"] == -12.0
    assert ctx["f_soc"] == 60 and ctx["tou_schreibwert"] == 48
    # Zurueckgelesen steht das Register in der Steuerungs-Skala, sonst vergliche
    # die halbe Kaskade Ladestand gegen Registerwert.
    assert ctx["tou_ist_register"] == 20 and ctx["tou_ist"] == 32
    assert ctx["tou_schreiben"] is True


def test_ohne_schatten_bms_bleibt_die_skala_unveraendert(blueprint, tag):
    """Der Normalfall: kein zweiter Sensor, kein Versatz, jeder Ausdruck wie zuvor."""
    ctx = _plan60(blueprint, tag, soc=62.0)
    assert ctx["schatten_gueltig"] is False and ctx["soc_versatz"] == 0
    assert ctx["aktueller_soc"] == ctx["soc_deye"] == 62.0
    assert ctx["tou_ist"] == ctx["tou_ist_register"] == 20
    assert ctx["tou_schreibwert"] == ctx["f_soc"] == 60


@pytest.mark.parametrize("wert", ["unavailable", "unknown", 0, -5, 101])
def test_schatten_bms_ohne_brauchbaren_wert_faellt_zurueck(blueprint, tag, wert):
    """
    Ueber | float() wuerde ein ausgefallener Sensor als 0 % durchgehen und die
    Untergrenze in den Keller ziehen. Dann gilt wieder der Wert des Wechselrichters.
    """
    ctx = _plan60(blueprint, tag, soc=62.0, schatten_soc=wert)
    assert ctx["schatten_gueltig"] is False
    assert ctx["aktueller_soc"] == 62.0 and ctx["soc_versatz"] == 0
    assert ctx["tou_schreibwert"] == ctx["f_soc"]


@pytest.mark.parametrize("schatten, gueltig", [
    (90.0, True),    # 40 Punkte Abstand: gerade noch hingenommen
    (90.5, False),   # darueber misst eines der beiden BMS falsch
    (9.5, False),    # 40,5 Punkte nach unten, gleiche Grenze
])
def test_schatten_bms_gilt_nur_bis_zur_zulaessigen_abweichung(blueprint, tag, schatten, gueltig):
    ctx = _plan60(blueprint, tag, soc=50.0, schatten_soc=schatten)
    assert ctx["schatten_gueltig"] is gueltig
    assert ctx["soc_versatz"] == (50.0 - schatten if gueltig else 0)


def test_registerwert_wird_aufgerundet_und_auf_das_register_geklemmt(blueprint, tag):
    """
    Aufrunden ist die Richtung, die frueher haelt: 48,4 wird zu 49. Nach unten ist
    bei 0 Schluss - tiefer kennt das Register nicht.
    """
    krumm = _plan60(blueprint, tag, soc=50.4, schatten_soc=62.0)
    assert krumm["soc_versatz"] == pytest.approx(-11.6) and krumm["f_soc"] == 60
    assert krumm["tou_schreibwert"] == 49
    # Minimum 10 %, Wechselrichter 40 Punkte unter dem Schatten-BMS: 10 - 40 -> 0
    tief = szenario(blueprint, zeit(tag, 21, 0), soc=22.0, schatten_soc=62.0,
                    prognose_tage_kwh=(40, 40, 40), zustands_overrides=_tou(20),
                    input_overrides={"default_tou_soc": 10}).auswerten(bis="tou_schreiben")
    assert tief["soc_versatz"] == -40.0 and tief["f_soc"] == 10
    assert tief["tou_schreibwert"] == 0


def test_registerwert_wird_dem_wandernden_versatz_nachgezogen(blueprint, tag):
    """
    Der Versatz ist nicht fest. Steht das Register auf 48 und laufen die beiden BMS
    aufeinander zu, sackt die wirksame Grenze ab; die 5-Punkte-Schwelle faengt das,
    ohne dass sich der Plan geaendert haette.
    """
    sitzt = _plan60(blueprint, tag, soc=50.0, schatten_soc=62.0, tou=48)
    assert sitzt["tou_ist"] == 60.0 and sitzt["tou_schreiben"] is False
    naeher = _plan60(blueprint, tag, soc=55.0, schatten_soc=62.0, tou=48)
    assert naeher["soc_versatz"] == -7.0 and naeher["tou_ist"] == 55.0
    assert naeher["tou_schreiben"] is True and naeher["tou_schreibwert"] == 53


def test_notstromreserve_nimmt_den_abschaltwert_ohne_versatz(blueprint, tag):
    """
    Das BMS haelt seinen Ladestand unten, bis die Zellspannung faellt; der Wechselrichter
    schaltet also nahe echt leer ab, auch wenn er darueber zu tief anzeigt. Gleiche Lage wie
    test_notstromreserve_hebt_die_untergrenze: Reserve 27,6 % mit und ohne Versatz.
    """
    basis = dict(forecast=prognose_gleichmaessig(tag, 2.0), prognose_tage_kwh=(40, 40, 40),
                 zustands_overrides=_notstrom_zustaende([200] * 48))
    ctx = szenario(blueprint, zeit(tag, 21, 0), soc=65.0, schatten_soc=89.0, **basis).auswerten(bis="f_soc")
    assert ctx["soc_versatz"] == -24.0 and ctx["shutdown_soc"] == 10
    assert ctx["reserve_pct"] == pytest.approx(27.648, abs=0.01)
    assert ctx["reserve_5"] == 30 and ctx["f_soc"] == 30


def _ueber_voll(blueprint, tag, soc, dauer_max=None, tou=95):
    """21:00, kaum PV, Notstromlast 1,2 kW: die Reserve verlangt rund 200 % der Batterie."""
    eingaben = {} if dauer_max is None else {"dauer_max_soc": dauer_max}
    return szenario(blueprint, zeit(tag, 21, 0), soc=soc, forecast=prognose_gleichmaessig(tag, 0.3),
                    prognose_tage_kwh=(2, 2, 2), input_overrides=eingaben,
                    zustands_overrides={**_notstrom_zustaende([600] * 48), **_tou(tou), **_leistung(400)})


def test_hoechste_untergrenze_deckelt_die_notstromreserve(blueprint, tag):
    """
    Verlangt die Reserve mehr, als die Batterie fasst, haelt die Planung sie nicht dauerhaft
    nahe voll: Die Untergrenze bleibt bei der hoechsten Untergrenze (Standard 90 %), und
    eine Batterie darueber darf bis dorthin entladen. Geschrieben wird wie immer erst,
    wenn der Ladestand hoechstens 2 Punkte ueber dem Register steht.
    """
    h = _ueber_voll(blueprint, tag, soc=96.0)
    ctx = h.auswerten()
    assert ctx["dauer_max_soc"] == 90 and ctx["reserve_5"] > 100
    assert ctx["f_roh_offen"] == ctx["reserve_5"] and ctx["f_roh"] == 90
    assert ctx["f_soc"] == 90 and ctx["halten_fall"] is False
    assert ctx["tou_schreiben"] is True and ctx["tou_schreibwert"] == 90
    block = next(st for st in blueprint["action"] if isinstance(st, dict) and "if" in st
                 and str(st["if"]) == str([{"condition": "template", "value_template": "{{ tou_schreiben }}"}]))
    log = next(a for a in block["then"] if a.get("action") == "logbook.log")
    meldung = " ".join(str(h._aufloesen(log["data"]["message"], ctx)).split())
    assert "von 95 % auf 90 % gesetzt" in meldung, meldung
    assert f"höchstens die höchste Untergrenze 90 % statt {ctx['reserve_5']} %, auf volle 5 % abgerundet." in meldung, meldung


def test_hoechste_untergrenze_haelt_darunter_wie_bisher(blueprint, tag):
    """Unter der Grenze aendert sich nichts: Die Batterie wird auf ihrem Ladestand gehalten."""
    ctx = _ueber_voll(blueprint, tag, soc=60.0).auswerten(bis="halten_fall")
    assert ctx["f_roh"] == 90 and ctx["f_soc"] == 60 and ctx["halten_fall"] is True


def test_hoechste_untergrenze_100_schaltet_den_deckel_ab(blueprint, tag):
    """Mit 100 % gilt die bisherige Rechnung: Die Batterie wird bei 98 % gehalten."""
    ctx = _ueber_voll(blueprint, tag, soc=98.0, dauer_max=100).auswerten(bis="halten_fall")
    assert ctx["f_roh"] == 100 and ctx["f_soc"] == 98 and ctx["halten_fall"] is True


def test_hoechste_untergrenze_deckelt_die_vollladung(blueprint, tag):
    """
    Gleiche Lage wie test_vollladung_faellig_hebt_das_ziel_auf_100, aber kaum Auffuellung:
    Ziel 100 % plus Puffer verlangte eine Untergrenze ueber 90 %; gedeckelt entlaedt die
    Batterie nachts bis 90 %, das Laden auf 100 % am Tag bleibt unberuehrt.
    """
    ctx = szenario(blueprint, zeit(tag, 21, 0), soc=97.0, prognose_tage_kwh=(3, 2, 2),
                   zustands_overrides=_liste_voll_vor(tag, 9)).auswerten(bis="halten_fall")
    assert ctx["vollladung_plan"] is True and ctx["ziel_soc_eff"] == 100
    assert ctx["f_roh_offen"] > 90 and ctx["f_roh"] == 90 and ctx["f_soc"] == 90
    assert ctx["halten_fall"] is False


def test_tou_minimum_wird_ebenfalls_umgerechnet(blueprint, tag):
    """Auch der Rueckfallwert ohne Entlade-Planung meint den echten Ladestand."""
    ctx = _plan60(blueprint, tag, soc=50.0, schatten_soc=62.0)
    assert ctx["default_tou_soc"] == 20 and ctx["tou_minimum_wert"] == 8
    ohne = _plan60(blueprint, tag, soc=50.0)
    assert ohne["tou_minimum_wert"] == ohne["default_tou_soc"] == 20


def test_meldung_schatten_bms_nennt_den_rueckfall(blueprint, tag):
    """Ohne Meldung bliebe der Rueckfall unbemerkt - am Verhalten sieht man ihn nicht."""
    block = next(st for st in blueprint["action"]
                 if isinstance(st, dict) and "if" in st and "schatten_gueltig" in str(st["if"]))
    h = szenario(blueprint, zeit(tag, 21, 0), soc=50.0, schatten_soc="unavailable")
    text = " ".join(h.render(block["then"][0]["data"]["message"], h.auswerten()).split())
    assert "Ladestand (SOC) des Wechselrichters 50 %" in text and "nicht verfügbar ist" in text
    weit = szenario(blueprint, zeit(tag, 21, 0), soc=50.0, schatten_soc=95.0)
    text2 = " ".join(h.render(block["then"][0]["data"]["message"], weit.auswerten()).split())
    assert "95 % um 45 % abweicht, mehr als die erlaubten 40 %" in text2


def test_meldung_untergrenze_nicht_gehalten(blueprint, tag):
    h = szenario(blueprint, zeit(tag, 2, 0), soc=66.0, prognose_tage_kwh=(2, 2, 2), zustands_overrides={**_tou(70), **_leistung(326)})
    ctx = h.auswerten()
    ctx["trigger"] = {"id": "untergrenze_verletzt", "now": h.jetzt}
    block = next(st for st in blueprint["action"] if isinstance(st, dict) and "if" in st and "untergrenze_verletzt" in str(st["if"]))
    text = " ".join(h.render(block["then"][0]["data"]["message"], ctx).split())
    assert "Register bleibt auf 70 %" in text and "Ladestand (SOC) 66 % < Untergrenze 70 % − 3 %" in text and "326 W" in text
    assert block["then"][-1].get("stop")



def test_ohne_prognose_morgen_bleibt_die_planung_aus(blueprint, tag):
    ctx = szenario(blueprint, zeit(tag, 21, 0), soc=60.0, prognose_tage_kwh=None, zustands_overrides=_tou(20)).auswerten(bis="tou_schreiben")
    assert ctx["entlade_aktiv"] is False
    assert ctx["prognose_tage"] == []
    assert ctx["tou_schreiben"] is False


def _liste_voll_vor(tag, tage):
    """Die 100-%-Tage-Liste, zuletzt voll vor so vielen Tagen."""
    from conftest import fake_entity
    eid = fake_entity("json_tracking_sensor", "input_text")
    return {eid: Zustand(eid, json.dumps([(tag - dt.timedelta(days=d)).isoformat() for d in (tage, tage + 1, tage + 2)]))}


@pytest.mark.parametrize("soc, f_soc", [
    (85.0, 75),   # entlaedt bis 75 %, morgen fuellt 31,4 % auf: 106 % erwartet
    (74.0, 74),   # Planwert 75 % ueber dem Ladestand: halten
])
def test_vollladung_faellig_hebt_das_ziel_auf_100(blueprint, tag, soc, f_soc):
    """
    Herbst-Lage, der Abend vor dem ersten faelligen Tag (zuletzt voll vor 9 Tagen, nach
    Sonnenuntergang zaehlt schon morgen): Ziel 100 % plus Puffer 5 % -> 105 - 31,4 = 73,6
    -> aufgerundet 75. Ohne Puffer und abgerundet (65) bliebe sie schon bei einem Tag
    4 Punkte unter der Prognose unter 99 %.
    """
    ctx = szenario(blueprint, zeit(tag, 21, 0), soc=soc, prognose_tage_kwh=(15, 5, 5),
                   zustands_overrides=_liste_voll_vor(tag, 9)).auswerten(bis="tou_schreiben")
    assert ctx["tage_seit_voll"] == 9 and ctx["plan_tage_seit_voll"] == 10
    assert ctx["vollladung_heute"] is False
    assert ctx["vollladung_faellig"] is True and ctx["vollladung_plan"] is True
    assert ctx["vollladung_versuch"] == 1 and ctx["vollladung_puffer"] == 5
    assert ctx["ziel_soc_eff"] == 100
    assert ctx["b_stern_pct"] == pytest.approx(31.4, abs=0.1)
    assert ctx["f_ziel"] == 75
    assert ctx["f_soc"] == f_soc
    assert ctx["halten_fall"] is (soc < 75)
    ref = plan_referenz(zeit(tag, 21, 0), tage_aus_szenario(zeit(tag, 21, 0), (15, 5, 5)), [0.19] * 48,
                        kap_kwh=ctx["batterie_kapazitaet"], soc=soc, vollladung=True, puffer=5)
    assert ctx["f_soc"] == ref["f_soc"]


@pytest.mark.parametrize("voll_vor, versuch, puffer, f_ziel", [
    (9, 1, 5, 75),     # 105 - 31,4 = 73,6 -> 75
    (10, 2, 10, 80),   # am ersten faelligen Tag nicht voll geworden: 110 - 31,4 = 78,6 -> 80
    (11, 3, 15, 85),
    (12, 4, 20, 90),
    (14, 6, 20, 90),   # hoechstens 20 Punkte
])
def test_vollladung_puffer_waechst_je_versuch(blueprint, tag, voll_vor, versuch, puffer, f_ziel):
    """Bleibt die Batterie am faelligen Tag unter voll, plant der naechste Abend mit 5 Punkten mehr Puffer."""
    ctx = szenario(blueprint, zeit(tag, 21, 0), soc=95.0, prognose_tage_kwh=(15, 5, 5),
                   zustands_overrides=_liste_voll_vor(tag, voll_vor)).auswerten(bis="tou_schreiben")
    assert ctx["vollladung_versuch"] == versuch and ctx["vollladung_puffer"] == puffer
    assert ctx["f_ziel"] == f_ziel and ctx["f_soc"] == f_ziel
    ref = plan_referenz(zeit(tag, 21, 0), tage_aus_szenario(zeit(tag, 21, 0), (15, 5, 5)), [0.19] * 48,
                        kap_kwh=ctx["batterie_kapazitaet"], soc=95.0, vollladung=True, puffer=puffer)
    assert ctx["f_soc"] == ref["f_soc"]


def test_vollladung_rundet_auf_nicht_zum_naechsten(blueprint, tag):
    """
    Morgen 16 kWh: B* 34,2 % -> 105 - 34,2 = 70,8. Aufgerundet 75; zum naechsten Schritt
    gerundet stuende 70 da, und ein Tag knapp unter der Prognose verfehlte voll.
    """
    ctx = szenario(blueprint, zeit(tag, 21, 0), soc=95.0, prognose_tage_kwh=(16, 5, 5),
                   zustands_overrides=_liste_voll_vor(tag, 9)).auswerten(bis="tou_schreiben")
    assert ctx["b_stern_pct"] == pytest.approx(34.2, abs=0.1)
    assert ctx["f_ziel"] == 75 and ctx["f_soc"] == 75
    ref = plan_referenz(zeit(tag, 21, 0), tage_aus_szenario(zeit(tag, 21, 0), (16, 5, 5)), [0.19] * 48,
                        kap_kwh=ctx["batterie_kapazitaet"], soc=95.0, vollladung=True, puffer=5)
    assert ref["f_soc"] == 75


def test_vollladung_rundet_den_angezeigten_wert(blueprint, tag):
    """
    Morgen 14,48 kWh: B* 29,966 % -> 105 - 29,966 = 75,034. Gerundet wird, was das Logbuch
    zeigt (75,0), sonst stuende "= 75.0 %, aufgerundet 80 %" da.
    """
    ctx = szenario(blueprint, zeit(tag, 21, 0), soc=95.0, prognose_tage_kwh=(14.48, 5, 5),
                   zustands_overrides=_liste_voll_vor(tag, 9)).auswerten(bis="tou_schreiben")
    assert ctx["b_stern_pct"] == pytest.approx(29.966, abs=0.01)
    assert ctx["f_ziel"] == 75
    ref = plan_referenz(zeit(tag, 21, 0), tage_aus_szenario(zeit(tag, 21, 0), (14.48, 5, 5)), [0.19] * 48,
                        kap_kwh=ctx["batterie_kapazitaet"], soc=95.0, vollladung=True, puffer=5)
    assert ref["f_soc"] == 75


@pytest.mark.parametrize("stunde, minute, tag_versatz, faellig, versuch", [
    (18, 0, 0, False, 0),   # vor Sonnenuntergang zaehlt noch heute: 9 Tage, nicht faellig
    (21, 0, 0, True, 1),    # nach Sonnenuntergang plant sie fuer morgen
    (23, 30, 0, True, 1),
    (0, 30, 1, True, 1),    # Mitternacht aendert nichts
    (12, 0, 1, True, 1),    # am faelligen Tag selbst
])
def test_vollladung_faellig_ab_sonnenuntergang_nicht_ab_mitternacht(blueprint, tag, stunde, minute, tag_versatz, faellig, versuch):
    """
    Zuletzt voll vor 9 Tagen: Die Nacht vor dem ersten faelligen Tag plant schon ab dem Abend
    auf 100 %. Spraenge die Faelligkeit erst um Mitternacht, haette die Batterie bis dahin
    unter die neue Untergrenze entladen, und vom Puffer bliebe nur der Rest.
    """
    jetzt = zeit(tag + dt.timedelta(days=tag_versatz), stunde, minute)
    ctx = szenario(blueprint, jetzt, soc=95.0, prognose_tage_kwh=(15, 5, 5),
                   zustands_overrides=_liste_voll_vor(tag, 9)).auswerten(bis="tou_schreiben")
    assert ctx["vollladung_faellig"] is faellig and ctx["vollladung_versuch"] == versuch


@pytest.mark.parametrize("voll_vor, text", [
    (9, "31.4 % + Puffer 5 % = 73.6 %, auf volle 5 % aufgerundet 75 %,"),
    (10, "31.4 % + Puffer 10 % im 2. Versuch = 78.6 %, auf volle 5 % aufgerundet 80 %,"),
])
def test_vollladung_nennt_den_puffer_im_logbuch(blueprint, tag, voll_vor, text):
    """Die Meldung beim Schreiben der Untergrenze fuehrt Puffer und Versuch als Teil des Ziel-Kandidaten."""
    soc = 76.0 if voll_vor == 9 else 81.0
    h = szenario(blueprint, zeit(tag, 21, 0), soc=soc, prognose_tage_kwh=(15, 5, 5),
                 zustands_overrides={**_liste_voll_vor(tag, voll_vor), **_tou(20), **_leistung(400)})
    ctx = h.auswerten()
    assert ctx["tou_schreiben"] is True
    block = next(st for st in blueprint["action"] if isinstance(st, dict) and "if" in st
                 and str(st["if"]) == str([{"condition": "template", "value_template": "{{ tou_schreiben }}"}]))
    log = next(a for a in block["then"] if a.get("action") == "logbook.log")
    meldung = " ".join(str(h._aufloesen(log["data"]["message"], ctx)).split())
    assert f"von 20 % auf {ctx['f_soc']} % gesetzt" in meldung, meldung
    assert "Ziel-Kandidat = Ziel-Ladestand 100 % − beste Auffüllung " + text in meldung, meldung
    assert f"Ziel 100 %, da Tage ohne Vollladung {voll_vor + 1} (bis morgen gezählt) > 9.)" in meldung, meldung


def test_vollladung_ohne_auffuellung_plant_auf_das_normale_ziel(blueprint, tag):
    """Faellig, aber keine Sonne in Sicht (B* = 0): kein Puffer, das Logbuch nennt kein Ziel 100 %."""
    from conftest import fake_entity
    eid = fake_entity("json_tracking_sensor", "input_text")
    liste = json.dumps([(tag - dt.timedelta(days=d)).isoformat() for d in (12, 13, 14)])
    ctx = szenario(blueprint, zeit(tag, 21, 0), soc=83.0, prognose_tage_kwh=(1, 1, 1),
                   zustands_overrides={eid: Zustand(eid, liste)}).auswerten(bis="tou_schreiben")
    assert ctx["vollladung_faellig"] is True and ctx["vollladung_plan"] is False
    assert ctx["b_stern_pct"] == 0 and ctx["ziel_soc_eff"] == 90 and ctx["f_ziel"] == 90
    assert ctx["f_soc"] == 83
    # Am Register vorbei schreibt der Lauf, sobald der Ladestand an die Untergrenze kommt
    h = szenario(blueprint, zeit(tag, 21, 0), soc=91.0, prognose_tage_kwh=(1, 1, 1),
                 zustands_overrides={eid: Zustand(eid, liste), **_tou(20), **_leistung(400)})
    ctx = h.auswerten()
    assert ctx["vollladung_plan"] is False and ctx["tou_schreiben"] is True
    block = next(st for st in blueprint["action"] if isinstance(st, dict) and "if" in st
                 and str(st["if"]) == str([{"condition": "template", "value_template": "{{ tou_schreiben }}"}]))
    log = next(a for a in block["then"] if a.get("action") == "logbook.log")
    meldung = " ".join(str(h._aufloesen(log["data"]["message"], ctx)).split())
    assert "Ziel-Ladestand 90 %" in meldung and "Ziel 100 %" not in meldung and "Puffer" not in meldung, meldung


def test_vollladung_zaehlt_den_heutigen_volltag_sofort(blueprint, tag):
    """
    Dieselbe Lage, die Batterie war heute aber schon voll: Die Liste bekommt den Tag erst um 23:58,
    der Abend plant trotzdem wieder auf 90 % -> Untergrenze 90 - 31,4 = 58,6 -> 55.
    """
    from conftest import fake_entity, standard_inputs
    eid = fake_entity("json_tracking_sensor", "input_text")
    voll = standard_inputs(blueprint)["helper_batterie_heute_voll"]
    liste = json.dumps([(tag - dt.timedelta(days=d)).isoformat() for d in (12, 13, 14)])
    ctx = szenario(blueprint, zeit(tag, 21, 0), soc=85.0, prognose_tage_kwh=(15, 5, 5),
                   zustands_overrides={eid: Zustand(eid, liste), voll: Zustand(voll, "on")}).auswerten(bis="tou_schreiben")
    assert ctx["tage_seit_voll"] == 12
    assert ctx["vollladung_faellig"] is False
    assert ctx["ziel_soc_eff"] == 90
    assert ctx["f_soc"] == 55


# --------------------------------------------------------------------------
# Abend-Diagnose: was die Prognose fuer heute allein versprach
# --------------------------------------------------------------------------
@pytest.mark.parametrize("kw_je_slot, p10_anteil, p50_gewicht, erwartet, grund", [
    ([2.0] * 16, 1.0, 0.5, 11.52, "16 x (1,0 kWh x 0,92 - 0,2) = 11,52 kWh; Nacht-Defizite davor zaehlen nicht"),
    ([2.0] * 8 + [0.0] * 4 + [2.0] * 8, 1.0, 0.5, 10.72, "8 x 0,72 - 4 x 0,2 + 8 x 0,72 = 10,72 kWh; die Luecke dazwischen zaehlt"),
    ([2.0] * 16, 0.5, 0.5, 7.84, "Blend 0,5 x 1,0 + 0,5 x 0,5 = 0,75 kWh: 16 x (0,75 x 0,92 - 0,2) = 7,84 kWh"),
    ([2.0] * 16, 0.5, 0.7, 9.312, "Blend 0,7 x 1,0 + 0,3 x 0,5 = 0,85 kWh: 16 x (0,85 x 0,92 - 0,2) = 9,312 kWh"),
])
def test_auffuellung_heute_aus_der_prognose_des_kalendertags(blueprint, tag, kw_je_slot, p10_anteil, p50_gewicht, erwartet, grund):
    """
    Slots ab 09:00, P50 2,0 kW x 0,5 h = 1,0 kWh, gemischt mit P10 wie in der Planung (Gewicht der
    mittleren Prognose), Hausverbrauch 0,2 kWh je Halbstunde, Kapazitaet 32,15 kWh. Gerechnet wird
    der ganze Kalendertag; bei gleicher Prognose nachts wie am Abend dasselbe.
    """
    from conftest import prognose
    fc = prognose(tag, kw_je_slot, dt.time(9, 0), p10_anteil=p10_anteil)
    for stunde in (3, 18):
        ctx = szenario(blueprint, zeit(tag, stunde, 30), forecast=fc, profil_kwh=0.2,
                       input_overrides={"nacht_p50_anteil": p50_gewicht}).auswerten(bis="auffuellung_heute_pct")
        assert ctx["auffuellung_heute_pct"] == pytest.approx(erwartet / ctx["batterie_kapazitaet"] * 100, abs=0.05), grund


# --------------------------------------------------------------------------
# Winzige Zahlen: HA rendert Werte unter 0,0001 als Exponent-Text ('3e-05'),
# die naechste Rechnung damit bricht den ganzen Lauf ab.
# --------------------------------------------------------------------------
def _exponent_texte(ctx):
    import re
    return sorted(k for k, v in ctx.items() if isinstance(v, str) and re.fullmatch(r"-?\d+(\.\d+)?e[-+]\d+", v.strip()))


def test_winziger_rest_ueberschuss_bricht_fall_b_nicht_ab(blueprint, tag):
    """
    Letzter Ueberschuss-Slot 17:30: Blend 0,3806 kW x 0,5 h = 0,1903 kWh gegen Hausverbrauch 0,19 kWh ->
    Rest-Ueberschuss 0,0003 kWh, Puffer 10 % davon = 0,00003 kWh. Ungerundet kam der Puffer als Text
    '2.9999999999999997e-05' an, und fall_b_aktiv brach mit float - str ab.
    """
    from conftest import fake_entity, prognose
    fc = prognose(tag, [0.3806], dt.time(17, 30), p10_anteil=1.0)
    e = fake_entity("pv_erzeugung_heute_sensor", "sensor")  # Realitaets-Check kuerzt nicht
    ctx = szenario(blueprint, zeit(tag, 17, 30), soc=60.0, forecast=fc, zustands_overrides={e: Zustand(e, "999")}).auswerten()
    assert ctx["brutto_ueberschuss_rest"] == pytest.approx(0.0003)
    assert ctx["puffer_fall_b"] == 0.0
    assert isinstance(ctx["fall_b_aktiv"], bool)
    assert _exponent_texte(ctx) == []


def test_winziger_versatz_und_fast_volle_batterie_brechen_die_kette_nicht_ab(blueprint, tag):
    """
    Wechselrichter 52 %, Schatten-BMS 51,99995 %: Versatz 0,00005 -> zaehlt als 0 (bisher '5e-05', Abbruch
    bei f_soc + soc_versatz). Schatten-BMS 99,99999237 % (float32 knapp unter 100): freie Kapazitaet
    32,15 kWh x 7,6e-8 = 2,5e-6 kWh -> 0 (bisher Abbruch bei benoetigt_kwh).
    """
    nah = szenario(blueprint, zeit(tag, 21, 0), soc=52.0, schatten_soc="51.99995").auswerten()
    assert nah["schatten_gueltig"] is True and nah["aktueller_soc"] == 51.99995 and nah["soc_versatz"] == 0
    assert _exponent_texte(nah) == []
    voll = szenario(blueprint, zeit(tag, 12, 0), soc=97.0, schatten_soc="99.99999237060547").auswerten()
    assert voll["freie_kwh"] == 0.0 and voll["benoetigt_kwh"] == voll["defizit_kwh"]
    assert _exponent_texte(voll) == []


@pytest.mark.parametrize("schatten", [60.123456789, 58.987654321, 41.5550001, 20.0000003, 51.995])
def test_zurueckgerechnetes_register_trifft_den_ladestand_genau(blueprint, tag, schatten):
    """
    Deshalb wird der Versatz nicht gerundet: Sitzt der Wechselrichter auf seinem Register (52 = 52), ist der
    Schatten-Ladestand genau die Untergrenze. Ein auf 4 Stellen gerundeter Versatz verschoebe sie um bis zu
    0,00005 - ww_puffer_kwh kaeme als Exponent-Text, und 'aktueller_soc <= tou_ist' (Verlust verbuchen) kippte.
    Ein Versatz von 0,005 liegt ueber der Nullschwelle 0,0001 und zaehlt voll.
    """
    ctx = szenario(blueprint, zeit(tag, 3, 0), soc=52.0, schatten_soc=schatten, zustands_overrides=_tou(52)).auswerten(bis="ww_puffer_kwh")
    assert ctx["aktueller_soc"] == ctx["tou_ist"] and ctx["ww_puffer_kwh"] == 0


def test_schatten_unter_halbem_wechselrichterwert_bricht_warmwasser_nicht_ab(blueprint, tag):
    """
    Wechselrichter 20 % auf seinem Register 20, Schatten-BMS 5,88 %: Zurueckgerechnet liegt die Untergrenze
    nur bis auf einen Rundungsrest beim Ladestand (Versatz groesser als der Schattenwert). Der Puffer
    ueber der Untergrenze ist 0; als Exponent-Text brach ww_tag_start an einem Warmwasser-Tag ab.
    """
    from conftest import prognose, standard_inputs
    zs = dict(_tou(20))
    # Realitaets-Check kuerzt nicht; Batterie laedt, Einspeisung unter der Boost-Schwelle.
    for name, wert in (("pv_erzeugung_heute_sensor", "999"), ("battery_power_sensor", "-6000"), ("grid_export_sensor", "-500")):
        eid = standard_inputs(blueprint)[name]
        eid = eid[0] if isinstance(eid, list) else eid
        zs[eid] = Zustand(eid, wert)
    ctx = szenario(blueprint, zeit(tag, 11, 0), soc=20.0, schatten_soc="5.88", forecast=prognose(tag, [8.0] * 20, dt.time(8, 0), p10_anteil=1.0),
                   profil_kwh=0.2, zustands_overrides=zs,
                   input_overrides={"schwelle_peak_shaving": 20000, "ww_energie_kwh": 3.0}).auswerten()
    assert ctx["ww_tag_frei"] is True and ctx["ww_puffer_kwh"] == 0 and ctx["ww_tag_start"] is False
    assert _exponent_texte(ctx) == []


# --------------------------------------------------------------------------
# Abregelung: erst bei voller Batterie geht Ertrag verloren
# --------------------------------------------------------------------------
@pytest.mark.parametrize("export_w, soc, heute_voll, erwartet", [
    (7000, 99.0, "off", True),    # ueber der Schwelle und voll -> der Wechselrichter regelt ab
    (7000, 95.0, "off", False),   # ueber der Schwelle, aber Peak-Shaving kann noch aufnehmen
    (7000, 95.0, "on", True),     # Tagesmarker gesetzt: Prio 4 laeuft nicht mehr an
    (6000, 99.0, "off", False),   # voll, aber unter der Schwelle -> nichts zu verlieren
])
def test_abregelung_nur_wenn_peak_shaving_nichts_mehr_auffangen_kann(blueprint, tag, export_w, soc, heute_voll, erwartet):
    """
    Gegenbedingung zum Peak-Shaving-Zweig: Der laeuft nur unter 99 % und ohne
    Tagesmarker an. Darueber nimmt die Batterie den Ueberschuss nicht mehr auf,
    und alles ueber der Einspeisegrenze wird abgeregelt.
    """
    from conftest import fake_entity
    g = fake_entity("grid_export_sensor", "sensor")
    v = fake_entity("helper_batterie_heute_voll", "input_boolean")
    h = szenario(blueprint, zeit(tag, 13, 0), soc=soc,
                 zustands_overrides={g: Zustand(g, str(-export_w)), v: Zustand(v, heute_voll)},
                 input_overrides={"schwelle_peak_shaving": 6500})
    ctx = h.auswerten()
    assert ctx["real_export"] == pytest.approx(export_w)
    assert ctx["abregelung_aktiv"] is erwartet


def test_abregelung_meldet_nur_entprellt_oder_zur_halben_stunde(blueprint):
    """Nicht jeder 5-Minuten-Takt schreibt eine Zeile; der entprellte Trigger meldet je Ueberschreitung einmal."""
    block = next(st for st in blueprint["action"]
                 if isinstance(st, dict) and "if" in st and "abregelung_aktiv" in str(st.get("if")))
    bedingung = str(block["if"])
    assert "export_peak_schwelle" in bedingung
    assert "minute % 30 < 5" in bedingung
    text = str(block["then"])
    # Beide Vergleichswerte und die tragenden Zahlen stehen in der Meldung
    for teil in ("real_export", "schwelle_peak_shaving", "Ladestand (SOC)", "freie Ladekapazität"):
        assert teil in text, teil


# --------------------------------------------------------------------------
# Erwartete Einspeisespitze: Grenze bei 90 % der Peak-Shaving-Schwelle
# --------------------------------------------------------------------------
@pytest.mark.parametrize("schwelle_w, erwartet", [
    (6500, False),   # Kurve mit 3,6 kW Spitze minus 0,38 kW Haus = 3,2 kW < 5,85 kW
    (3500, True),    # 3,2 kW >= 3,15 kW
    (3600, False),   # 3,2 kW <  3,24 kW
])
def test_spitze_erwartet_an_der_90_prozent_grenze(blueprint, tag, schwelle_w, erwartet):
    ctx = szenario(blueprint, zeit(tag, 9, 0), input_overrides={"schwelle_peak_shaving": schwelle_w}).auswerten(bis="spitze_erwartet")
    assert ctx["spitze_erwartet_w"] == pytest.approx(3600 - 0.19 * 2000, abs=1)
    assert ctx["spitze_erwartet"] is erwartet


# --------------------------------------------------------------------------
# Fehleinschaetzung: Blockade lief, Spitze blieb aus
# --------------------------------------------------------------------------
@pytest.mark.parametrize("beendet, timer_tage_alt, erwartet", [
    ("on", 1, True),    # Blockade lief, Peak-Timer zuletzt gestern angefasst -> keine Spitze heute
    ("on", 0, False),   # Peak-Timer heute gestartet -> Spitze kam
    ("off", 1, False),  # keine Blockade -> nichts zu beurteilen
])
def test_blockade_ohne_spitze(blueprint, tag, beendet, timer_tage_alt, erwartet):
    import datetime as _dt
    from conftest import fake_entity
    h = szenario(blueprint, zeit(tag, 20, 0))
    h.states.tabelle[h.inputs["helper_blockade_beendet"]].state = beendet
    eid = h.inputs["helper_timer_peak"]
    h.states.tabelle[eid] = Zustand(eid, "idle", {}, last_changed=zeit(tag, 12, 0) - _dt.timedelta(days=timer_tage_alt))
    ctx = h.auswerten(bis="blockade_ohne_spitze")
    assert ctx["peak_timer_heute"] is (timer_tage_alt == 0)
    assert ctx["blockade_ohne_spitze"] is erwartet


def test_horizont_rollt_ohne_sprung_ueber_mitternacht(blueprint, tag):
    """
    Dieselben drei Tage vor und nach Mitternacht: 23:30 sieht morgen (14,66 kWh, heutige Form),
    Tag 3 (15) und Tag 4 (10); 00:00 sieht heute (14,66 aus dem Array), morgen (15), Tag 3 (10).
    Die Gewichte haengen am Vorlauf, nicht am Kalendertag: beide Laeufe rechnen dieselbe Untergrenze.
    """
    abend = szenario(blueprint, zeit(tag, 23, 30), soc=85.0, prognose_tage_kwh=(14.663, 15, 10)).auswerten(bis="f_soc")
    nacht = szenario(blueprint, zeit(tag + dt.timedelta(days=1), 0, 0), soc=85.0, prognose_tage_kwh=(15, 10, 5)).auswerten(bis="f_soc")
    assert [t["name"] for t in abend["prognose_tage"]] == ["morgen", "Tag 3", "Tag 4"]
    assert [t["name"] for t in nacht["prognose_tage"]] == ["heute", "morgen", "Tag 3"]
    assert [t["vertrauen"] for t in abend["prognose_tage"]] == [1.0, 0.7, 0.5]
    assert [t["vertrauen"] for t in nacht["prognose_tage"]] == [1.0, 0.7, 0.5]
    assert abend["b_stern_pct"] == pytest.approx(nacht["b_stern_pct"], abs=0.05)
    assert abend["f_roh"] == pytest.approx(nacht["f_roh"], abs=0.05)
    # Nach Mitternacht zaehlt der heutige PV-Tag ab dem ersten Ueberschuss-Slot (09:00), 9,80 kWh
    # Zwischenmaximum bei Sonnenuntergang = 30,5 % von 32,15 kWh; dunkle Folgetage aendern nichts.
    frueh = szenario(blueprint, zeit(tag, 3, 0), soc=85.0, prognose_tage_kwh=(2, 2, 2)).auswerten(bis="f_soc")
    assert frueh["plan_start"].endswith("09:00:00+02:00")
    assert frueh["b_stern_pct"] == pytest.approx(30.5, abs=0.1) and frueh["f_soc"] == 55


def test_vertrauen_daempft_den_ueberschuss_nicht_die_pv(blueprint, tag):
    """
    Morgen ohne PV, Tag 3 mit 12 kWh gegen 9,12 kWh Tagesverbrauch. Auf die Brutto-PV gerechnet
    (12 x 0,7 x 0,92 = 7,7 < 9,1) bliebe nichts uebrig; auf den Ueberschuss der Slots gerechnet zaehlt
    der Tag mit genau 70 % seines Plus: B* bei Vertrauen 0,7 = 0,7 x B* bei Vertrauen 1,0.
    """
    voll = szenario(blueprint, zeit(tag, 21, 0), soc=85.0, prognose_tage_kwh=(0, 12, 0),
                    input_overrides={"vertrauen_tag3": 1.0}).auswerten(bis="f_soc")
    gedaempft = szenario(blueprint, zeit(tag, 21, 0), soc=85.0, prognose_tage_kwh=(0, 12, 0)).auswerten(bis="f_soc")
    assert gedaempft["prognose_tage"][0]["name"] == "Tag 3" and gedaempft["plan_start"].endswith("09:00:00+02:00")
    assert voll["b_stern_pct"] > 15
    assert gedaempft["b_stern_pct"] == pytest.approx(0.7 * voll["b_stern_pct"], abs=0.01)
    ref = plan_referenz(zeit(tag, 21, 0), tage_aus_szenario(zeit(tag, 21, 0), (0, 12, 0)), [0.19] * 48, kap_kwh=gedaempft["batterie_kapazitaet"])
    assert gedaempft["b_stern_pct"] == pytest.approx(ref["b_pct"], abs=0.01)


def test_defizit_vor_der_sonnenstrecke_mindert_die_auffuellung_nicht(blueprint, tag):
    """
    Dunkle Tage vor einer Sonnenstrecke traegt die Untergrenze selbst, sie zaehlen nicht gegen die
    Auffuellung; ein marginaler Ueberschuss-Slot am dunklen Tag aendert daher nichts.
    Von Hand: Tag 4 mit 30 kWh (Gewicht 0,5) hat 20 Ueberschuss-Slots 08:00-17:30, Summe der
    Netto-Werte 23,80 kWh x 0,5 = 11,90 kWh = 37,0 % von 32,15 kWh -> 100 - 37 = 63 > 50 -> f_roh 53,0 -> 50.
    Mit morgen 15 kWh (Lauf 10,10 kWh) davor gilt das groessere Zwischenmaximum, wieder 11,90 kWh.
    """
    dunkel = szenario(blueprint, zeit(tag, 21, 0), soc=85.0, prognose_tage_kwh=(2, 2, 30)).auswerten(bis="f_soc")
    knapp = szenario(blueprint, zeit(tag, 21, 0), soc=85.0, prognose_tage_kwh=(1.9, 2, 30)).auswerten(bis="f_soc")
    assert dunkel["b_stern_pct"] == pytest.approx(37.0, abs=0.1) and dunkel["f_soc"] == 50
    assert knapp["b_stern_pct"] == pytest.approx(dunkel["b_stern_pct"], abs=0.01) and knapp["f_soc"] == dunkel["f_soc"]
    assert dunkel["plan_start"].endswith("08:00:00+02:00") and dunkel["plan_start"][:10] == (tag + dt.timedelta(days=3)).isoformat()
    tal = szenario(blueprint, zeit(tag, 21, 0), soc=85.0, prognose_tage_kwh=(15, 2, 30)).auswerten(bis="f_soc")
    assert tal["b_stern_pct"] == pytest.approx(37.0, abs=0.1)
    assert [t["name"] for t in tal["prognose_tage"]] == ["morgen", "Tag 3", "Tag 4"]
    assert tal["prognose_tage"][0]["bilanz"] == pytest.approx(7.82, abs=0.05) and tal["prognose_tage"][1]["bilanz"] < 0
    # Ohne jeden Ueberschuss: kein Zaehlbeginn, keine Tage in der Meldung
    keiner = szenario(blueprint, zeit(tag, 21, 0), soc=85.0, prognose_tage_kwh=(2, 2, 2)).auswerten(bis="f_soc")
    assert keiner["plan_start"] is None and keiner["prognose_tage"] == [] and keiner["f_soc"] == 85


def test_folgetag_mit_eigenen_slots_statt_heutiger_form(blueprint, tag):
    """Traegt der Morgen-Sensor detailedForecast, zaehlt dessen Verlauf; ohne Attribut die heutige Form."""
    from conftest import fake_entity, prognose_gleichmaessig
    eid = fake_entity("solcast_morgen_sensor", "sensor")
    morgen = tag + dt.timedelta(days=1)
    # 12 kWh gleichmaessig 10:00-16:00 (12 Slots x 2 kW x 0,5 h), P10 = P50
    slots = prognose_gleichmaessig(morgen, 2.0, von=dt.time(10, 0), slots=12)
    for sl in slots:
        sl["pv_estimate10"] = sl["pv_estimate"]
    mit = szenario(blueprint, zeit(tag, 21, 0), soc=85.0, prognose_tage_kwh=(12, 2, 2),
                   zustands_overrides={eid: Zustand(eid, "12.0", {"estimate10": 12.0, "detailedForecast": slots})}).auswerten(bis="f_soc")
    ohne = szenario(blueprint, zeit(tag, 21, 0), soc=85.0, prognose_tage_kwh=(12, 2, 2)).auswerten(bis="f_soc")
    eintrag = next(t for t in mit["solcast_slot_tage"] if t["datum"] == morgen.isoformat())
    assert eintrag["slots"] is True and sum(eintrag["k"]) == pytest.approx(12.0, abs=0.01)
    # 12 Slots x (1,0 x 0,92 - 0,19) = 8,76 kWh Zwischenmaximum = 27,2 % von 32,15 kWh
    assert mit["b_stern_pct"] == pytest.approx(8.76 / mit["batterie_kapazitaet"] * 100, abs=0.05)
    assert ohne["b_stern_pct"] != pytest.approx(mit["b_stern_pct"], abs=0.5)


def test_solcast_sensoren_noch_nicht_gerollt(blueprint, tag):
    """
    00:15 nach Mitternacht, die Solcast-Sensoren zeigen noch den Vortag: der Heute-Sensor traegt das Array
    von gestern, 'morgen' ist bereits heute. Die Zuordnung ueber das Datum des Arrays haelt die Planung
    gleich, als waeren die Sensoren gerollt.
    """
    from conftest import fake_entity, prognose_real
    heute = tag + dt.timedelta(days=1)
    jetzt = zeit(heute, 0, 15)
    gerollt = szenario(blueprint, jetzt, soc=85.0, prognose_tage_kwh=(15, 10, 5)).auswerten(bis="f_soc")
    e_heute = fake_entity("solcast_heute_sensor", "sensor")
    alt = prognose_real(tag)  # Array von gestern
    verzoegert = szenario(blueprint, jetzt, soc=85.0, prognose_tage_kwh=(14.663, 15, 10),
                          zustands_overrides={e_heute: Zustand(e_heute, "17.65", {"detailedForecast": alt})}).auswerten(bis="f_soc")
    assert [t["datum"] for t in verzoegert["solcast_slot_tage"]][0] == tag.isoformat()
    assert verzoegert["b_stern_pct"] == pytest.approx(gerollt["b_stern_pct"], abs=0.05)
    assert verzoegert["f_soc"] == gerollt["f_soc"]


# --------------------------------------------------------------------------
# Mehrere Dachflaechen: je Solcast-Feld ein Sensor je Flaeche, je Halbstunde addiert
# --------------------------------------------------------------------------
SOLCAST_FELDER = ("solcast_heute_sensor", "solcast_morgen_sensor", "solcast_tag3_sensor", "solcast_tag4_sensor")


def test_zwei_dachflaechen_ergeben_die_summe_beider_prognosen(blueprint, tag):
    """
    Sued 2 kW von 10:00 bis 13:30, West 2 kW von 12:00 bis 15:30: zusammen 4 kW von 12:00 bis 13:30.
    Erwartete Spitze 4000 W - Hausverbrauch 0,19 kWh x 2000 = 3620 W. Alles, was aus der heutigen
    Prognose rechnet, stimmt mit einem Sensor ueberein, der beide Flaechen schon addiert traegt.
    """
    from conftest import prognose, slots_addiert, szenario_dachflaechen, tagessensor
    sued = prognose(tag, [2.0] * 8, dt.time(10, 0))
    west = prognose(tag, [2.0] * 8, dt.time(12, 0))
    summe = slots_addiert(sued, west)
    for jetzt in (zeit(tag, 9, 0), zeit(tag, 12, 10)):
        zwei = szenario_dachflaechen(blueprint, jetzt, {"solcast_heute_sensor": [tagessensor(sued), tagessensor(west)]},
                                     forecast=summe).auswerten()
        eins = szenario(blueprint, jetzt, forecast=summe).auswerten()
        assert zwei["spitze_erwartet_w"] == pytest.approx(3620.0)
        assert zwei["spitze_erwartet_detail"] == "PV-Prognose 4000 W − Hausverbrauch 380 W um 12:00 Uhr"
        for n in ("solcast_heute_fc", "trend_daten", "slot_daten", "blockade_dyn_json", "target_p5", "fall_b_aktiv"):
            assert zwei[n] == eins[n], (jetzt, n)


def test_dachflaechen_in_der_entlade_planung(blueprint, tag):
    """
    Morgen und Tag 3 je Flaeche mit Slot-Array, Tag 4 nur als Tagessumme (3 + 2 kWh, in der heutigen
    Form verteilt). Morgen: 16 Halbstunden mit je (2 kW x 0,5 + 1,4 kW x 0,5) x 0,5 h = 0,85 kWh = 13,6 kWh.
    Die Planung rechnet jeden Tag als Summe beider Flaechen; Referenz ist plan_referenz mit den hier
    addierten Slots.
    """
    from conftest import plan_referenz, prognose, szenario_dachflaechen, tagessensor
    jetzt = zeit(tag, 21, 0)
    t = [tag + dt.timedelta(days=i) for i in range(4)]
    sued = [prognose(d, [2.0 * f] * 8, dt.time(10, 0)) for d, f in zip(t, (1.0, 1.0, 0.5))]
    west = [prognose(d, [2.0 * f] * 8, dt.time(12, 0)) for d, f in zip(t, (1.0, 1.0, 0.5))]
    felder = {name: [tagessensor(s), tagessensor(w)] for name, s, w in zip(SOLCAST_FELDER, sued, west)}
    felder["solcast_tag4_sensor"] = [("3.0", {"estimate10": 3.0}), ("2.0", {"estimate10": 2.0})]
    ctx = szenario_dachflaechen(blueprint, jetzt, felder, soc=85.0).auswerten(bis="f_soc")
    assert ctx["nacht_p50_anteil"] == 0.5

    def blend(*arrays):
        k = [0.0] * 48
        for arr in arrays:
            for s in arr:
                k[s["period_start"].hour * 2 + s["period_start"].minute // 30] += (s["pv_estimate"] + s["pv_estimate10"]) * 0.25
        return k
    tage = {d: blend(s, w) for d, s, w in zip(t, sued, west)}
    tage[t[3]] = [v * 5.0 / sum(tage[t[0]]) for v in tage[t[0]]]
    je_tag = {x["datum"]: x for x in ctx["solcast_slot_tage"]}
    assert sum(je_tag[t[1].isoformat()]["k"]) == pytest.approx(13.6) and je_tag[t[1].isoformat()]["summe"] == pytest.approx(13.6)
    assert je_tag[t[3].isoformat()]["summe"] == pytest.approx(5.0) and je_tag[t[3].isoformat()]["slots"] is False
    for d in t:
        assert je_tag[d.isoformat()]["k"] == pytest.approx(tage[d]), d
    ref = plan_referenz(jetzt, tage, [0.19] * 48, kap_kwh=ctx["batterie_kapazitaet"], soc=85.0)
    assert ctx["b_stern_pct"] == pytest.approx(ref["b_pct"], abs=0.01) and ctx["f_soc"] == ref["f_soc"]


def test_dachflaechen_rollen_um_mitternacht_nacheinander(blueprint, tag):
    """
    00:15, die Sensoren der Westflaeche zeigen noch den Vortag (heute = gestern, morgen = heute ...), die der
    Suedflaeche sind schon gerollt. Jede Flaeche zaehlt je Kalendertag genau einmal, die Planung ist dieselbe
    wie nach dem Rollen beider. Je Feld addiert ergaebe 'heute' Sued von heute plus West von gestern.
    """
    from conftest import prognose, szenario_dachflaechen, tagessensor
    heute = tag + dt.timedelta(days=1)
    jetzt = zeit(heute, 0, 15)
    tage = [heute + dt.timedelta(days=i) for i in range(-1, 4)]   # gestern bis Tag 4
    sued = {d: tagessensor(prognose(d, [2.0] * 8, dt.time(10, 0))) for d in tage}
    west = {d: tagessensor(prognose(d, [1.5] * 8, dt.time(12, 0))) for d in tage}

    def lauf(west_zurueck):
        felder = {name: [sued[tage[i + 1]], west[tage[i + 1 - west_zurueck]]] for i, name in enumerate(SOLCAST_FELDER)}
        return szenario_dachflaechen(blueprint, jetzt, felder, soc=85.0).auswerten(bis="f_soc")
    gerollt, verzoegert = lauf(0), lauf(1)
    k = lambda ctx, d: next(x["k"] for x in ctx["solcast_slot_tage"] if x["datum"] == d.isoformat())  # noqa: E731
    for d in tage[1:4]:   # heute bis Tag 3: der Horizont dieses Laufs
        assert k(verzoegert, d) == pytest.approx(k(gerollt, d)), d
    assert sum(k(gerollt, heute)) == pytest.approx(8 * (2.0 + 1.4 + 1.5 + 1.05) * 0.25)
    assert verzoegert["b_stern_pct"] == pytest.approx(gerollt["b_stern_pct"], abs=0.01)
    assert verzoegert["f_soc"] == gerollt["f_soc"]


def test_einzelner_solcast_sensor_als_text_rechnet_wie_bisher(blueprint, tag):
    """Instanzen von vor der Mehrfachauswahl tragen je Feld einen String statt einer Liste."""
    for jetzt in (zeit(tag, 10, 0), zeit(tag, 21, 0)):
        liste = szenario(blueprint, jetzt, soc=85.0)
        text = szenario(blueprint, jetzt, soc=85.0, input_overrides={n: liste.inputs[n][0] for n in SOLCAST_FELDER})
        a, b = liste.auswerten(), text.auswerten()
        for n in ("solcast_heute_fc", "solcast_slot_tage", "spitze_erwartet_w", "slot_daten", "blockade_dyn_json",
                  "b_stern_pct", "f_soc", "target_p5", "entlade_aktiv"):
            assert a[n] == b[n], (jetzt, n)
    for leer in ("", []):
        ctx = szenario(blueprint, zeit(tag, 10, 0), input_overrides={n: leer for n in SOLCAST_FELDER}).auswerten(bis="f_soc")
        assert ctx["solcast_heute_fc"] is None and ctx["solcast_slot_tage"] == [] and ctx["entlade_aktiv"] is False


# --------------------------------------------------------------------------
# Netzbezug im Halten: Verlust nur, was nachts bezogen UND tags eingespeist wurde
# --------------------------------------------------------------------------
def _halten(bezug, export_heute):
    from conftest import fake_entity
    e1 = fake_entity("helper_halten_bezug", "input_number"); e2 = fake_entity("grid_export_kwh_heute", "sensor")
    return {e1: Zustand(e1, str(bezug)), e2: Zustand(e2, str(export_heute))}


@pytest.mark.parametrize("bezug, export_heute, verlust, grund", [
    (3.0, 12.5, 3.0, "Netzbezug im Halten deckelt"),
    (20.0, 5.0, 5.0, "Tageseinspeisung deckelt"),
    (3.0, 0.0, 0.0, "voll geworden ohne jede Einspeisung: nichts verloren"),
    (0.0, 12.5, 0.0, "kein Verbrauch nach Erreichen der Grenze"),
])
def test_halten_verlust_zweifacher_deckel(blueprint, tag, bezug, export_heute, verlust, grund):
    ctx = szenario(blueprint, zeit(tag, 20, 0), zustands_overrides=_halten(bezug, export_heute)).auswerten(bis="halten_verlust_kwh")
    assert ctx["halten_verlust_kwh"] == pytest.approx(verlust, abs=0.001), grund


def test_halten_verlust_ohne_helfer_null(blueprint, tag):
    ctx = szenario(blueprint, zeit(tag, 20, 0), input_overrides={"helper_halten_bezug": ""}).auswerten(bis="halten_verlust_kwh")
    assert ctx["halten_kwh"] == 0 and ctx["halten_verlust_kwh"] == 0


def _update_json_zweig(blueprint, h, trigger_zeit):
    """Loest die Variablen des update_json-Zweigs auf, wie der Lauf es taete (verschachtelte if-Zweige eingeschlossen)."""
    # Der ganze globale Block vor dem Zweig, wie im Lauf: Die Konstanten (versatz_max)
    # stehen hinter log_kopf, und mit belegtem Schatten-Feld liest der Zweig sie.
    ctx = h.auswerten(bis="var_max_soc_heute")
    ctx["trigger"] = {"id": "update_json", "now": trigger_zeit}
    block = next(s for s in blueprint["action"] if isinstance(s, dict) and "if" in s and "update_json" in str(s["if"]))
    def wahr(bedingungen):
        return all(h._aufloesen(b["value_template"], ctx) for b in bedingungen if b.get("condition") == "template")
    def gehe(schritte):
        for st in schritte:
            if "variables" in st:
                for k, v in st["variables"].items():   # der Reihe nach, wie HA: spaetere Keys sehen fruehere
                    ctx[k] = h._aufloesen(v, ctx)
            elif "if" in st and wahr(st["if"]):
                gehe(st["then"])
    gehe(block["then"])
    return ctx


def _zurueckgesetzt(t: dt.datetime, minuten: float = 30) -> dict:
    """Attribute eines utility_meter, das minuten vor t zurueckgesetzt wurde (HA speichert UTC)."""
    return {"last_reset": (t - dt.timedelta(minutes=minuten)).astimezone(dt.timezone.utc).isoformat()}


@pytest.mark.parametrize("bisher, slot_kwh, soc, tou, erwartet", [
    (2.0, 0.6, 65.0, 65, 2.6),        # Halten: Slot-Verbrauch kommt dazu
    (14.2, 0.6, 65.0, 65, 14.469),    # Deckel: (65-20) % x 32.154 kWh (2 x 314 Ah x 51.2 V) zurueckgehalten
    (2.0, 0.6, 70.0, 65, None),       # Batterie entlaedt noch: kein Halten, nichts geschrieben
])
def test_netzbezug_im_halten_laeuft_im_update_json_zweig_auf(blueprint, tag, bisher, slot_kwh, soc, tou, erwartet):
    from conftest import fake_entity
    tous = {fake_entity(f"wr_tou_{i}", "number"): Zustand(fake_entity(f"wr_tou_{i}", "number"), str(tou)) for i in range(1, 7)}
    e = fake_entity("helper_halten_bezug", "input_number"); tous[e] = Zustand(e, str(bisher))
    h = szenario(blueprint, zeit(tag, 3, 0), soc=soc, hausverbrauch_slot_kwh=slot_kwh, zustands_overrides=tous, trigger_id="update_json")
    ctx = _update_json_zweig(blueprint, h, zeit(tag, 3, 0))
    assert ctx["hb_lage"] is (erwartet is not None) and ctx["hb_haelt"] is (erwartet is not None)
    if erwartet is not None:
        assert ctx["hb_neu"] == pytest.approx(erwartet, abs=0.001)


@pytest.mark.parametrize("untergang_min, haelt", [
    (-40, True),    # Sonne schon vor dem Ausloesen unten: der Slot gehoert zur Nacht
    (2, False),     # Lauf von der Warteschlange ueber den Sonnenuntergang geschoben: noch Tag
])
def test_halten_zaehlt_nur_was_beim_ausloesen_schon_nacht_war(blueprint, tag, untergang_min, haelt):
    """
    Die Abrechnung laeuft genau bei Sonnenuntergang. Ein Halbstundenlauf, der vorher ausgeloest
    wurde und erst danach rechnet, darf den Slot nicht mehr der alten Nacht zuschlagen.
    """
    from conftest import fake_entity
    t = zeit(tag, 21, 30)
    tous = {fake_entity(f"wr_tou_{i}", "number"): Zustand(fake_entity(f"wr_tou_{i}", "number"), "65") for i in range(1, 7)}
    e = fake_entity("helper_halten_bezug", "input_number"); tous[e] = Zustand(e, "2.0")
    tous["sun.sun"] = Zustand("sun.sun", "below_horizon", {}, t + dt.timedelta(minutes=untergang_min))
    h = szenario(blueprint, t + dt.timedelta(minutes=3), soc=65.0, hausverbrauch_slot_kwh=0.6,
                 zustands_overrides=tous, trigger_id="update_json")
    ctx = _update_json_zweig(blueprint, h, t)
    assert ctx["hb_lage"] is haelt


@pytest.mark.parametrize("planung, erwartet", [
    (["sensor.fx_solcast_morgen_sensor", "sensor.fx_solcast_morgen_sensor_1"], True),   # zwei Dachflaechen
    ("sensor.fx_solcast_morgen_sensor", True),                                          # aeltere Instanz, ein String
    ("", False), ([], False),                                                           # Planung aus
])
def test_halten_im_update_json_zweig_kennt_jede_form_des_planungsfelds(blueprint, tag, planung, erwartet):
    from conftest import fake_entity
    tous = {fake_entity(f"wr_tou_{i}", "number"): Zustand(fake_entity(f"wr_tou_{i}", "number"), "65") for i in range(1, 7)}
    h = szenario(blueprint, zeit(tag, 3, 0), soc=65.0, zustands_overrides=tous, trigger_id="update_json",
                 input_overrides={"solcast_morgen_sensor": planung})
    assert _update_json_zweig(blueprint, h, zeit(tag, 3, 0))["hb_lage"] is erwartet


@pytest.mark.parametrize("stunde, soc, tou, erwartet", [
    (3, 65.0, 65, True),    # nachts, Ladestand an der Grenze, Grenze ueber dem Minimum
    (3, 66.0, 65, True),    # ein Punkt darueber zaehlt noch als Halten
    (3, 70.0, 65, False),   # Batterie entlaedt noch
    (3, 20.0, 20, False),   # allgemeines Minimum ist keine Planungsgrenze
    (12, 65.0, 65, False),  # tagsueber kein Halten
])
def test_halten_aktiv_nur_wenn_die_grenze_schlagend_ist(blueprint, tag, stunde, soc, tou, erwartet):
    from conftest import fake_entity
    tous = {fake_entity(f"wr_tou_{i}", "number"): Zustand(fake_entity(f"wr_tou_{i}", "number"), str(tou)) for i in range(1, 7)}
    ctx = szenario(blueprint, zeit(tag, stunde, 0), soc=soc, zustands_overrides=tous).auswerten(bis="halten_aktiv")
    assert ctx["halten_aktiv"] is erwartet


# Standort mit Schatten-BMS: 2 x 200 Ah x 51,2 V = 20,48 kWh. Das Minimum 20 %
# steht im Register als ceil(20 + Versatz); eine Planungsgrenze liegt mindestens
# eine 5-%-Stufe darueber. Bisher 1,0 kWh im Helfer, Slot 0,3 kWh.
@pytest.mark.parametrize("deye, schatten, tou, zurueck, neu, grund", [
    (12.0, 20.36, 12, None, None, "Minimum-Register ceil(20 - 8,36) = 12: kein Halten (bisher 0,36 % x 20,48 = 0,074 kWh Scheinbuchung)"),
    (12.0, 22.26, 12, None, None, "Versatz seit dem Schreiben auf -10,26 gewandert: 12 gegen ceil(9,74) = 10, 2 < 5 Punkte"),
    (16.0, 24.36, 16, None, None, "16 gegen 12: 4 Punkte, keine volle 5-%-Stufe"),
    (17.0, 25.36, 17, 1.024, 1.024, "17 gegen 12: 5 Punkte haelt, Deckel 5 % x 20,48 = 1,024 kWh unter 1,0 + 0,3"),
    (42.0, 50.36, 42, 6.144, 1.3, "Planungsgrenze 50 %: ceil(50 - 8,36) = 42, 30 Punkte ueber 12 -> Deckel 6,144 kWh, 1,0 + 0,3"),
])
def test_halten_mit_schatten_bms_in_der_skala_des_registers(blueprint, tag, deye, schatten, tou, zurueck, neu, grund):
    from conftest import fake_entity
    e = fake_entity("helper_halten_bezug", "input_number")
    zs = {**_tou(tou), e: Zustand(e, "1.0")}
    h = szenario(blueprint, zeit(tag, 3, 0), soc=deye, schatten_soc=schatten, hausverbrauch_slot_kwh=0.3,
                 zustands_overrides=zs, input_overrides={"batterie_kapazitaet_ah": 400}, trigger_id="update_json")
    ctx = _update_json_zweig(blueprint, h, zeit(tag, 3, 0))
    assert ctx["hb_lage"] is (zurueck is not None), grund
    kette = szenario(blueprint, zeit(tag, 3, 0), soc=deye, schatten_soc=schatten, zustands_overrides=zs,
                     input_overrides={"batterie_kapazitaet_ah": 400}).auswerten(bis="halten_aktiv")
    assert kette["halten_aktiv"] is ctx["hb_lage"], "Kette und Halbstundenlauf pruefen dasselbe"
    if zurueck is not None:
        assert ctx["hb_min_register"] == 12 and ctx["hb_zurueck_kwh"] == pytest.approx(zurueck, abs=0.001), grund
        assert ctx["hb_neu"] == pytest.approx(neu, abs=0.001), grund


def _slot_zeile(blueprint, h, ctx) -> dict:
    """Die Slot-Zeile, die der update_json-Lauf an die Aufzeichnung schickt."""
    block = next(s for s in blueprint["action"] if isinstance(s, dict) and "if" in s and "update_json" in str(s["if"]))
    schritt = next(st for st in block["then"] if "if" in st and "pv_optimizer_aufzeichnung" in str(st["if"])
                   and "'slot'" in str(st["then"]))
    nachricht = h._aufloesen(next(a for a in schritt["then"] if a.get("action") == "notify.send_message")["data"]["message"], ctx)
    return nachricht if isinstance(nachricht, dict) else json.loads(nachricht)


def test_slot_zeile_der_aufzeichnung(blueprint, tag):
    """Der Profil-Lauf schreibt Slot-Verbrauch und Halte-Lage, auch ohne zugewiesenen Helfer."""
    from conftest import fake_entity
    tous = {fake_entity(f"wr_tou_{i}", "number"): Zustand(fake_entity(f"wr_tou_{i}", "number"), "65") for i in range(1, 7)}
    h = szenario(blueprint, zeit(tag, 3, 0), soc=65.0, hausverbrauch_slot_kwh=0.6, zustands_overrides=tous,
                 input_overrides={"helper_halten_bezug": ""}, trigger_id="update_json")
    ctx = _update_json_zweig(blueprint, h, zeit(tag, 3, 0))
    zeile = _slot_zeile(blueprint, h, ctx)
    assert zeile["art"] == "slot" and zeile["halten"] is True and zeile["slot_kwh"] == pytest.approx(0.6)
    assert "notstrom_kwh" in zeile
    assert zeile["tou_ist"] == 65 and zeile["zurueckgehalten_kwh"] == pytest.approx(14.469, abs=0.001)
    assert zeile["halten_bezug_kwh"] is None and "entitaeten" not in zeile
    assert zeile["kennung"] == ctx["lauf_kennung"]
    assert ctx["hb_lage"] is True and ctx["hb_haelt"] is False


def test_slot_zeile_mit_schatten_bms_in_der_skala_der_kette(blueprint, tag):
    """
    Die Kette laeuft im Halbstundenlauf nicht, er rechnet den Versatz selbst nach. Wechselrichter
    42 %, Schatten-BMS 50,36 %: Versatz 42 - 50,36 = -8,36, das Register 42 % meint eine
    Untergrenze von 50,36 %. Zurueckgehalten ist, was ueber dem Minimum-Register ceil(20 - 8,36)
    = 12 % liegt: 30 % von 2 x 200 Ah x 51,2 V = 20,48 kWh = 6,144 kWh. Kette und Zeile gleich.
    """
    zs = _tou(42)
    h = szenario(blueprint, zeit(tag, 3, 0), soc=42.0, schatten_soc=50.36, zustands_overrides=zs,
                 input_overrides={"batterie_kapazitaet_ah": 400}, trigger_id="update_json")
    zeile = _slot_zeile(blueprint, h, _update_json_zweig(blueprint, h, zeit(tag, 3, 0)))
    assert zeile["soc_versatz"] == pytest.approx(-8.36) and zeile["tou_ist"] == pytest.approx(50.36)
    assert zeile["zurueckgehalten_kwh"] == pytest.approx(6.144, abs=0.001) and zeile["halten"] is True
    kette = szenario(blueprint, zeit(tag, 3, 0), soc=42.0, schatten_soc=50.36, zustands_overrides=zs,
                     input_overrides={"batterie_kapazitaet_ah": 400}).auswerten(bis="zurueckgehalten_kwh")
    assert kette["soc_versatz"] == pytest.approx(zeile["soc_versatz"])
    assert kette["tou_ist"] == pytest.approx(zeile["tou_ist"])
    assert kette["zurueckgehalten_kwh"] == pytest.approx(zeile["zurueckgehalten_kwh"], abs=0.001)


# --------------------------------------------------------------------------
# Aufzeichnung: Entscheidungszeile nur, wenn der Lauf etwas geschrieben hat
# --------------------------------------------------------------------------
@pytest.mark.parametrize("geaendert_vor_s, erwartet", [
    (-30, True),    # Ladestrom-Register 30 s nach Laufstart geaendert -> Entscheidung
    (600, False),   # zuletzt 10 min vor dem Lauf geaendert -> nichts passiert
])
def test_entscheidung_im_lauf_ueber_last_changed(blueprint, tag, geaendert_vor_s, erwartet):
    import datetime as _dt
    from conftest import fake_entity
    jetzt = zeit(tag, 10, 0)
    e = fake_entity("wr_max_charge_current", "number")
    h = szenario(blueprint, jetzt, zustands_overrides={e: Zustand(e, "36", {}, last_changed=jetzt - _dt.timedelta(seconds=geaendert_vor_s))})
    ctx = h.auswerten(bis="entscheidung_im_lauf")
    assert ctx["entscheidung_im_lauf"] is erwartet


def test_trend_zusatz_nur_wenn_der_realitaets_check_kuerzt(blueprint, tag):
    ctx = szenario(blueprint, zeit(tag, 10, 0)).auswerten(bis="trend_log_addon")
    if ctx["trend_aktiv"] and ctx["pv_abschlag"] < 1.0:
        assert ctx["trend_log_addon"].startswith("Realitäts-Check kürzt")
    else:
        assert ctx["trend_log_addon"] == ""


# --------------------------------------------------------------------------
# Live-Anschluss des Verbrauchsprofils
# --------------------------------------------------------------------------
@pytest.mark.parametrize("minute, slot_kwh, erwartet_slot0", [
    (20, 0.6, 0.57),    # 0.6 kWh in 20 min -> 0.9 kWh/Slot, gedeckelt auf 3 x 0.19 = 0.57
    (20, 0.2, 0.30),    # 0.2 kWh in 20 min -> 0.30 kWh/Slot, unter dem Deckel
    (10, 0.6, None),    # unter 15 Minuten: kein Anschluss, reines Profil
])
def test_verbrauchsprofil_live_anschluss(blueprint, tag, minute, slot_kwh, erwartet_slot0):
    ctx = szenario(blueprint, zeit(tag, 10, minute), hausverbrauch_slot_kwh=slot_kwh).auswerten()
    idx = 20
    rein = ctx["json_profil"]; live = ctx["json_profil_live"]
    if erwartet_slot0 is None:
        assert ctx["haus_live_kwh"] == -1 and live == rein
    else:
        assert live[idx] == pytest.approx(erwartet_slot0, abs=0.005)
        # Auslauf ueber vier Slots: Gewichte 1, 3/4, 1/2, 1/4, danach reines Profil
        for k, w in ((1, 0.75), (2, 0.5), (3, 0.25)):
            assert live[idx + k] == pytest.approx(rein[idx + k] * (1 - w) + erwartet_slot0 * w, abs=0.005)
        assert live[idx + 4] == rein[idx + 4] and live[idx - 1] == rein[idx - 1]
        assert ctx["verbrauch_tag_kwh"] == pytest.approx(sum(map(float, rein)), abs=0.001)


# --------------------------------------------------------------------------
# Voraussichtliche Zeiten: voll (Plan / voller Strom) und Untergrenze erreicht
# --------------------------------------------------------------------------
def test_untergrenze_um_aus_dem_profil(blueprint, tag):
    """21:00, Ladestand 60 %, Register 50 %: 10 % von 32.15 kWh = 3.215 kWh / 0.19 kWh je Slot = 16.9 Slots -> 05:27."""
    from conftest import fake_entity
    tous = {fake_entity(f"wr_tou_{i}", "number"): Zustand(fake_entity(f"wr_tou_{i}", "number"), "50") for i in range(1, 7)}
    ctx = szenario(blueprint, zeit(tag, 21, 0), soc=60.0, zustands_overrides=tous).auswerten(bis="untergrenze_text")
    assert ctx["untergrenze_um"] == "um 05:27 Uhr"
    assert ctx["untergrenze_text"] == "Untergrenze 50 % voraussichtlich um 05:27 Uhr erreicht."
    # Ladestand an der Grenze, dunkle Folgetage -> halten bei 50, nichts zu schreiben, Grenze ist jetzt erreicht
    tief = szenario(blueprint, zeit(tag, 21, 0), soc=50.0, prognose_tage_kwh=(2, 2, 2), zustands_overrides=tous).auswerten(bis="untergrenze_text")
    assert tief["untergrenze_wirksam"] == 50 and tief["untergrenze_um"] == "jetzt" and tief["untergrenze_text"] == ""
    # Register 50, Plan 40 liegt darunter und wird geschrieben: die Schaetzung gilt fuer die neue Grenze
    neu = szenario(blueprint, zeit(tag, 21, 0), soc=50.0, prognose_tage_kwh=(24, 5, 5), zustands_overrides=tous).auswerten(bis="untergrenze_text")
    assert neu["tou_schreiben"] is True and neu["f_soc"] == 40
    assert neu["untergrenze_wirksam"] == neu["f_soc"] and neu["untergrenze_um"].startswith("um 0")
    tag_ctx = szenario(blueprint, zeit(tag, 10, 0), soc=60.0, zustands_overrides=tous).auswerten(bis="untergrenze_text")
    assert tag_ctx["untergrenze_um"] == "" and tag_ctx["untergrenze_text"] == "", "tags keine Schaetzung"


def test_voll_um_liegt_im_ladefenster(blueprint, tag):
    """Plan-Vollzeit = Fensterende minus Vorlauf; bei vollem Strom frueher oder gleich, beide vor Sonnenuntergang."""
    import re as _re
    ctx = szenario(blueprint, zeit(tag, 10, 0), soc=85.0).auswerten(bis="fallb_voll_um")
    for k in ("plan_voll_um", "fallb_voll_um"):
        assert _re.fullmatch(r"um \d\d:\d\d Uhr", ctx[k]), ctx[k]
    plan = ctx["plan_voll_um"][3:8]; voll = ctx["fallb_voll_um"][3:8]
    assert "10:00" < voll <= plan <= "21:00", (voll, plan)


# --------------------------------------------------------------------------
# Wallbox / evcc: Autos laden zuerst, ihre Ladung gehoert nicht ins Profil
# --------------------------------------------------------------------------
def test_auto_bedarf_geht_vom_ueberschuss_der_ersten_slots_ab(blueprint, tag):
    from conftest import fake_entity
    e = fake_entity("ev_restbedarf_sensor", "sensor")
    ohne = szenario(blueprint, zeit(tag, 10, 0)).auswerten(bis="brutto_ueberschuss_rest")
    mit = szenario(blueprint, zeit(tag, 10, 0), zustands_overrides={e: Zustand(e, "5.0")}).auswerten(bis="brutto_ueberschuss_rest")
    assert ohne["ev_bedarf_kwh"] == 0 and mit["ev_bedarf_kwh"] == 5.0
    assert mit["brutto_ueberschuss_rest"] == pytest.approx(ohne["brutto_ueberschuss_rest"] - 5.0, abs=0.01)
    # Die fruehesten Slots tragen den Abzug, der letzte bleibt unveraendert.
    assert mit["rest_slots"][-1][0] == ohne["rest_slots"][-1][0]
    assert mit["rest_slots"][0][0] < ohne["rest_slots"][0][0]
    # Bedarf ueber dem ganzen Ueberschuss: nichts fuer die Batterie, kein negativer Slot, kein Nachladebedarf daraus.
    viel = szenario(blueprint, zeit(tag, 10, 0), zustands_overrides={e: Zustand(e, "99")}).auswerten(bis="brutto_ueberschuss_rest")
    assert viel["brutto_ueberschuss_rest"] == 0 and viel["rest_slots"] == [] and viel["defizit_kwh"] == ohne["defizit_kwh"]
    # Ohne zugewiesenes Feld: kein Abzug.
    leer = szenario(blueprint, zeit(tag, 10, 0), input_overrides={"ev_restbedarf_sensor": []}).auswerten(bis="brutto_ueberschuss_rest")
    assert leer["ev_bedarf_kwh"] == 0 and leer["brutto_ueberschuss_rest"] == ohne["brutto_ueberschuss_rest"]
    # Zwei Ladepunkte, beide angesteckt: die Werte werden addiert, ein fehlender Sensor zaehlt 0.
    e2 = "sensor.ladepunkt_2_rest"
    v1, v2, v3 = "binary_sensor.ladepunkt_1_verbunden", "binary_sensor.ladepunkt_2_verbunden", "binary_sensor.ladepunkt_3_verbunden"
    an = {k: Zustand(k, "on") for k in (v1, v2, v3)}
    zwei = szenario(blueprint, zeit(tag, 10, 0),
                    input_overrides={"ev_restbedarf_sensor": [e, e2, "sensor.gibt_es_nicht"], "ev_verbunden_sensor": [v1, v2, v3]},
                    zustands_overrides={e: Zustand(e, "5.0"), e2: Zustand(e2, "2.5"), **an}).auswerten(bis="ev_bedarf_kwh")
    assert zwei["ev_bedarf_kwh"] == 7.5
    # Es zaehlt nur ein Ladepunkt mit beiden Sensoren und angestecktem Auto;
    # ohne Partner an dieser Stelle der Liste zaehlt nichts.
    basis = {e: Zustand(e, "5.0"), e2: Zustand(e2, "2.5")}
    for verbunden, zustaende, erwartet in [
        ([v1, v2], {v1: "on", v2: "off"}, 5.0),
        ([v1, v2], {v1: "off", v2: "off"}, 0.0),
        ([v1, v2], {v1: "unavailable", v2: "on"}, 2.5),
        ([v1], {v1: "on"}, 5.0),
        ([], {}, 0.0),
    ]:
        r = szenario(blueprint, zeit(tag, 10, 0),
                     input_overrides={"ev_restbedarf_sensor": [e, e2], "ev_verbunden_sensor": verbunden},
                     zustands_overrides={**basis, **{k: Zustand(k, z) for k, z in zustaende.items()}}).auswerten(bis="ev_bedarf_kwh")
        assert r["ev_bedarf_kwh"] == erwartet, (verbunden, zustaende)


def test_wallbox_ladung_bleibt_aus_profil_und_live_anschluss(blueprint, tag):
    from conftest import fake_entity
    wb = fake_entity("wallbox_kwh_sensor", "sensor")
    frisch = _zurueckgesetzt(zeit(tag, 14, 0))   # vom vorigen Halbstundenlauf zurueckgesetzt
    h = szenario(blueprint, zeit(tag, 14, 0), hausverbrauch_slot_kwh=0.9, zustands_overrides={wb: Zustand(wb, "0.6", frisch)}, trigger_id="update_json")
    ctx = _update_json_zweig(blueprint, h, zeit(tag, 14, 0))
    assert ctx["wallbox_slot_kwh"] == 0.6 and ctx["last_half_hour_kwh"] == pytest.approx(0.3) and ctx["haus_zaehler_frisch"] is True
    # Zeitversatz der Zaehler: nie negativ.
    h2 = szenario(blueprint, zeit(tag, 14, 0), hausverbrauch_slot_kwh=0.2, zustands_overrides={wb: Zustand(wb, "0.5", frisch)}, trigger_id="update_json")
    assert _update_json_zweig(blueprint, h2, zeit(tag, 14, 0))["last_half_hour_kwh"] == 0
    # Live-Anschluss: 0.9 kWh nach 20 Minuten, davon 0.6 Wallbox -> 0.3 / (20/30) = 0.45 kWh je Slot.
    live = szenario(blueprint, zeit(tag, 14, 20), hausverbrauch_slot_kwh=0.9, zustands_overrides={wb: Zustand(wb, "0.6", frisch)}).auswerten(bis="haus_live_kwh")
    assert live["haus_live_kwh"] == pytest.approx(0.45, abs=0.005)
    # Ohne Feld: der volle Zaehler.
    h3 = szenario(blueprint, zeit(tag, 14, 0), hausverbrauch_slot_kwh=0.9, input_overrides={"wallbox_kwh_sensor": []}, trigger_id="update_json")
    assert _update_json_zweig(blueprint, h3, zeit(tag, 14, 0))["last_half_hour_kwh"] == pytest.approx(0.9)
    # Zwei Wallboxen: Summe, und beide Zaehler werden genullt.
    wb2 = "sensor.wallbox_2_halbstuendlich"
    h4 = szenario(blueprint, zeit(tag, 14, 0), hausverbrauch_slot_kwh=0.9, input_overrides={"wallbox_kwh_sensor": [wb, wb2]},
                  zustands_overrides={wb: Zustand(wb, "0.2", frisch), wb2: Zustand(wb2, "0.3", frisch)}, trigger_id="update_json")
    ctx4 = _update_json_zweig(blueprint, h4, zeit(tag, 14, 0))
    assert ctx4["wallbox_slot_kwh"] == pytest.approx(0.5) and ctx4["last_half_hour_kwh"] == pytest.approx(0.4) and ctx4["wallbox_liste"] == [wb, wb2]


def _genullte_zaehler(blueprint, h, ctx):
    """Die Zaehler, die der update_json-Lauf per utility_meter.reset nullt (nur Zweige, deren Bedingung gilt)."""
    block = next(s for s in blueprint["action"] if isinstance(s, dict) and "if" in s and "update_json" in str(s["if"]))
    def wahr(bedingungen):
        return all(h._aufloesen(b["value_template"], ctx) for b in bedingungen if b.get("condition") == "template")
    def gehe(schritte):
        for st in schritte:
            if st.get("action") == "utility_meter.reset":
                ziel = h._aufloesen(st["target"]["entity_id"], ctx)
                yield from (ziel if isinstance(ziel, list) else [ziel])
            elif "if" in st and wahr(st["if"]):
                yield from gehe(st["then"])
    return list(gehe(block["then"]))


def test_parallele_wechselrichter_erzeugung_wird_addiert(blueprint, tag):
    """
    Zwei Wechselrichter parallel an einem Akku, die Prognose deckt beide: Der Realitaets-Check
    vergleicht die Summe beider Tageszaehler. Rechts 60 %, Links 40 % von 85 % der Prognose
    ergeben 0,85; Rechts allein ergaebe 0,6 x 0,85 = 0,51.
    """
    r, l = "sensor.wr_rechts_erzeugung_heute", "sensor.wr_links_erzeugung_heute"
    blend = szenario(blueprint, zeit(tag, 14, 0), forecast=prognose_gleichmaessig(tag, KW)).auswerten(bis="trend_dict")["trend_dict"]["blend_bisher"]
    zs = {r: Zustand(r, str(round(0.6 * 0.85 * blend, 4))), l: Zustand(l, str(round(0.4 * 0.85 * blend, 4)))}
    beide = szenario(blueprint, zeit(tag, 14, 0), forecast=prognose_gleichmaessig(tag, KW), zustands_overrides=zs,
                     input_overrides={"pv_erzeugung_heute_sensor": [r, l]}).auswerten(bis="trend_faktor")
    assert beide["trend_real_bisher"] == pytest.approx(0.85 * blend, abs=0.001)
    assert beide["trend_faktor"] == pytest.approx(0.85, abs=0.002)
    allein = szenario(blueprint, zeit(tag, 14, 0), forecast=prognose_gleichmaessig(tag, KW), zustands_overrides=zs,
                      input_overrides={"pv_erzeugung_heute_sensor": r}).auswerten(bis="trend_faktor")
    assert allein["trend_faktor"] == pytest.approx(0.51, abs=0.002)


def test_parallele_wechselrichter_hausverbrauch_wird_addiert_und_genullt(blueprint, tag):
    """
    Je Wechselrichter ein Halbstundenzaehler: Das Profil lernt die Summe, beide Zaehler
    werden genullt. Ein einzelner Zaehler als Text (aeltere Instanz) bleibt ein Eintrag.
    """
    r, l = "sensor.haus_rechts_halbstuendlich", "sensor.haus_links_halbstuendlich"
    frisch = _zurueckgesetzt(zeit(tag, 14, 0))
    zs = {r: Zustand(r, "0.5", frisch), l: Zustand(l, "0.3", frisch)}
    ov = {"hausverbrauch_utility_sensor": [r, l], "wallbox_kwh_sensor": []}
    h = szenario(blueprint, zeit(tag, 14, 0), input_overrides=ov, zustands_overrides=zs, trigger_id="update_json")
    ctx = _update_json_zweig(blueprint, h, zeit(tag, 14, 0))
    assert ctx["hausverbrauch_liste"] == [r, l] and ctx["last_half_hour_kwh"] == pytest.approx(0.8)
    assert ctx["haus_zaehler_frisch"] is True and _profil(ctx)[27] == pytest.approx(0.19 * 6 / 7 + 0.8 / 7, abs=0.005)
    assert _genullte_zaehler(blueprint, h, ctx) == [r, l]
    # Live-Anschluss nach 20 Minuten: 0,8 / (20/30) = 1,2 kWh, unter dem Deckel 3 x 0,5.
    live = szenario(blueprint, zeit(tag, 14, 20), profil_kwh=0.5, input_overrides=ov, zustands_overrides=zs).auswerten(bis="haus_live_kwh")
    assert live["haus_live_kwh"] == pytest.approx(1.2, abs=0.005)
    # Liefert ein Zaehler nichts, gibt es keine Hochrechnung statt einer zu kleinen.
    halb = {r: Zustand(r, "0.5"), l: Zustand(l, "unavailable")}
    ohne = szenario(blueprint, zeit(tag, 14, 20), profil_kwh=0.5, input_overrides=ov, zustands_overrides=halb).auswerten(bis="haus_live_kwh")
    assert ohne["haus_live_kwh"] == -1
    # Aeltere Instanz: ein Text statt einer Liste.
    alt = szenario(blueprint, zeit(tag, 14, 0), input_overrides={"hausverbrauch_utility_sensor": r, "wallbox_kwh_sensor": []},
                   zustands_overrides=zs, trigger_id="update_json")
    ctx_alt = _update_json_zweig(blueprint, alt, zeit(tag, 14, 0))
    assert ctx_alt["last_half_hour_kwh"] == pytest.approx(0.5) and _genullte_zaehler(blueprint, alt, ctx_alt) == [r]


@pytest.mark.parametrize("feld, bezeichnung", [
    ("pv_erzeugung_heute_sensor", "PV-Erzeugung heute (kWh)"),
    ("hausverbrauch_utility_sensor", "Hausverbrauch halbstündlich (kWh)"),
])
@pytest.mark.parametrize("leer", ["", []])
def test_leere_mehrfachauswahl_ist_ein_fehlendes_pflichtfeld(blueprint, tag, feld, bezeichnung, leer):
    """Eine leere Liste gilt wie ein leeres Textfeld als fehlend; zwei Eintraege und ein Text gelten als belegt."""
    assert szenario(blueprint, zeit(tag, 10, 5), input_overrides={feld: leer}).auswerten(bis="pflicht_liste")["pflicht_liste"] == [bezeichnung]
    for belegt in (["sensor.a", "sensor.b"], "sensor.a"):
        assert szenario(blueprint, zeit(tag, 10, 5), input_overrides={feld: belegt}).auswerten(bis="pflicht_liste")["pflicht_liste"] == []


# --------------------------------------------------------------------------
# Halbstundenzaehler: gelernt wird nur ein Stand, den der vorige Lauf zurueckgesetzt hat
# --------------------------------------------------------------------------
def _halbstundenlauf(blueprint, tag, um=(14, 0), overrides=None, **kw):
    t = zeit(tag, *um)
    h = szenario(blueprint, t, zustands_overrides=overrides or {}, trigger_id="update_json", **kw)
    return h, _update_json_zweig(blueprint, h, t)


def _zaehler(name):
    from conftest import fake_entity
    return fake_entity(name, "sensor")


def _profil(ctx):
    return ctx["new_array"] if isinstance(ctx["new_array"], list) else json.loads(ctx["new_array"])


@pytest.mark.parametrize("fall, minuten, frisch, slot_27", [
    ("vom vorigen Lauf zurueckgesetzt", 30, True, 0.29),         # 0,19 x 6/7 + 0,9 / 7 = 0,291
    ("voriger Lauf 11 Min verspaetet", 19, True, 0.29),
    ("voriger Lauf ausgefallen, 45 Min", 45, False, 0.19),
    ("zwei Tage nicht zurueckgesetzt", 2 * 1440, False, 0.19),
    ("nie zurueckgesetzt", None, False, 0.19),
])
def test_profil_lernt_nur_einen_frisch_zurueckgesetzten_zaehler(blueprint, tag, fall, minuten, frisch, slot_27):
    """Zaehler 0,9 kWh, Profil 0,19 kWh je Halbstunde, Lauf 14:00 (Index 27)."""
    z = _zaehler("hausverbrauch_utility_sensor")
    attr = _zurueckgesetzt(zeit(tag, 14, 0), minuten) if minuten is not None else {}
    _, ctx = _halbstundenlauf(blueprint, tag, overrides={z: Zustand(z, "0.9", attr)})
    assert ctx["haus_zaehler_frisch"] is frisch and ctx["haus_alt"] is (not frisch), fall
    profil = _profil(ctx)
    assert profil[27] == pytest.approx(slot_27) and profil[26] == pytest.approx(0.19), fall


def test_profil_wallbox_und_ausgefallene_zaehler(blueprint, tag):
    z, wb = _zaehler("hausverbrauch_utility_sensor"), _zaehler("wallbox_kwh_sensor")
    frisch, alt = _zurueckgesetzt(zeit(tag, 14, 0)), _zurueckgesetzt(zeit(tag, 14, 0), 3 * 1440)
    # Alter Wallbox-Stand neben frischem Hauszaehler: der Abzug waere falsch, die Halbstunde zaehlt nicht.
    _, ctx = _halbstundenlauf(blueprint, tag, overrides={z: Zustand(z, "0.9", frisch), wb: Zustand(wb, "40.0", alt)})
    assert ctx["haus_zaehler_frisch"] is False and _profil(ctx)[27] == pytest.approx(0.19)
    # Wallbox ohne Wert: zaehlt 0 und haelt das Lernen nicht auf (wie vorher).
    _, ctx = _halbstundenlauf(blueprint, tag, overrides={z: Zustand(z, "0.9", frisch), wb: Zustand(wb, "unavailable")})
    assert ctx["haus_zaehler_frisch"] is True and ctx["wallbox_slot_kwh"] == 0 and _profil(ctx)[27] == pytest.approx(0.29)
    # Hauszaehler ohne Wert: nichts gelernt (frueher eine 0) und keine Meldung je Halbstunde.
    _, ctx = _halbstundenlauf(blueprint, tag, overrides={z: Zustand(z, "unavailable")})
    assert ctx["haus_lesbar"] is False and ctx["haus_alt"] is False and _profil(ctx)[27] == pytest.approx(0.19)


def test_kaltstart_um_mitternacht_mit_altem_zaehler(blueprint, tag):
    """
    Leerer Profil-Helfer, erster Lauf um Mitternacht, Zaehler seit Tagen nicht zurueckgesetzt (200 kWh):
    Startwert ist der geklemmte Messwert 0,6 kWh in allen Slots. Vorher lernte Slot 47 obendrein
    200 / 7 = 28,6 kWh dazu und klang erst nach Wochen ab.
    """
    from conftest import fake_entity
    z, helfer = _zaehler("hausverbrauch_utility_sensor"), fake_entity("hausverbrauch_json_text", "input_text")
    alt = _zurueckgesetzt(zeit(tag, 0, 0), 4 * 1440)
    _, ctx = _halbstundenlauf(blueprint, tag, um=(0, 0), overrides={z: Zustand(z, "200.0", alt), helfer: Zustand(helfer, "")})
    assert ctx["ist_mitternachtslauf"] is True and ctx["json_gueltig"] is False and ctx["h_index"] == 47
    assert _profil(ctx) == [0.6] * 48


def test_haltesumme_und_slot_zeile_ohne_alten_zaehlerstand(blueprint, tag):
    """Halten mit 2,0 kWh bisher; der alte Zaehlerstand (12 kWh) kommt weder in die Summe noch in die Aufzeichnung."""
    from conftest import fake_entity
    z, n = _zaehler("hausverbrauch_utility_sensor"), _zaehler("notstrom_utility_sensor")
    hb = fake_entity("helper_halten_bezug", "input_number")
    alt = _zurueckgesetzt(zeit(tag, 3, 0), 600)
    ov = {**_tou(65), hb: Zustand(hb, "2.0"), z: Zustand(z, "12.0", alt), n: Zustand(n, "1.5", alt)}
    h, ctx = _halbstundenlauf(blueprint, tag, um=(3, 0), overrides=ov, soc=65.0)
    assert ctx["hb_haelt"] is True and ctx["hb_neu"] == pytest.approx(2.0)
    zeile = _slot_zeile(blueprint, h, ctx)
    assert zeile["slot_kwh"] is None and zeile["notstrom_kwh"] is None and zeile["halten"] is True


def test_notstromprofil_lernt_nur_frisch(blueprint, tag):
    from conftest import fake_entity
    n, helfer = _zaehler("notstrom_utility_sensor"), fake_entity("notstrom_json_text", "input_text")
    # Leerer Helfer, Zaehler seit vier Tagen nicht zurueckgesetzt: kein Startwert aus 0,62 kWh (= 620 Wh je Slot).
    _, ctx = _halbstundenlauf(blueprint, tag, overrides={n: Zustand(n, "0.62", _zurueckgesetzt(zeit(tag, 14, 0), 4 * 1440))})
    assert ctx["np_kwh"] == pytest.approx(0.62) and ctx["np_zaehler_frisch"] is False and ctx["np_alt_stand"] is True
    assert "np_neu" not in ctx
    # Die naechste Halbstunde ist frisch und lernt.
    _, ctx2 = _halbstundenlauf(blueprint, tag, um=(14, 30), overrides={n: Zustand(n, "0.04", _zurueckgesetzt(zeit(tag, 14, 30)))})
    neu = ctx2["np_neu"] if isinstance(ctx2["np_neu"], list) else json.loads(ctx2["np_neu"])
    assert neu == [40] * 48
    # Zaehler ohne Wert: nichts zurueckgesetzt, nichts gelernt, keine Meldung.
    _, ctx3 = _halbstundenlauf(blueprint, tag, overrides={n: Zustand(n, "unavailable")})
    assert ctx3["np_kwh"] is None and ctx3["np_alt_stand"] is False and "np_neu" not in ctx3
    # Mehrere Zaehler: Summe; einer ohne Wert macht die Summe ungueltig.
    n2 = "sensor.notstrom_links"
    frisch = _zurueckgesetzt(zeit(tag, 14, 0))
    _, ctx4 = _halbstundenlauf(blueprint, tag, overrides={n: Zustand(n, "0.03", frisch), n2: Zustand(n2, "0.02", frisch)},
                               input_overrides={"notstrom_utility_sensor": [n, n2]})
    assert ctx4["np_kwh"] == pytest.approx(0.05) and ctx4["np_zaehler_frisch"] is True


def test_meldung_beim_verwerfen(blueprint, tag):
    z, wb, n = _zaehler("hausverbrauch_utility_sensor"), _zaehler("wallbox_kwh_sensor"), _zaehler("notstrom_utility_sensor")
    t = zeit(tag, 14, 0)
    ov = {z: Zustand(z, "200.319", _zurueckgesetzt(t, 4 * 1440 + 14 * 60)), wb: Zustand(wb, "11.697", _zurueckgesetzt(t, 600)),
          n: Zustand(n, "0.623")}
    h, ctx = _halbstundenlauf(blueprint, tag, overrides=ov)
    block = next(s_ for s_ in blueprint["action"] if isinstance(s_, dict) and "if" in s_ and "update_json" in str(s_["if"]))
    schritt = next(st for st in block["then"] if "if" in st and "np_alt_stand" in str(st["if"]))
    assert h._aufloesen(schritt["if"][0]["value_template"], ctx) is True
    meldung = h.render(next(a for a in schritt["then"] if a.get("action") == "logbook.log")["data"]["message"], ctx)
    assert meldung == (f"{ctx['log_kopf']} Verbrauchs- und Notstromprofil: Halbstunde ab 13:30 Uhr nicht gelernt, Zähler zurückgesetzt. "
                       "Zählerstand verworfen, da letzte Rücksetzung länger als 40 Min her "
                       "(Hausverbrauch 200.32 kWh, zuletzt zurückgesetzt vor 5 Tagen; Wallbox 11.70 kWh, zuletzt zurückgesetzt vor 10 Std; "
                       "Notstromlast 0.62 kWh, nie zurückgesetzt).")
    # Nur der Notstromzaehler alt: der Hausverbrauch wurde gelernt und steht nicht in der Meldung.
    ov2 = {z: Zustand(z, "0.9", _zurueckgesetzt(t)), n: Zustand(n, "0.623", _zurueckgesetzt(t, 90))}
    h2, ctx2 = _halbstundenlauf(blueprint, tag, overrides=ov2)
    meldung2 = h2.render(next(a for a in schritt["then"] if a.get("action") == "logbook.log")["data"]["message"], ctx2)
    assert meldung2.endswith("Notstromprofil: Halbstunde ab 13:30 Uhr nicht gelernt, Zähler zurückgesetzt. "
                             "Zählerstand verworfen, da letzte Rücksetzung länger als 40 Min her (Notstromlast 0.62 kWh, zuletzt zurückgesetzt vor 90 Min).")
    # Nur die Wallbox alt: die Meldung nennt deren Alter, nicht das des frischen Hauszaehlers.
    ov3 = {z: Zustand(z, "0.9", _zurueckgesetzt(t)), wb: Zustand(wb, "11.697", _zurueckgesetzt(t, 600))}
    h3, ctx3 = _halbstundenlauf(blueprint, tag, overrides=ov3)
    meldung3 = h3.render(next(a for a in schritt["then"] if a.get("action") == "logbook.log")["data"]["message"], ctx3)
    assert meldung3.endswith("Verbrauchsprofil: Halbstunde ab 13:30 Uhr nicht gelernt, Zähler zurückgesetzt. "
                             "Zählerstand verworfen, da letzte Rücksetzung länger als 40 Min her (Wallbox 11.70 kWh, zuletzt zurückgesetzt vor 10 Std).")
    assert _slot_zeile(blueprint, h3, ctx3)["wallbox_kwh"] is None


@pytest.mark.parametrize("wert, fehlt", [([], True), ("", True), (["sensor.solcast_ost"], False), (["sensor.solcast_ost", "sensor.solcast_nord"], False)])
def test_solcast_heute_ist_pflichtfeld(blueprint, tag, wert, fehlt):
    """Ohne Prognose fuer heute stoppt der Lauf mit Meldung, statt still mit null PV zu planen."""
    fehlend = szenario(blueprint, zeit(tag, 10, 0), input_overrides={"solcast_heute_sensor": wert}).auswerten(bis="pflicht_liste")["pflicht_liste"]
    assert ("Solcast: Prognose heute (mit Array)" in fehlend) is fehlt and len(fehlend) == (1 if fehlt else 0)


# --------------------------------------------------------------------------
# Zweitmeinung des evcc-Optimizers: Anfrage und Lesen der Antwort
# --------------------------------------------------------------------------
def _optimizer_zweig(blueprint, h, antwort=None):
    """Loest die Variablen des Optimizer-Laufs auf; die Antwort des rest_command wird vorgegeben."""
    ctx = h.auswerten()
    ctx["trigger"] = {"id": "optimizer_vergleich", "now": h.jetzt}
    block = next(st for st in blueprint["action"] if isinstance(st, dict) and "if" in st and "optimizer_vergleich" in str(st["if"]))
    innen = block["then"][0]["then"]
    for st in innen:
        if "variables" in st:
            for k, v in st["variables"].items():
                ctx[k] = h._aufloesen(v, ctx)
        elif st.get("response_variable") == "opt_antwort" and antwort is not None:
            ctx["opt_antwort"] = antwort
    zeile = next(st for st in innen if st.get("action") == "notify.send_message")
    return ctx, json.loads(h.render(zeile["data"]["message"], ctx))


def test_optimizer_anfrage_aus_dem_lauf(blueprint, tag):
    h = szenario(blueprint, zeit(tag, 21, 0), soc=60.0, input_overrides={"optimizer_url": "http://localhost:7050"})
    ctx, _ = _optimizer_zweig(blueprint, h, antwort={"status": 200, "content": {}})
    a = ctx["opt_anfrage"]; a = a if isinstance(a, dict) else json.loads(a)
    ts, bat = a["time_series"], a["batteries"][0]
    assert len(ts["ft"]) == len(ts["gt"]) == len(ts["dt"]) == 48 and set(ts["dt"]) == {1800}
    assert bat["s_capacity"] == pytest.approx(ctx["batterie_kapazitaet"] * 1000)
    assert bat["s_initial"] == pytest.approx(0.6 * bat["s_capacity"])
    assert bat["s_min"] == pytest.approx(ctx["default_tou_soc"] / 100 * bat["s_capacity"])
    assert set(ts["gt"]) == {190.0}                      # Profil 0.19 kWh je Slot in Wh
    assert all(f == 0 for f in ts["ft"][:6])             # 21:00 - 00:00 keine PV
    # Morgen: die vertraute Tagessumme der Entlade-Planung (P10/P50-Mischung), nicht das rohe P50 des Sensors
    morgen = next(t["pv"] for t in ctx["prognose_tage"] if t["name"] == "morgen")
    assert sum(ts["ft"]) / 1000 == pytest.approx(morgen, rel=0.02)
    assert morgen <= float(h.states.tabelle[h.inputs["solcast_morgen_sensor"][0]].state)   # synthetisch P10 = P50
    # Heute: dieselbe Slot-Mischung wie slot_daten (P10/P50 mit Realitaets-Check)
    tag_ctx = szenario(blueprint, zeit(tag, 10, 0), soc=60.0, input_overrides={"optimizer_url": "http://localhost:7050"})
    tctx, _ = _optimizer_zweig(blueprint, tag_ctx, antwort={"status": 200, "content": {}})
    ta = tctx["opt_anfrage"]; ta = ta if isinstance(ta, dict) else json.loads(ta)
    anteil = tctx["blend_p50_anteil"]; ab = tctx["pv_abschlag"]
    fc = {s_["period_start"] if isinstance(s_["period_start"], str) else s_["period_start"].isoformat(): s_
          for s_ in tag_ctx.states.tabelle[tag_ctx.inputs["solcast_heute_sensor"][0]].attributes["detailedForecast"]}
    start = tag_ctx.jetzt.replace(minute=0, second=0, microsecond=0)
    slot = fc[(start + dt.timedelta(minutes=30)).isoformat()]
    erwartet = (slot["pv_estimate"] * anteil + slot["pv_estimate10"] * (1 - anteil)) * 0.5 * ab * 1000
    assert ta["time_series"]["ft"][1] == pytest.approx(erwartet, abs=1)
    assert ts["p_N"][0] == pytest.approx(0.0003) and ts["p_E"][0] == pytest.approx(0.00008)
    assert a["strategy"]["charging_strategy"] == "attenuate_feedin_peaks"


def test_optimizer_antwort_wird_in_zeiten_uebersetzt(blueprint, tag):
    h = szenario(blueprint, zeit(tag, 21, 0), soc=60.0, input_overrides={"optimizer_url": "http://localhost:7050"})
    kap = h.auswerten(bis="batterie_kapazitaet")["batterie_kapazitaet"] * 1000
    # Laden ab Slot 22 (08:00), Ladestand 100 % erstmals am Ende von Slot 26 -> voll um 10:30; Nacht-Minimum 45 %
    soc = [kap * 0.6] * 4 + [kap * 0.45] * 18 + [kap * 0.7] * 4 + [kap] * 22
    laden = [0.0] * 22 + [800.0] * 8 + [0.0] * 18
    antwort = {"status": 200, "content": {"status": "Optimal", "batteries": [{"state_of_charge": soc, "charging_power": laden}]}}
    ctx, zeile = _optimizer_zweig(blueprint, h, antwort=antwort)
    o = ctx["opt_auswertung"]; o = o if isinstance(o, dict) else json.loads(o)
    assert o["status"] == "Optimal" and o["laedt_ab"] == "08:00" and o["voll_um"] == "10:30" and o["nacht_min_soc"] == 45.0
    assert len(o["soc_verlauf"]) == 48 and o["soc_verlauf"][0] == 60.0
    assert zeile["art"] == "optimizer" and zeile["kennung"] == ctx["lauf_kennung"]
    assert zeile["blueprint"]["f_soc"] == ctx["f_soc"] and zeile["blueprint"]["aktueller_soc"] == 60.0
    assert zeile["anfrage"]["strategie"] == "attenuate_feedin_peaks" and zeile["anfrage"]["verbrauch_kwh"] == pytest.approx(0.19 * 48, abs=0.01)
    assert o["nacht_abfall"] == 15.0
    # Keine Antwort (rest_command fehlgeschlagen): Zeile kommt trotzdem, mit leerem Fahrplan
    ctx2, zeile2 = _optimizer_zweig(blueprint, h, antwort=None)
    assert zeile2["optimizer"]["status"] == "keine Antwort" and zeile2["optimizer"]["voll_um"] is None


def test_optimizer_nachttief_am_horizontrand_gilt_nicht(blueprint, tag):
    """
    Der Horizont endet nach 24 Stunden. Dahinter ist nichts zu gewinnen, also
    parkt der Optimizer die Batterie dort auf 100 % - der Tiefpunkt dieser Nacht
    beschreibt den Rand, nicht seine Planung, und wird nicht berichtet.
    """
    h = szenario(blueprint, zeit(tag, 21, 0), soc=95.0, input_overrides={"optimizer_url": "http://localhost:7050"})
    kap = h.auswerten(bis="batterie_kapazitaet")["batterie_kapazitaet"] * 1000
    # Nacht ab Slot 0: 99.5 % bis 96 % = 3.5 Punkte, unter den geforderten 5
    soc = [kap * 0.995] * 11 + [kap * 0.96] * 11 + [kap] * 26
    laden = [0.0] * 22 + [800.0] * 8 + [0.0] * 18
    antwort = {"status": 200, "content": {"status": "Optimal", "batteries": [{"state_of_charge": soc, "charging_power": laden}]}}
    ctx, _ = _optimizer_zweig(blueprint, h, antwort=antwort)
    o = ctx["opt_auswertung"]; o = o if isinstance(o, dict) else json.loads(o)
    assert o["nacht_min_soc"] is None, "Tiefpunkt am Horizontrand darf nicht als Planung gelten"
    assert o["nacht_abfall"] == 3.5, "der gemessene Abfall benennt den Grund"
    # Derselbe Verlauf mit echtem Entladen (99.5 -> 90 = 9.5 Punkte) wird berichtet
    soc2 = [kap * 0.995] * 11 + [kap * 0.90] * 11 + [kap] * 26
    antwort2 = {"status": 200, "content": {"status": "Optimal", "batteries": [{"state_of_charge": soc2, "charging_power": laden}]}}
    ctx2, _ = _optimizer_zweig(blueprint, h, antwort=antwort2)
    o2 = ctx2["opt_auswertung"]; o2 = o2 if isinstance(o2, dict) else json.loads(o2)
    assert o2["nacht_min_soc"] == 90.0 and o2["nacht_abfall"] == 9.5


def test_notstromprofil_lernt_in_wattstunden(blueprint, tag):
    """Zaehler 0,075 kWh in der Halbstunde bis 14:00 (Index 27): leerer Helfer -> 75 Wh in allen Slots; Profil 60 Wh -> 60 x 6/7 + 75 / 7 = 62."""
    from conftest import fake_entity
    z = fake_entity("notstrom_utility_sensor", "sensor"); helfer = fake_entity("notstrom_json_text", "input_text")
    frisch = _zurueckgesetzt(zeit(tag, 14, 0))
    h = szenario(blueprint, zeit(tag, 14, 0), zustands_overrides={z: Zustand(z, "0.075", frisch)}, trigger_id="update_json")
    ctx = _update_json_zweig(blueprint, h, zeit(tag, 14, 0))
    assert ctx["np_kwh"] == pytest.approx(0.075)
    neu = ctx["np_neu"] if isinstance(ctx["np_neu"], list) else json.loads(ctx["np_neu"])
    assert neu == [75] * 48
    h2 = szenario(blueprint, zeit(tag, 14, 0), zustands_overrides={z: Zustand(z, "0.075", frisch), helfer: Zustand(helfer, json.dumps([60] * 48))}, trigger_id="update_json")
    ctx2 = _update_json_zweig(blueprint, h2, zeit(tag, 14, 0))
    neu2 = ctx2["np_neu"] if isinstance(ctx2["np_neu"], list) else json.loads(ctx2["np_neu"])
    assert neu2[27] == 62 and neu2[26] == 60
    # Ganzes Haus am Notstromausgang, 1,5 kWh je Halbstunde: 48 x "1500," = 240 Zeichen passen
    assert len(json.dumps([1500] * 48, separators=(",", ":"))) <= 255
    # Ohne Zaehler: kein Wert, kein Schreiben
    h3 = szenario(blueprint, zeit(tag, 14, 0), input_overrides={"notstrom_utility_sensor": ""}, trigger_id="update_json")
    ctx3 = _update_json_zweig(blueprint, h3, zeit(tag, 14, 0))
    assert ctx3["np_kwh"] is None and "np_neu" not in ctx3


# --------------------------------------------------------------------------
# Notstromreserve: Untergrenze nie unter Abschalt-Ladestand plus Defizit am Notstromausgang
# --------------------------------------------------------------------------
def _notstrom_zustaende(profil_wh, shutdown=None):
    from conftest import fake_entity
    helfer = fake_entity("notstrom_json_text", "input_text")
    zs = {helfer: Zustand(helfer, json.dumps(profil_wh))}
    if shutdown is not None:
        e = fake_entity("wr_shutdown_soc", "number")
        zs[e] = Zustand(e, str(shutdown))
    return zs


def test_notstromreserve_hebt_die_untergrenze(blueprint, tag):
    """
    21:00, gleichmaessige Prognose 2 kW 08:00-18:00 (P10 0,7), morgen/Tag 3/Tag 4 je 40 kWh: Die Planung
    fuellt die Batterie morgen ueber 100 % (B* 33 kWh = 102,6 %), Ziel- und Einspeise-Kandidat sind negativ,
    Untergrenze ohne Reserve = Minimum 20 %. Notstromlast 200 Wh je Halbstunde: 22 Nacht-Slots bis 08:00
    x (0,2 + 0,045) / 0,95 = 5,674 kWh, dann PV10 2,0 kWh x 0,92 > Last -> Defizit endet 08:00.
    Reserve = 10 % + 5,674 / 32,15 = 27,6 % -> aufgerundet 30 %; mit Abschalt-Ladestand 5 %: 22,6 % -> 25 %.
    """
    fc = prognose_gleichmaessig(tag, 2.0)
    basis = dict(forecast=fc, prognose_tage_kwh=(40, 40, 40), soc=85.0)
    ohne = szenario(blueprint, zeit(tag, 21, 0), **basis).auswerten(bis="f_soc")
    assert ohne["notstrom_profil"] is None and ohne["reserve_pct"] == 0 and ohne["reserve_plan"]["kwh"] == 0
    assert ohne["f_ziel"] < 0 and ohne["f_soc"] == 20

    mit = szenario(blueprint, zeit(tag, 21, 0), zustands_overrides=_notstrom_zustaende([200] * 48), **basis).auswerten(bis="f_soc")
    assert mit["shutdown_soc"] == 10, "ohne Entitaet 10 %"
    assert mit["reserve_plan"]["kwh"] == pytest.approx(5.674, abs=0.001)
    assert mit["reserve_plan"]["bis"].endswith(f"{(tag + dt.timedelta(days=1)).isoformat()}T08:00:00+02:00")
    assert mit["reserve_pct"] == pytest.approx(27.648, abs=0.01)
    assert mit["reserve_5"] == 30 and mit["f_roh"] == 30 and mit["f_soc"] == 30
    ref = reserve_referenz(zeit(tag, 21, 0), tage_aus_szenario(zeit(tag, 21, 0), (40, 40, 40), forecast=fc, a=0.0),
                           [200] * 48, kap_kwh=mit["batterie_kapazitaet"])
    assert mit["reserve_plan"]["kwh"] == pytest.approx(ref["kwh"], abs=0.001) and mit["reserve_pct"] == pytest.approx(ref["pct"], abs=0.01)
    assert mit["reserve_plan"]["bis"] == ref["bis"].isoformat()
    plan = plan_referenz(zeit(tag, 21, 0), tage_aus_szenario(zeit(tag, 21, 0), (40, 40, 40), forecast=fc), [0.19] * 48,
                         kap_kwh=mit["batterie_kapazitaet"], notstrom_pct=ref["pct"], soc=85.0)
    assert plan["f_soc"] == 30

    fuenf = szenario(blueprint, zeit(tag, 21, 0), zustands_overrides=_notstrom_zustaende([200] * 48, shutdown=5), **basis).auswerten(bis="f_soc")
    assert fuenf["shutdown_soc"] == 5 and fuenf["reserve_pct"] == pytest.approx(22.648, abs=0.01) and fuenf["f_soc"] == 25


def test_notstromreserve_ueberschuss_dazwischen_mindert_das_spaetere_defizit(blueprint, tag):
    """
    Wie oben (Last 0,258 kWh je Slot nach Verlusten), aber Tag 3 dunkel (P10 2 kWh = 0,1 kWh je Slot):
    Mit 40 kWh morgen ueberwiegt der Ueberschuss (20 x (1,84 - 0,258) = 31,6 kWh) alles Spaetere, das Maximum
    bleibt die erste Nacht. Mit 14 kWh morgen (P10 0,7 kWh je Slot x 0,92 = 0,644) bleibt der Ueberschuss bei
    20 x 0,386 = 7,72 kWh; zweite Nacht 28 x 0,258 = 7,22, Tag 3 20 x (0,258 - 0,092) = 3,32, Abend 6 x 0,258 = 1,55:
    5,674 - 7,72 + 7,22 + 3,32 + 1,55 = 10,04 kWh, Maximum am Horizontende (Tag 3, 21:00).
    Last 700 Wh je Slot (0,784 kWh) liegt ueber jedem P10-Slot: 96 x 0,784 - 20 x 0,644 - 20 x 0,092 = 60,56 kWh.
    """
    fc = prognose_gleichmaessig(tag, 2.0)
    j = zeit(tag, 21, 0)
    faelle = {"hell": ((40, 2, 40), 200, 5.674, 1, "08:00"),
              "dunkel": ((14, 2, 40), 200, 5.674 - 20 * (0.7 * 0.92 - 0.245 / 0.95) + 28 * 0.245 / 0.95 + 20 * (0.245 / 0.95 - 0.1 * 0.92) + 6 * 0.245 / 0.95, 2, "21:00"),
              "schwer": ((14, 2, 40), 700, 96 * 0.745 / 0.95 - 20 * 0.7 * 0.92 - 20 * 0.1 * 0.92, 2, "21:00")}
    for name, (prog, wh, kwh, tage, uhr) in faelle.items():
        ctx = szenario(blueprint, j, forecast=fc, prognose_tage_kwh=prog, soc=85.0,
                       zustands_overrides=_notstrom_zustaende([wh] * 48)).auswerten(bis="halten_fall")
        assert ctx["reserve_plan"]["kwh"] == pytest.approx(kwh, abs=0.01), name
        assert ctx["reserve_plan"]["bis"].endswith(f"{(tag + dt.timedelta(days=tage)).isoformat()}T{uhr}:00+02:00"), name
        ref = reserve_referenz(j, tage_aus_szenario(j, prog, forecast=fc, a=0.0), [wh] * 48, kap_kwh=ctx["batterie_kapazitaet"])
        assert ctx["reserve_plan"]["kwh"] == pytest.approx(ref["kwh"], abs=0.001) and ctx["reserve_plan"]["bis"] == ref["bis"].isoformat(), name
    # Reserve ueber dem Ladestand: halten am Ladestand, wie bei der Planung
    assert ctx["f_roh"] > 85 and ctx["halten_fall"] is True and ctx["f_soc"] == 85


@pytest.mark.parametrize("stunden, tage, uhr", [(36, 1, "08:00"), (None, 2, "21:00"), (72, 3, "08:00")])
def test_notstromreserve_zeitraum_ist_einstellbar(blueprint, tag, stunden, tage, uhr):
    """
    Die dunkle Lage von oben (morgen 14, Tag 3 2, Tag 4 40 kWh; Last 0,258 kWh je Slot). Ohne Einstellung
    gelten 48 h: Maximum am Horizontende, Tag 3 21:00, 10,04 kWh. 36 h enden um 09:00 an Tag 3 bei 5,50 kWh,
    das Maximum bleibt die erste Nacht, 5,674 kWh bis 08:00. 72 h laufen durch die dritte Nacht:
    10,04 + 22 x 0,258 = 15,71 kWh bis 08:00 an Tag 4, danach ueberwiegt dessen Sonne.
    """
    last = 0.245 / 0.95
    erste = 22 * last
    d48 = erste - 20 * (0.7 * 0.92 - last) + 28 * last + 20 * (last - 0.1 * 0.92) + 6 * last
    kwh = {36: erste, None: d48, 72: d48 + 22 * last}[stunden]
    j = zeit(tag, 21, 0)
    fc = prognose_gleichmaessig(tag, 2.0)
    ctx = szenario(blueprint, j, forecast=fc, prognose_tage_kwh=(14, 2, 40), soc=85.0,
                   zustands_overrides=_notstrom_zustaende([200] * 48),
                   input_overrides={} if stunden is None else {"notstrom_zeitraum_h": stunden}).auswerten(bis="reserve_pct")
    assert ctx["reserve_plan"]["kwh"] == pytest.approx(kwh, abs=0.01)
    assert ctx["reserve_plan"]["bis"].endswith(f"{(tag + dt.timedelta(days=tage)).isoformat()}T{uhr}:00+02:00")
    ref = reserve_referenz(j, tage_aus_szenario(j, (14, 2, 40), forecast=fc, a=0.0), [200] * 48,
                           kap_kwh=ctx["batterie_kapazitaet"], horizont_h=stunden or 48)
    assert ctx["reserve_plan"]["kwh"] == pytest.approx(ref["kwh"], abs=0.001) and ctx["reserve_plan"]["bis"] == ref["bis"].isoformat()


@pytest.mark.parametrize("watt, kwh, stufe", [(0, 22 * 0.2 / 0.95, 25), (None, 22 * 0.245 / 0.95, 30), (180, 22 * 0.29 / 0.95, 35)])
def test_notstromreserve_eigenverbrauch_ist_einstellbar(blueprint, tag, watt, kwh, stufe):
    """
    Die erste Lage oben (21:00, Notstromlast 200 Wh je Halbstunde, Defizit endet 08:00 nach 22 Slots).
    Ohne Einstellung 90 W = 0,045 kWh je Halbstunde: 5,674 kWh, 27,6 % -> 30 %. 0 W: 22 x 0,2 / 0,95 =
    4,632 kWh = 14,4 % -> 24,4 % -> 25 %. 180 W, etwa zwei Wechselrichter parallel: 22 x 0,29 / 0,95 =
    6,716 kWh = 20,9 % -> 30,9 % -> 35 %.
    """
    j = zeit(tag, 21, 0)
    fc = prognose_gleichmaessig(tag, 2.0)
    ctx = szenario(blueprint, j, forecast=fc, prognose_tage_kwh=(40, 40, 40), soc=85.0,
                   zustands_overrides=_notstrom_zustaende([200] * 48),
                   input_overrides={} if watt is None else {"wr_eigenverbrauch_w": watt}).auswerten(bis="f_soc")
    assert ctx["reserve_plan"]["kwh"] == pytest.approx(kwh, abs=0.001)
    assert ctx["reserve_plan"]["bis"].endswith(f"{(tag + dt.timedelta(days=1)).isoformat()}T08:00:00+02:00")
    assert ctx["reserve_5"] == stufe and ctx["f_soc"] == stufe
    ref = reserve_referenz(j, tage_aus_szenario(j, (40, 40, 40), forecast=fc, a=0.0), [200] * 48,
                           kap_kwh=ctx["batterie_kapazitaet"], eigen_kwh=(90 if watt is None else watt) / 2000)
    assert ctx["reserve_plan"]["kwh"] == pytest.approx(ref["kwh"], abs=0.001) and ctx["reserve_pct"] == pytest.approx(ref["pct"], abs=0.01)


def test_notstromreserve_am_tag_ohne_defizit(blueprint, tag):
    """12:00, heller Tag: PV10 0,7 kWh x 0,92 = 0,644 > 0,258 je Slot bis 18:00, Ueberschuss 12 x 0,386 = 4,63 kWh;
    die Nacht (28 Slots x 0,258 = 7,22 kWh) uebersteigt ihn: Reserve 2,59 kWh bis 08:00. Mit 40 kWh P10 heute
    (2,0 kWh je Slot) bleibt die Summe negativ: Reserve 0, bis leer, Untergrenze = Abschalt-Ladestand."""
    fc = prognose_gleichmaessig(tag, 2.0)
    zs = _notstrom_zustaende([200] * 48)
    ctx = szenario(blueprint, zeit(tag, 12, 0), forecast=fc, prognose_tage_kwh=(40, 40, 40), soc=70.0, zustands_overrides=zs).auswerten(bis="f_soc")
    assert ctx["reserve_plan"]["kwh"] == pytest.approx(28 * 0.245 / 0.95 - 12 * (0.7 * 0.92 - 0.245 / 0.95), abs=0.001)
    hell = prognose_gleichmaessig(tag, 2.0 / 0.7)  # P10 = 2,0 kW
    ctx2 = szenario(blueprint, zeit(tag, 12, 0), forecast=hell, prognose_tage_kwh=(40, 40, 40), soc=70.0, zustands_overrides=zs).auswerten(bis="f_soc")
    assert ctx2["reserve_plan"]["kwh"] == 0 and ctx2["reserve_plan"]["bis"] is None and ctx2["reserve_pct"] == 10 and ctx2["reserve_5"] == 10


def test_notstromprofil_nur_mit_48_werten(blueprint, tag):
    from conftest import fake_entity
    helfer = fake_entity("notstrom_json_text", "input_text")
    for wert in ("", "unknown", json.dumps([50] * 47), "[]"):
        ctx = szenario(blueprint, zeit(tag, 21, 0), zustands_overrides={helfer: Zustand(helfer, wert)}).auswerten(bis="reserve_pct")
        assert ctx["notstrom_profil"] is None and ctx["reserve_pct"] == 0, wert
    ohne = szenario(blueprint, zeit(tag, 21, 0), input_overrides={"notstrom_json_text": ""}).auswerten(bis="reserve_pct")
    assert ohne["notstrom_profil"] is None and ohne["reserve_pct"] == 0


def test_temperaturprofil_lernt_in_zehntelgrad(blueprint, tag):
    from conftest import fake_entity
    t = fake_entity("aussentemperatur_sensor", "sensor"); helfer = fake_entity("temperatur_json_text", "input_text")
    # Leerer Helfer: Erstbelegung mit dem Messwert in allen 48 Slots
    h = szenario(blueprint, zeit(tag, 14, 0), zustands_overrides={t: Zustand(t, "12.0")}, trigger_id="update_json")
    ctx = _update_json_zweig(blueprint, h, zeit(tag, 14, 0))
    assert ctx["tp_mess"] == 12.0 and ctx["tp_mittel"] is None
    neu = ctx["tp_neu"] if isinstance(ctx["tp_neu"], list) else json.loads(ctx["tp_neu"])
    assert neu == [120] * 48
    # Bestehendes Profil 10.0 Grad, Messung 12.0 -> Slot 13:30-14:00 (Index 27): 100 x 6/7 + 120 / 7 = 102.9 -> 103
    h2 = szenario(blueprint, zeit(tag, 14, 0), zustands_overrides={t: Zustand(t, "12.0"), helfer: Zustand(helfer, json.dumps([100] * 48))}, trigger_id="update_json")
    ctx2 = _update_json_zweig(blueprint, h2, zeit(tag, 14, 0))
    neu2 = ctx2["tp_neu"] if isinstance(ctx2["tp_neu"], list) else json.loads(ctx2["tp_neu"])
    assert neu2[27] == 103 and neu2[26] == 100 and len(json.dumps(neu2, separators=(",", ":"))) <= 255
    assert ctx2["tp_mittel"] == 10.0
    # Kaeltester Fall passt in den Helfer: 48 x "-123," = 240 Zeichen
    assert len(json.dumps([-123] * 48, separators=(",", ":"))) <= 255
    # Ohne Sensor: kein Wert, kein Schreiben
    h3 = szenario(blueprint, zeit(tag, 14, 0), input_overrides={"aussentemperatur_sensor": ""}, trigger_id="update_json")
    ctx3 = _update_json_zweig(blueprint, h3, zeit(tag, 14, 0))
    assert ctx3["tp_mess"] is None and "tp_neu" not in ctx3


def test_wetter_zeile_haelt_24_stunden_je_quelle_fest(blueprint, tag):
    import datetime as _dt
    from conftest import fake_entity
    t = fake_entity("aussentemperatur_sensor", "sensor")
    q1, q2 = "weather.open_meteo", "weather.dwd"
    jetzt = zeit(tag, 14, 0)
    # q1 hat einen Registry-Eintrag, q2 nicht: Schluessel ist die Integration,
    # ohne Eintrag die Position in der Auswahl. Die Entitaets-ID steht nie drin -
    # ihr Name traegt an manchen Instanzen den Standort.
    h = szenario(blueprint, jetzt, zustands_overrides={t: Zustand(t, "12.0")}, input_overrides={"wetter_prognose_entities": [q1, q2]}, trigger_id="update_json",
                 integrationen={q1: "open_meteo"})
    ctx = _update_json_zweig(blueprint, h, jetzt)
    assert ctx["wetter_liste"] == [q1, q2]
    # Stundenprognose ab 12:00 (zwei Stunden alt) bis uebermorgen; nur q1 hat geantwortet
    start = jetzt.replace(minute=0) - _dt.timedelta(hours=2)
    fc = [{"datetime": (start + _dt.timedelta(hours=i)).isoformat(), "temperature": 10.0 + i * 0.5} for i in range(48)]
    ctx["wetter_antwort"] = {q1: {"forecast": fc}}
    block = next(st for st in blueprint["action"] if isinstance(st, dict) and "if" in st and "update_json" in str(st["if"]))
    def finde(schritte):
        for st in schritte:
            if st.get("action") == "notify.send_message" and "'wetter'" in st["data"]["message"]:
                return st["data"]["message"]
            if "then" in st:
                r = finde(st["then"])
                if r: return r
    zeile = json.loads(h.render(finde(block["then"]), ctx))
    assert zeile["art"] == "wetter" and zeile["aussen_temp"] == 12.0 and zeile["kennung"] == ctx["lauf_kennung"]
    # Erster Wert ist die laufende Stunde 14:00 (Index 2 -> 11.0 Grad), dann 24 Stunden
    assert set(zeile["quellen"]) == {"open_meteo", "quelle_2"}
    assert not any(q in json.dumps(zeile) for q in (q1, q2))
    assert zeile["quellen"]["open_meteo"]["von"].startswith(f"{tag.isoformat()}T14:00") and len(zeile["quellen"]["open_meteo"]["temp"]) == 24
    assert zeile["quellen"]["open_meteo"]["temp"][0] == 11.0 and zeile["quellen"]["open_meteo"]["temp"][-1] == pytest.approx(22.5)
    assert zeile["quellen"]["quelle_2"] == {"von": None, "temp": []}


# --------------------------------------------------------------------------
# Fehlender Ladestand: Die Entlade-Planung rechnete mit 0 % und hoebe die Grenze
# --------------------------------------------------------------------------
@pytest.mark.parametrize("soc", ["unavailable", "unknown", "0", "101"])
def test_ohne_ladestand_bleibt_die_untergrenze_stehen(blueprint, tag, soc):
    """
    Register 12 (unter dem Minimum), Entladung, Tageshoechststand 95 %: mit 0 % gerechnet
    klemmte der Plan auf das Minimum 20 und schriebe es (8 Punkte Aenderung, Entladung
    unter den Tageshoechststand). Ohne Ladestand bleibt das Register stehen.
    """
    from conftest import standard_inputs
    tages_max = standard_inputs(blueprint)["helper_max_soc_heute"]
    ov = {**_tou(12), **_leistung(800), tages_max: Zustand(tages_max, "95")}
    ctx = szenario(blueprint, zeit(tag, 21, 0), soc=soc, prognose_tage_kwh=(14, 5, 5),
                   zustands_overrides=ov).auswerten(bis="tou_schreiben")
    assert ctx["soc_fehlt"] is True and ctx["aktueller_soc"] == 0
    # Jede andere Bedingung des Schreibens ist erfuellt; es sperrt allein der fehlende Wert.
    assert ctx["entlade_aktiv"] is True and ctx["f_soc"] == 20 and ctx["f_soc"] - ctx["tou_ist"] >= 5
    assert ctx["halten_fall"] is True and ctx["entlaedt_nachhaltig"] is True
    assert ctx["tou_schreiben"] is False


def test_ohne_ladestand_gilt_auch_das_schatten_bms_nicht(blueprint, tag):
    """
    Schatten-BMS 35 %, Wechselrichter ohne Wert: als 0 gerechnet laege der Abstand mit 35
    Punkten innerhalb der erlaubten 40, und der Versatz -35 verschoebe jedes Register.
    """
    ctx = _plan60(blueprint, tag, soc="unavailable", schatten_soc=35.0)
    assert ctx["schatten_gueltig"] is False and ctx["soc_versatz"] == 0 and ctx["aktueller_soc"] == 0
    assert ctx["tou_schreiben"] is False


def test_meldung_ohne_ladestand_nennt_dauer_und_sensorwert(blueprint, tag):
    from conftest import fake_entity
    eid = fake_entity("battery_soc_sensor", "sensor")
    h = szenario(blueprint, zeit(tag, 12, 0), zustands_overrides={eid: Zustand(eid, "unavailable", {}, zeit(tag, 11, 25))})
    ctx = h.auswerten(bis="soc_fehlt_text")
    assert ctx["soc_fehlt_bestaetigt"] is True
    assert ctx["soc_fehlt_text"] == "der Ladestand (SOC) des Wechselrichters seit 35 Minuten fehlt (Wartezeit 5 Minuten, Sensor meldet unavailable)"


@pytest.mark.parametrize("soc", ["unavailable", "0"])
def test_slot_zeile_ohne_ladestand(blueprint, tag, soc):
    """
    Der Halbstundenlauf zaehlt ohne Ladestand kein Halten und schreibt keinen Ladestand auf. Eine
    gemeldete 0 laege sonst unter dem Register und zaehlte als Halten.
    """
    h = szenario(blueprint, zeit(tag, 3, 0), soc=soc, schatten_soc=35.0,
                 zustands_overrides=_tou(65), trigger_id="update_json")
    ctx = _update_json_zweig(blueprint, h, zeit(tag, 3, 0))
    zeile = _slot_zeile(blueprint, h, ctx)
    assert zeile["soc"] is None and zeile["soc_versatz"] == 0 and zeile["halten"] is False


# --------------------------------------------------------------------------
# Wochenablage der Diagnose-Aufzeichnung
# --------------------------------------------------------------------------
@pytest.mark.parametrize("wochentag, aufzeichnung, ruft", [(0, True, True), (1, True, False), (0, False, False)])
def test_aufzeichnung_wochenweise_ablegen(blueprint, tag, wochentag, aufzeichnung, ruft):
    """Montags mit eingerichteter Aufzeichnung ruft der Lauf den shell_command mit der Vorwoche auf, sonst nichts."""
    montag = tag - dt.timedelta(days=tag.weekday())
    zs = {"notify.pv_optimizer_aufzeichnung": Zustand("notify.pv_optimizer_aufzeichnung", "unknown")} if aufzeichnung else {}
    lauftag = montag + dt.timedelta(days=wochentag)
    h = szenario(blueprint, zeit(lauftag, 0, 0), zustands_overrides=zs)
    ctx = h.auswerten(bis="bp_version")
    block = next(st for st in blueprint["action"] if isinstance(st, dict) and "if" in st and "aufzeichnung_ablegen" in str(st["if"]))
    innen = block["then"][0]
    assert block["then"][-1].get("stop")
    assert h.render(innen["if"][0]["value_template"], ctx) is ruft
    ctx["ablage_woche"] = h.render(innen["then"][0]["variables"]["ablage_woche"], ctx)
    vorwoche = (lauftag - dt.timedelta(days=1)).isocalendar()
    assert ctx["ablage_woche"] == f"{vorwoche[0]}-W{vorwoche[1]:02d}"
    aufruf = next(st for st in innen["then"] if st.get("action") == "shell_command.pv_optimizer_aufzeichnung_ablegen")
    assert h.render(aufruf["data"]["woche"], ctx) == ctx["ablage_woche"] and aufruf["response_variable"] == "ablage_ergebnis"
    meldung = next(st for st in innen["then"] if st.get("action") == "logbook.log")["data"]["message"]
    ctx["ablage_ergebnis"] = {"returncode": 0, "stdout": "", "stderr": ""}
    assert h.render(meldung, ctx).endswith(f"Diagnose-Aufzeichnung: Woche {ctx['ablage_woche']} als aufzeichnung-{ctx['ablage_woche']}.jsonl abgelegt.")
    ctx["ablage_ergebnis"] = {"returncode": 1, "stdout": "", "stderr": "mv: cannot stat 'x': No such file or directory"}
    assert h.render(meldung, ctx).endswith("nicht abgelegt, da das Umbenennen scheiterte. (Rückgabewert 1: mv: cannot stat 'x': No such file or directory).")


# --------------------------------------------------------------------------
# Nachholen nach Neustart: Home Assistant holt Termine nicht nach, die in einen
# Neustart fielen. Der erste Lauf danach stellt sie mit ihrer Trigger-ID in die
# Warteschlange. Sonnenuntergaenge: astral 2.2 am neutralen Bezugsort 52,52 N /
# 13,405 O (Berlin), Hoehe 0 m.
# --------------------------------------------------------------------------
def _utc(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s)


def _nachhol_block(blueprint):
    return next(st for st in blueprint["action"] if isinstance(st, dict) and "if" in st
                and "this.attributes.last_triggered" in str(st["if"]))


def _nachholen(blueprint, jetzt, letzter, gestartet, untergang, trigger_id="ha_start", breite=52.52):
    """Bedingung und Variablen des Nachhol-Blocks; untergang = next_setting von sun.sun (ISO, UTC)."""
    zust = {"sun.sun": Zustand("sun.sun", "below_horizon", {"next_setting": untergang}),
            "zone.home": Zustand("zone.home", "zoning", {"latitude": breite})}
    h = szenario(blueprint, jetzt, zustands_overrides=zust, trigger_id=trigger_id)
    this = {"entity_id": "automation.pv_ladesteuerung",
            "last_changed": gestartet.astimezone(dt.timezone.utc).isoformat(),
            "attributes": {"last_triggered": letzter.astimezone(dt.timezone.utc) if letzter else None}}
    ctx = {"trigger": {"id": trigger_id}, "this": this, "log_kopf": "[V · 00:00:00]"}
    block = _nachhol_block(blueprint)
    erster = h._aufloesen(block["if"][0]["value_template"], ctx)
    if erster:
        for name, roh in block["then"][0]["variables"].items():
            ctx[name] = h._aufloesen(roh, ctx)
    return erster, ctx, h


def _auftraege(ctx):
    return [a["aufgabe"] for a in ctx.get("nh_auftraege", [])]


UNTERGANG_16_10 = "2026-10-16T16:09:15+00:00"
UNTERGANG_17_10 = "2026-10-17T16:07:03+00:00"


@pytest.mark.parametrize("heute, s_heute, s_morgen", [
    ("2026-01-15", "2026-01-15T15:21:44+00:00", "2026-01-16T15:23:22+00:00"),
    ("2026-03-20", "2026-03-20T17:19:09+00:00", "2026-03-21T17:20:55+00:00"),
    ("2026-03-28", "2026-03-28T17:33:14+00:00", "2026-03-29T17:34:59+00:00"),  # vor der Sommerzeit
    ("2026-06-21", "2026-06-21T19:32:54+00:00", "2026-06-22T19:33:04+00:00"),
    ("2026-09-19", "2026-09-19T17:11:58+00:00", "2026-09-20T17:09:36+00:00"),  # groesste Tagesaenderung
    ("2026-10-24", "2026-10-24T15:52:09+00:00", "2026-10-25T15:50:06+00:00"),  # vor der Winterzeit
    ("2026-12-31", "2026-12-31T15:01:11+00:00", "2027-01-01T15:02:14+00:00"),  # Jahreswechsel
    ("2028-12-31", "2028-12-31T15:01:43+00:00", "2029-01-01T15:02:48+00:00"),  # Jahreswechsel nach Schalttag
])
def test_nachholen_schaetzt_den_heutigen_sonnenuntergang_auf_sekunden(blueprint, heute, s_heute, s_morgen):
    """
    Nach Sonnenuntergang nennt sun.sun nur den morgigen. 24 h davor laege bis zu 142 s
    daneben; mit der Tagesaenderung aus Deklination und Zeitgleichung hoechstens 7 s
    (die Bezugswerte sind auf die Sekunde abgeschnitten).
    """
    s = _utc(s_heute)
    erster, ctx, _ = _nachholen(blueprint, (s + dt.timedelta(minutes=50)).astimezone(dt.timezone.utc),
                                s - dt.timedelta(hours=1), s + dt.timedelta(minutes=49), s_morgen)
    assert erster is True
    assert abs(ctx["nh_untergang"] - s.timestamp()) <= 8, ctx["nh_untergang"] - s.timestamp()


def test_nachholen_pruefung_verpasst_neustart_kurz_nach_dem_termin(blueprint):
    """
    Untergang 18:27:15, Pruefung 18:57:15; letzter Lauf 18:56:00, Neustart 19:02:40.
    Morgen minus 24 h setzte die Pruefung auf 18:54:58, vor den letzten Lauf: Sie gaelte
    als gelaufen. Die Abrechnung lief (Untergang vor dem letzten Lauf).
    """
    d = dt.date(2026, 10, 8)
    erster, ctx, _ = _nachholen(blueprint, zeit(d, 19, 2) + dt.timedelta(seconds=58), zeit(d, 18, 56),
                                zeit(d, 19, 2) + dt.timedelta(seconds=40), "2026-10-09T16:24:58+00:00")
    assert erster is True and _auftraege(ctx) == ["sunset_check"]
    assert ctx["nh_auftraege"][0]["termin"] == pytest.approx(_utc("2026-10-08T16:57:15+00:00").timestamp(), abs=6)


def test_nachholen_abrechnung_verpasst_sonnenuntergang_im_startvorgang(blueprint):
    """
    Letzter Lauf 18:10, Untergang 18:13:40 waehrend des Starts. sun.sun rechnete noch
    vor dem Termin und nennt den heutigen: exakt, ohne Schaetzung. Die Pruefung um
    18:43:40 steht noch bevor und feuert selbst.
    """
    d = dt.date(2026, 10, 14)
    erster, ctx, _ = _nachholen(blueprint, zeit(d, 18, 14) + dt.timedelta(seconds=5), zeit(d, 18, 10),
                                zeit(d, 18, 13) + dt.timedelta(seconds=35), "2026-10-14T16:13:40+00:00")
    assert erster is True and _auftraege(ctx) == ["halten_abrechnung"]
    assert ctx["nh_untergang"] == _utc("2026-10-14T16:13:40+00:00").timestamp()


@pytest.mark.parametrize("letzter_s, erwartet", [
    (-1200, ["halten_abrechnung", "sunset_check"]),  # vor dem Untergang zuletzt gelaufen: beide verpasst
    (-6, ["sunset_check"]),                          # 6 s davor: innerhalb der Marge, gilt als gelaufen
    (60, ["sunset_check"]),                          # nach dem Untergang gelaufen: die Abrechnung lief
    (1860, []),                                      # nach der Pruefung gelaufen: nichts verpasst
])
def test_nachholen_sonnenuntergang_marge(blueprint, letzter_s, erwartet):
    """16.10.: Untergang 18:09:15, Neustart 18:51, sun.sun nennt den morgigen."""
    s = _utc(UNTERGANG_16_10)
    jetzt = s + dt.timedelta(minutes=42)
    erster, ctx, _ = _nachholen(blueprint, jetzt, s + dt.timedelta(seconds=letzter_s),
                                jetzt - dt.timedelta(seconds=20), UNTERGANG_17_10)
    assert erster is True and _auftraege(ctx) == erwartet


def test_nachholen_pruefung_wartet_auf_ihren_eigenen_termin(blueprint):
    """Neustart 20 min nach Sonnenuntergang: Die Pruefung ist fuer heute noch geplant und feuert selbst."""
    s = _utc(UNTERGANG_16_10)
    erster, ctx, _ = _nachholen(blueprint, s + dt.timedelta(minutes=20), s - dt.timedelta(minutes=5),
                                s + dt.timedelta(minutes=19), UNTERGANG_17_10)
    assert _auftraege(ctx) == ["halten_abrechnung"]


def test_nachholen_wartung_mit_dem_tag_des_termins(blueprint):
    """Letzter Lauf 23:41:05, Neustart 00:12: Die Wartung von gestern 23:58 kommt mit gestrigem Datum."""
    d = dt.date(2026, 10, 16)
    erster, ctx, h = _nachholen(blueprint, zeit(d + dt.timedelta(days=1), 0, 12),
                                zeit(d, 23, 41) + dt.timedelta(seconds=5), zeit(d + dt.timedelta(days=1), 0, 11),
                                UNTERGANG_17_10)
    assert erster is True and _auftraege(ctx) == ["maintenance"]
    assert ctx["nh_auftraege"][0]["termin"] == zeit(d, 23, 58).timestamp()
    block = _nachhol_block(blueprint)
    ereignis = block["then"][1]["repeat"]["sequence"][0]
    daten = h._aufloesen(ereignis["event_data"], {**ctx, "repeat": {"item": ctx["nh_auftraege"][0]}})
    assert ereignis["event"] == "pv_optimizer_nachholen"
    assert daten == {"automation": "automation.pv_ladesteuerung", "aufgabe": "maintenance", "tag": "2026-10-16"}
    log = block["then"][2]["then"][0]
    meldung = " ".join(str(h._aufloesen(log["data"]["message"], ctx)).split())
    assert meldung == ("[V · 00:00:00] Nachholen: Wartung vom 16.10. um 23:58 wird nachgeholt, da die Automation "
                       "zu diesem Zeitpunkt nicht lief. (Letzter Lauf davor 16.10. 23:41:05.)"), meldung


@pytest.mark.parametrize("letzter, gestartet_s, jetzt_s, erwartet", [
    ((23, 55), 1.2, 1.5, ["maintenance"]),  # erst nach dem Termin angelegt: sein Trigger feuert heute nicht mehr
    ((23, 55), 0.8, 1.5, []),               # noch in der Sekunde des Termins: der Trigger feuert selbst
    ((23, 55), 0.8, 2.5, ["maintenance"]),  # 2 s nach dem Termin ohne eigenen Lauf: verpasst
])
def test_nachholen_wartung_um_den_termin(blueprint, letzter, gestartet_s, jetzt_s, erwartet):
    """Ein Uhrzeit-Trigger, der nach seiner Sekunde scharf wird, feuert erst morgen wieder."""
    d = dt.date(2026, 10, 16)
    termin = zeit(d, 23, 58)
    erster, ctx, _ = _nachholen(blueprint, termin + dt.timedelta(seconds=jetzt_s), zeit(d, *letzter),
                                termin + dt.timedelta(seconds=gestartet_s), UNTERGANG_17_10)
    assert erster is True and _auftraege(ctx) == erwartet


def test_nachholen_montags_wartung_und_wochenablage(blueprint):
    """So 18.10. letzter Lauf 23:30, Neustart Mo 00:05: erst die Wartung (Sonntag), dann die Wochenablage."""
    so = dt.date(2026, 10, 18)
    mo = so + dt.timedelta(days=1)
    erster, ctx, h = _nachholen(blueprint, zeit(mo, 0, 5), zeit(so, 23, 30), zeit(mo, 0, 4), "2026-10-19T16:02:42+00:00")
    assert _auftraege(ctx) == ["maintenance", "aufzeichnung_ablegen"]
    log = _nachhol_block(blueprint)["then"][2]["then"][0]
    meldung = " ".join(str(h._aufloesen(log["data"]["message"], ctx)).split())
    assert "Wartung vom 18.10. um 23:58 und Wochenablage der Aufzeichnung um 00:00 werden nachgeholt" in meldung, meldung
    assert "zu diesen Zeitpunkten" in meldung and "(Letzter Lauf davor 18.10. 23:30:00.)" in meldung, meldung


@pytest.mark.parametrize("gestartet_s, erwartet", [(31.2, ["aufzeichnung_ablegen"]), (30.6, [])])
def test_nachholen_wochenablage_um_den_termin(blueprint, gestartet_s, erwartet):
    """Wartung So 23:58 lief; angelegt nach 00:00:31 feuert die Wochenablage nicht mehr selbst."""
    so = dt.date(2026, 10, 18)
    mitternacht = zeit(so + dt.timedelta(days=1), 0, 0)
    erster, ctx, _ = _nachholen(blueprint, mitternacht + dt.timedelta(seconds=31.5), zeit(so, 23, 58) + dt.timedelta(seconds=1),
                                mitternacht + dt.timedelta(seconds=gestartet_s), "2026-10-19T16:02:42+00:00")
    assert erster is True and _auftraege(ctx) == erwartet


def test_nachholen_nach_mehreren_tagen_zuerst_die_wartung(blueprint):
    """Aus seit 14.10. 15:00, Neustart 16.10. 18:51: Wartung vom 14.10. vor Abrechnung und Pruefung von heute."""
    s = _utc(UNTERGANG_16_10)
    erster, ctx, _ = _nachholen(blueprint, s + dt.timedelta(minutes=42), zeit(dt.date(2026, 10, 14), 15, 0),
                                s + dt.timedelta(minutes=41), UNTERGANG_17_10)
    assert _auftraege(ctx) == ["maintenance", "halten_abrechnung", "sunset_check"]
    assert ctx["nh_auftraege"][0]["termin"] == zeit(dt.date(2026, 10, 14), 23, 58).timestamp()


@pytest.mark.parametrize("fall, letzter, gestartet, trigger_id, erster_erwartet, erwartet", [
    ("vor Sonnenuntergang gestartet", (16, 10), (16, 15), "ha_start", True, []),
    ("nicht der erste Lauf", (16, 16), (16, 15), "monitoring_5min", False, None),
    ("ohne gespeicherten Lauf", None, (16, 15), "ha_start", False, None),
])
def test_nachholen_nichts_doppelt(blueprint, fall, letzter, gestartet, trigger_id, erster_erwartet, erwartet):
    d = dt.date(2026, 10, 16)
    erster, ctx, _ = _nachholen(blueprint, zeit(d, *gestartet) + dt.timedelta(seconds=30),
                                zeit(d, *letzter) if letzter else None, zeit(d, *gestartet), UNTERGANG_16_10,
                                trigger_id=trigger_id)
    assert erster is erster_erwartet, fall
    if erwartet is not None:
        assert _auftraege(ctx) == erwartet, fall


@pytest.mark.parametrize("trigger_id, jetzt, untergang", [
    ("halten_abrechnung", _utc(UNTERGANG_16_10) + dt.timedelta(seconds=1), UNTERGANG_16_10),
    ("halten_abrechnung", _utc(UNTERGANG_16_10) + dt.timedelta(seconds=10), UNTERGANG_17_10),
    ("maintenance", zeit(dt.date(2026, 10, 16), 23, 58) + dt.timedelta(seconds=5), UNTERGANG_17_10),
])
def test_nachholen_eigener_trigger_ist_kein_verpasster(blueprint, trigger_id, jetzt, untergang):
    """Ist der erste Lauf selbst der Termin, stellt er sich nicht noch einmal in die Warteschlange."""
    letzter = jetzt - dt.timedelta(minutes=3) if trigger_id == "halten_abrechnung" else zeit(dt.date(2026, 10, 16), 23, 50)
    erster, ctx, _ = _nachholen(blueprint, jetzt, letzter, letzter + dt.timedelta(minutes=1), untergang,
                                trigger_id=trigger_id)
    assert erster is True and _auftraege(ctx) == []


def test_nachholen_ohne_breitengrad_nur_wartung(blueprint):
    """Ohne zone.home-Breite ist der heutige Untergang nach dem Termin nicht bestimmbar: dann nichts dazu."""
    s = _utc(UNTERGANG_16_10)
    erster, ctx, _ = _nachholen(blueprint, s + dt.timedelta(minutes=42), s - dt.timedelta(minutes=20),
                                s + dt.timedelta(minutes=41), UNTERGANG_17_10, breite=None)
    assert ctx["nh_untergang"] == 0 and _auftraege(ctx) == []


def test_wartung_traegt_beim_nachholen_den_tag_des_termins_ein(blueprint, tag):
    """Die 100-%-Liste bekommt den Tag des verpassten Termins, nicht den Tag des Nachholens."""
    block = next(st for st in blueprint["action"] if isinstance(st, dict)
                 and any(str(o.get("alias", "")).startswith("100%-Tage-Tracking") for o in (st.get("choose") or [])))
    roh = block["choose"][0]["sequence"][0]["then"][0]["variables"]["tracking_heute"]
    h = szenario(blueprint, zeit(tag, 0, 12))
    assert h._aufloesen(roh, {"trigger": {"id": "maintenance", "platform": "time"}}) == tag.isoformat()
    nachgeholt = {"id": "maintenance", "platform": "event", "event": {"data": {"tag": "2026-08-27"}}}
    assert h._aufloesen(roh, {"trigger": nachgeholt}) == "2026-08-27"
