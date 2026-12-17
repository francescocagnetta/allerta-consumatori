import argparse
import logging
import sys
from datetime import date, timedelta
from pathlib import Path

from .backup import copia_giornaliera

DB = Path("dati/allerta.db")
BACKUP = Path("dati/backup")
CARTELLA = Path("dati/avvisi")
SCHEDE = Path("schede")
USCITE = Path("uscite")
ANTEPRIME = Path("anteprime")
PAROLE_VIETATE = Path("config/parole_vietate.txt")
CONFIG = Path("config/allerta.json")
SEGRETI = Path("config/segreti.env")          # TELEGRAM_TOKEN=…, escluso da git
LOCK = Path("dati/giro.lock")
LOCK_SCADUTO = 2 * 3600                       # un lock più vecchio è di un giro morto a metà
_tenuto = 0                                   # quante volte questo processo ha preso il lucchetto (rientrante)
ATTESA_GIRO = 180                             # secondi: su Azure il lavoro delle risposte può tenere il lucchetto
SCARICO_SOGLIA = 3                           # giri di fila senza scaricare dal Ministero prima dell'allarme
DATASET_SOGLIA = 3                           # giri di fila senza inviare il dataset prima dell'allarme
RETE_GIRO_SOGLIA = 3                         # giri di fila con la rete verso Telegram giù prima dell'allarme
RETE_RISPOSTE_SOGLIA = 60                    # turni di fila (un'ora) del lavoro delle risposte, idem


def _dal_default() -> date:
    return date.today() - timedelta(days=7)


def _finestra(cfg) -> date:
    """Primo giorno dei richiami da pubblicare: mai prima di pubblica_dal né oltre giorni_max fa."""
    return max(date.fromisoformat(cfg.pubblica_dal), date.today() - timedelta(days=cfg.giorni_max))


class GiroInCorso(Exception):
    pass


def _scadenza_lucchetto() -> int:
    """Secondi dopo cui un lucchetto altrui è di un giro morto: 2 ore; su Azure ALLERTA_LOCK_TTL_MINUTES (25),
    poco più del timeout del lavoro, così un giro ucciso non blocca le risposte per ore."""
    import os
    minuti = os.environ.get("ALLERTA_LOCK_TTL_MINUTES")
    return int(minuti) * 60 if minuti else LOCK_SCADUTO


class _Lock:
    """Un solo giro (o "allerta telegram", o un comando che scrive) alla volta: due giri insieme potrebbero pubblicare
    due volte, e su Azure l'archivio SQLite sta su una condivisione di rete. Rientrante nello stesso processo: il giro
    chiama prepara, estrai e genera, che lo prendono anche da soli. Con `attesa` (secondi) aspetta che un lucchetto
    altrui si liberi invece di arrendersi subito."""
    def __init__(self, attesa: float = 0):
        self.attesa = attesa

    @staticmethod
    def _prendi() -> bool:
        import os
        import time
        for _ in (1, 2):
            try:
                fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                return True
            except FileExistsError:
                try:
                    if time.time() - LOCK.stat().st_mtime < _scadenza_lucchetto():
                        return False
                    LOCK.unlink()
                except FileNotFoundError:
                    pass
        return False

    def __enter__(self):
        import time
        global _tenuto
        if _tenuto:
            _tenuto += 1
            return self
        LOCK.parent.mkdir(parents=True, exist_ok=True)
        fine = time.monotonic() + self.attesa
        while not self._prendi():
            resta = fine - time.monotonic()
            if resta <= 0:
                raise GiroInCorso(f"un altro giro è già in corso ({LOCK}); se non è così, cancella il file")
            time.sleep(min(1.0, resta))
        _tenuto = 1
        return self

    def __exit__(self, *exc):
        global _tenuto
        _tenuto -= 1
        if _tenuto == 0:
            LOCK.unlink(missing_ok=True)


def _con_lucchetto(comando):
    """Il comando scrive nell'archivio o in uscite/: prende il lucchetto; con un giro in corso esce con 1."""
    import functools

    @functools.wraps(comando)
    def avvolto(args) -> int:
        try:
            with _Lock():
                return comando(args)
        except GiroInCorso as err:
            print(f"ERRORE: {err}")
            return 1
    return avvolto


def _estrattore():
    """Il lettore dei moduli: gpt-4.1-mini su Azure (endpoint da configurazione o da ALLERTA_AI_ENDPOINT)."""
    from .azure_ai import EstrattoreAzure
    from .configurazione import carica_config
    cfg = carica_config(CONFIG)
    if not cfg.ai_endpoint:
        raise SystemExit("ERRORE: manca l'endpoint di Azure (ai_endpoint in config/allerta.json o ALLERTA_AI_ENDPOINT)")
    return EstrattoreAzure(cfg.ai_endpoint, cfg.ai_deployment)


@_con_lucchetto
def _cmd_prepara(args) -> int:
    from .fetcher import Ministero
    from .pipeline import gruppi_da_estrarre, scarica_avviso, sincronizza
    from .store import Store
    store = Store(DB)
    with Ministero() as m:
        nuovi = sincronizza(store, m)
        gruppi = gruppi_da_estrarre(store, args.dal)
        for g in gruppi:
            for e in g:
                try:
                    scarica_avviso(e, m, CARTELLA)
                except Exception as err:
                    print(f"ERRORE download {e.slug}: {err}")
    print(f"nuovi avvisi in archivio: {len(nuovi)} | richiami dal {args.dal}: {len(gruppi)}")
    return 0


@_con_lucchetto
def _cmd_estrai(args) -> int:
    from .pipeline import estrai_gruppo, gruppi_da_estrarre
    from .store import Store
    store, estrattore = Store(DB), _estrattore()
    for g in gruppi_da_estrarre(store, args.dal, rileggi_complete=getattr(args, "rileggi", True)):
        try:
            r = estrai_gruppo(g, CARTELLA, estrattore)
        except Exception as err:
            print(f"ERRORE {g[0].slug}: {err}")
            continue
        store.salva_estrazione(r)
        stato = "PRONTO" if r.pronto else "DA RIVEDERE"
        campi = ", ".join(f"{c.valore} [{c.stato.value}]" for c in r.lotti + r.scadenze)
        print(f"{stato:12} {r.data_pubblicazione} {r.marca} – {r.prodotto} | {campi} {' '.join(r.note)}")
    return 0


@_con_lucchetto
def _cmd_mostra(args) -> int:
    from .store import Store
    for e in Store(DB).avvisi(args.dal):
        print(f"{e.data_pubblicazione} {e.marca} – {e.titolo} [{e.motivo_categoria}]")
    return 0


def _cmd_prepara_golden(args) -> int:
    import csv
    from .fetcher import Ministero
    from .archive import raggruppa
    from .pipeline import scarica_avviso, sincronizza
    from .store import Store
    store = Store(DB)
    with Ministero() as m:
        sincronizza(store, m)
        gruppi = [g for g in raggruppa([e for e in store.avvisi(None) if not e.is_revoca])
                  if any(e.pdf_urls for e in g)]
        gruppi = sorted(gruppi, key=lambda g: g[0].data_pubblicazione, reverse=True)[: args.n]
        for g in gruppi:
            for e in g:
                scarica_avviso(e, m, CARTELLA)
    Path("golden").mkdir(exist_ok=True)
    with open("golden/golden_da_compilare.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["chiave", "marca", "prodotto", "lotti", "scadenze", "immagini"])
        for g in gruppi:
            immagini = " | ".join(p.as_posix() for e in g for p in sorted(CARTELLA.glob(f"{e.slug}_p*.jpg")))
            w.writerow(["|".join(sorted(e.id for e in g)), g[0].marca, g[0].titolo, "", "", immagini])
    print(f"golden/golden_da_compilare.csv: {len(gruppi)} richiami")
    print("Compila a mano lotti e scadenze guardando le immagini, poi salva come golden/golden.csv")
    return 0


def _cmd_valuta(args) -> int:
    from .evaluation import leggi_golden, riepilogo, valuta_golden
    from .store import Store
    with Store(DB) as store:
        per_id = {e.id: e for e in store.avvisi(None)}
    esiti, avvisi = valuta_golden(leggi_golden(Path(args.golden)), per_id, CARTELLA, _estrattore())
    for a in avvisi:
        print(f"ATTENZIONE: {a}")
    for e in esiti:
        if not e.corretto:
            print(f"{e.chiave} {e.campo}: atteso {e.atteso!r}, ottenuto {e.ottenuto!r} [{e.stato}]")
    r = riepilogo(esiti)
    print(r)
    return 1 if r["errori_silenziosi"] else 0


def _cmd_schede(args) -> int:
    from .schede import SchedaNonValida, carica_schede, riconosci
    from .store import Store
    try:
        schede = carica_schede(SCHEDE)
    except SchedaNonValida as e:
        print(f"ERRORE scheda: {e}")
        return 1
    from .testi import carica_parole_vietate, parole_vietate_in
    vietate = carica_parole_vietate(PAROLE_VIETATE) if PAROLE_VIETATE.exists() else []
    for s in schede:
        stato = f"revisionata da {s.revisionata_da}" if s.revisionata else "da revisionare"
        print(f"{s.id:28} {s.categoria:22} {stato} | fonti: {len(s.fonti)}")
        testo = " ".join([s.nome, s.cos_e, s.dove_si_trova, s.effetti, s.quando_rischio, s.limite_legge or ""])
        if trovate := parole_vietate_in(testo, vietate, []):
            print(f"  parole vietate: {', '.join(trovate)}")
    with Store(DB) as store:
        senza = sorted({(x.get("motivo") or {}).get("valore") or "" for x in store.estrazioni_salvate()
                        if not riconosci((x.get("motivo") or {}).get("valore"), schede)[0]})
    print(f"\nschede: {len(schede)} | motivi senza scheda: {len(senza)}")
    for m in senza:
        print(f"  - {m!r}")
    return 0


@_con_lucchetto
def _cmd_approfondisci(args) -> int:
    from .approfondimento import approfondisci
    from .schede import SchedaNonValida, carica_schede
    from .store import Store
    try:
        schede = carica_schede(SCHEDE)
    except SchedaNonValida as e:
        print(f"ERRORE scheda: {e}")
        return 1
    with Store(DB) as store:
        avvisi, estrazioni = store.avvisi(None), store.estrazioni_salvate()
    for r in estrazioni:
        if args.dal and date.fromisoformat(r["data_pubblicazione"]) < args.dal:
            continue
        a = approfondisci(r, schede, avvisi, estrazioni)
        print(f"\n{r['data_pubblicazione']} {r['marca']} – {r['prodotto']}")
        print("  schede:", ", ".join(s.nome for s in a.schede) or "-",
              f"| allergeni: {', '.join(a.allergeni)}" if a.allergeni else "")
        for s in a.statistiche:
            print("  •", s.testo)
        for n in a.note:
            print("  nota:", n)
    return 0


def _contesto_generazione():
    """Schede, archivio, estrazioni e parole vietate; None (con il messaggio già stampato) se manca qualcosa."""
    from .generazione import Contesto
    from .schede import SchedaNonValida, carica_schede
    from .store import Store
    from .testi import carica_parole_vietate
    try:
        schede = carica_schede(SCHEDE)
    except SchedaNonValida as e:
        print(f"ERRORE scheda: {e}")
        return None
    if not PAROLE_VIETATE.exists():      # il controllo delle parole non si salta in silenzio
        print(f"ERRORE: manca l'elenco delle parole vietate ({PAROLE_VIETATE})")
        return None
    with Store(DB) as store:
        avvisi, estrazioni = store.avvisi(None), store.estrazioni_salvate()
    return Contesto(schede, avvisi, estrazioni, carica_parole_vietate(PAROLE_VIETATE), CARTELLA)


@_con_lucchetto
def _cmd_genera(args) -> int:
    from .episodi import raccogli_episodi
    from .generazione import DATI, impronta, impronta_dati, scegli_approfondimento
    from .grafica import Grafica
    from .store import Store
    ctx = _contesto_generazione()
    if ctx is None:
        return 1
    import dataclasses
    import shutil
    from . import generazione
    conti = {"generati": 0, "da controllare": 0, "in attesa": 0, "già fatti": 0, "errori": 0}
    with Store(DB) as store, Grafica() as grafica:
        for ep in raccogli_episodi(ctx.avvisi, ctx.estrazioni, args.dal):
            fatto = store.contenuto(ep.chiave)
            ctrl = store.controllo(ep.chiave)
            if (ep.stato == "da_controllare" and ctrl and ctrl["stato"] == "confermato"
                    and ctrl["impronta"] == impronta_dati(ep)):
                ep = dataclasses.replace(ep, stato="pronto", motivi=())    # confermato dall'utente dal bot
            if ep.stato != "pronto" and fatto and fatto["cartella"]:
                # era stato generato, ma ora l'episodio è cambiato (es. è arrivato un prodotto): via i file vecchi
                shutil.rmtree(fatto["cartella"], ignore_errors=True)
                store.salva_contenuto(ep.chiave, DATI + impronta(ep, None, ()), ep.stato, list(ep.motivi), None)
                print(f"RITIRATO {ep.chiave} (ora {ep.stato.replace('_', ' ')}): rimossa {fatto['cartella']}")
            if ep.stato == "in_attesa":
                conti["in attesa"] += 1
                continue
            if ep.stato == "da_controllare":
                store.salva_contenuto(ep.chiave, DATI + impronta(ep, None, ()), "da_controllare", list(ep.motivi), None)
                print(f"DA CONTROLLARE {ep.chiave} | {'; '.join(ep.motivi)}")
                conti["da controllare"] += 1
                continue
            imp = impronta(ep, *scegli_approfondimento(ep, ctx))
            if fatto and fatto["impronta"] == imp:       # stessi dati: non si rifà
                conti["già fatti"] += 1
                continue
            try:
                esito = generazione.genera_episodio(ep, ctx, USCITE, grafica)
            except Exception as err:      # un episodio guasto non ferma gli altri; si riprova al giro dopo
                print(f"ERRORE {ep.chiave}: {type(err).__name__}: {err}")
                conti["errori"] += 1
                continue
            store.salva_contenuto(ep.chiave, imp, esito.stato, list(esito.motivi),
                                  esito.cartella.as_posix() if esito.cartella else None)
            if esito.stato == "da_controllare":
                print(f"DA CONTROLLARE {ep.chiave} | {'; '.join(esito.motivi)}")
                conti["da controllare"] += 1
            else:
                print(f"GENERATO {ep.chiave} -> {esito.cartella.as_posix()}")
                conti["generati"] += 1
    print(" | ".join(f"{k}: {v}" for k, v in conti.items()))
    return 0


@_con_lucchetto
def _cmd_da_controllare(args) -> int:
    from .episodi import raccogli_episodi
    from .store import Store
    with Store(DB) as store:
        avvisi, estrazioni, registro = store.avvisi(None), store.estrazioni_salvate(), store.contenuti()
    episodi = {ep.chiave: ep for ep in raccogli_episodi(avvisi, estrazioni, date.today() - timedelta(days=30))}
    voci = {k: list(ep.motivi) for k, ep in episodi.items() if ep.stato == "da_controllare"}
    for c in registro:
        if c["stato"] == "da_controllare":
            voci.setdefault(c["chiave"], c["motivi"])
    if not voci:
        print("niente da controllare")
    for chiave in sorted(voci):
        print(f"\n{chiave}")
        for m in voci[chiave]:
            print(f"  - {m}")
        ep = episodi.get(chiave)
        for p in ep.prodotti if ep else ():
            for e in p.avvisi:
                immagini = sorted(CARTELLA.glob(f"{e.slug}_p*.jpg")) or [CARTELLA / f"{e.slug}.pdf"]
                for f in immagini:
                    print(f"  modulo: {f.as_posix()}")
    return 0


def _dati_dataset() -> dict[str, bytes]:
    """I file del dataset aperto (richiami.json, richiami.csv) su tutto lo storico; senza stampe, usata anche dal giro."""
    from . import dataset
    from .episodi import raccogli_episodi
    from .store import Store
    with Store(DB) as store:
        ritirati = store.ids_ritirati()           # depubblicati dal Ministero: fuori dal dataset
        avvisi = [a for a in store.avvisi(None) if a.id not in ritirati]
        episodi = raccogli_episodi(avvisi, store.estrazioni_salvate(), None)
        righe = dataset.righe(avvisi, episodi, dataset.verifiche(store, episodi))
    return dataset.file_dataset(righe)


@_con_lucchetto
def _cmd_esporta_dati(args) -> int:
    import json
    file = _dati_dataset()
    cartella = Path(args.cartella)
    cartella.mkdir(parents=True, exist_ok=True)
    for nome, dati in file.items():
        (cartella / nome).write_bytes(dati)
    richiami = json.loads(file["richiami.json"])["recalls"]
    print(f"dataset: {len(richiami)} richiami, {sum(r['verified'] for r in richiami)} verificati -> "
          f"{cartella.as_posix()}")
    return 0


@_con_lucchetto
def _cmd_anteprima(args) -> int:
    from .episodi import raccogli_episodi
    from .generazione import genera_episodio
    from .grafica import Grafica
    ctx = _contesto_generazione()
    if ctx is None:
        return 1
    ep = next((e for e in raccogli_episodi(ctx.avvisi, ctx.estrazioni) if e.chiave == args.chiave), None)
    if ep is None:
        print(f"ERRORE: episodio {args.chiave!r} non trovato")
        return 1
    if ep.stato == "in_attesa":
        print(f"ERRORE: episodio {args.chiave!r} non ancora letto per intero")
        return 1
    if ep.motivi:
        print(f"ATTENZIONE: episodio da controllare, l'anteprima contiene dati non verificati: {'; '.join(ep.motivi)}")
    with Grafica() as grafica:
        esito = genera_episodio(ep, ctx, ANTEPRIME, grafica, anteprima=True)
    if esito.cartella is None:
        print(f"ERRORE: {'; '.join(esito.motivi)}")
        return 1
    print(f"ANTEPRIMA {ep.chiave} -> {esito.cartella.as_posix()}")
    return 0


def _api(cfg, segreti):
    from .telegram_api import TelegramAPI
    return TelegramAPI(segreti["TELEGRAM_TOKEN"])


def _telegram_pronto():
    """Configurazione e client Telegram; None (con il messaggio già stampato) se manca la chiave."""
    from .configurazione import carica_config, carica_segreti
    cfg, segreti = carica_config(CONFIG), carica_segreti(SEGRETI)
    if not cfg.telegram:                # ALLERTA_TELEGRAM=off: nessun comando parla con il canale
        print("Telegram spento (ALLERTA_TELEGRAM=off): nessun contatto con Telegram")
        return None, None
    if not segreti.get("TELEGRAM_TOKEN"):
        print(f"ERRORE: manca TELEGRAM_TOKEN in {SEGRETI} (vedi strumenti/LEGGIMI.md)")
        return None, None
    return cfg, _api(cfg, segreti)


def _passo_telegram(cfg, api, pubblicare: bool = True) -> None:
    from datetime import datetime, timezone
    from .episodi import raccogli_episodi
    from .store import Store
    from .telegram import avvisi_funzionamento, elabora_risposte, invia_controlli, pubblica, scarti_automatici
    ora = datetime.now(timezone.utc)
    dal = _finestra(cfg)
    with Store(DB) as store:
        episodi = raccogli_episodi(store.avvisi(None), store.estrazioni_salvate(), dal)
        registro = {c["chiave"]: c for c in store.contenuti()}
        r = elabora_risposte(api, store, cfg, ora)
        s = scarti_automatici(api, store, cfg, ora)
        c = invia_controlli(api, store, cfg, episodi, CARTELLA, registro, ora)
        p = pubblica(api, store, cfg, ora) if pubblicare else 0
        avvisi_funzionamento(api, store, cfg, ora, None, [e for e in episodi if e.stato == "in_attesa"])
        senza = [k for k, v in registro.items() if v["stato"] == "pronto" and v["cartella"] and k[:10] >= dal.isoformat()
                 and Path(v["cartella"]).exists() and not (Path(v["cartella"]) / "didascalia_telegram.txt").exists()]
    print(f"risposte: {r} | scarti automatici: {s} | controlli inviati: {c} | pubblicati: {p}")
    if senza:
        print(f"ATTENZIONE: {len(senza)} episodi pronti senza didascalia Telegram (generati con modelli vecchi): "
              f"rigenera con 'allerta genera --dal {dal.isoformat()}'")


def _cmd_telegram(args) -> int:
    cfg, api = _telegram_pronto()
    if api is None:
        return 1
    if args.azione == "collega":
        from .telegram import collega
        trovate = collega(api, cfg, CONFIG, args.utente)
        for t in trovate:
            print(f"/start da chat {t['chat_id']} | @{t['username']} | {t['nome']}")
        if not trovate:
            print("Nessun /start trovato: scrivi /start a @allertaconsumatori_bot e riprova.")
        elif args.utente:
            print("Collegato." if cfg.chat_utente else f"Nessuna chat di @{args.utente.lstrip('@')}: controlla il nome.")
        return 0
    try:
        with _Lock():
            if args.azione == "aggiorna-testi":
                from .telegram import aggiorna_didascalie
                from .store import Store
                with Store(DB) as store:
                    print(f"post aggiornati: {aggiorna_didascalie(api, store, cfg)}")
                return 0
            _passo_telegram(cfg, api, pubblicare=not args.senza_pubblicare)
    except GiroInCorso as err:
        print(f"ERRORE: {err}")
        return 1
    return 0


def _rimanda_controllo(api, store, cfg, chiave: str) -> None:
    """Annulla: il controllo si rimanda subito, con foto e pulsanti, come al giro."""
    from datetime import datetime, timezone
    from .episodi import raccogli_episodi
    from .telegram import invia_controlli
    episodi = [e for e in raccogli_episodi(store.avvisi(None), store.estrazioni_salvate(), _finestra(cfg))
               if e.chiave == chiave]
    registro = {c["chiave"]: c for c in store.contenuti()}
    invia_controlli(api, store, cfg, episodi, CARTELLA, registro, datetime.now(timezone.utc))


def _cmd_risposte(args) -> int:
    """Su Azure, ogni minuto (Telegram tiene un tocco solo 150 secondi): legge una volta i tocchi sui pulsanti.
    Con un giro in corso salta il turno: le risposte le legge il giro stesso."""
    from datetime import datetime, timezone
    from .configurazione import carica_config
    from .store import Store
    from .telegram import elabora_risposte
    from .telegram_api import ErroreTelegram
    if not carica_config(CONFIG).telegram:
        print("Telegram spento: nessuna risposta letta")
        return 0
    try:
        with _Lock():
            cfg, api = _telegram_pronto()
            if api is None:
                return 1
            try:
                with Store(DB) as store:
                    n = elabora_risposte(api, store, cfg, datetime.now(timezone.utc), attesa=0,
                                         dopo_annullo=lambda chiave: _rimanda_controllo(api, store, cfg, chiave))
                    _conta_falliti("telegram:rete:risposte", False, store)
            except ErroreTelegram as err:
                if not err.incerto:            # Telegram ha risposto (token revocato, richiesta sbagliata): guasto vero
                    raise
                # rete verso Telegram giù: i tocchi restano da Telegram 150 s, si rileggono al turno dopo. L'esecuzione
                # fallisce (email di Azure) solo dopo RETE_RISPOSTE_SOGLIA turni di fila, poi una volta all'ora
                print(f"ATTENZIONE rete verso Telegram giù ({err}): si riprova al turno dopo")
                n_giu = _conta_falliti("telegram:rete:risposte", True)
                if n_giu is None:              # senza contatore non si sa da quanto: si fallisce come prima
                    return 1
                if n_giu >= RETE_RISPOSTE_SOGLIA and (n_giu - RETE_RISPOSTE_SOGLIA) % RETE_RISPOSTE_SOGLIA == 0:
                    print(f"ERRORE rete verso Telegram giù da {n_giu} turni di fila")
                    return 1
                return 0
    except GiroInCorso:
        print("giro in corso: salto il turno")
        return 0
    print(f"risposte lette: {n}")
    return 0


def _cmd_giro(args) -> int:
    from datetime import datetime
    print(f"=== giro {datetime.now():%Y-%m-%d %H:%M}")      # nel log: quali giri sono partiti e quando
    try:
        with _Lock(attesa=ATTESA_GIRO):
            return _giro()
    except GiroInCorso as err:
        print(f"ERRORE: {err}")
        return 1


def _giro() -> int:
    """Giro orario completo: scarica, legge con gpt-4.1-mini, verifica, genera, poi Telegram. Un passo che fallisce
    non ferma gli altri; si riprova al giro dopo. Tutti i passi guardano la stessa finestra della pubblicazione."""
    import traceback
    from .configurazione import carica_config
    cfg = carica_config(CONFIG)
    falliti, dal = [], _finestra(cfg)
    passi = [("prepara", lambda: _cmd_prepara(argparse.Namespace(dal=dal))),
             ("estrai", lambda: _cmd_estrai(argparse.Namespace(dal=dal, rileggi=False))),
             ("genera", lambda: _cmd_genera(argparse.Namespace(dal=dal)))]
    for nome, passo in passi:
        try:
            passo()
        except Exception as err:
            print(f"ERRORE nel passo {nome}: {type(err).__name__}: {err}")
            traceback.print_exc()
            falliti.append(f"{nome}: {type(err).__name__}: {err}")
    allarme_scarico = _conta_scarico_fallito(any(f.startswith("prepara:") for f in falliti))
    if allarme_scarico:
        print(f"ERRORE {allarme_scarico}")
    try:
        copia_giornaliera(DB, BACKUP, date.today())
    except Exception as err:                   # una copia mancata non ferma il giro: si riprova al giro dopo
        print(f"ERRORE copia giornaliera dell'archivio: {type(err).__name__}: {err}")
    esito = _giro_telegram(cfg, falliti, len(passi), allarme_scarico)
    allarme_dataset = _passo_dataset(cfg)
    if allarme_dataset:
        print(f"ERRORE {allarme_dataset}")
        if cfg.telegram and cfg.chat_utente is not None:
            # limite accettato: può essere assorbito dal filtro di 24 ore di avviso:giro (come lo scarico); l'uscita 1 manda comunque l'email di Azure
            _avvisa_giro_fallito([allarme_dataset])
        esito = 1
    return esito


def _giro_telegram(cfg, falliti: list[str], n_passi: int, allarme_scarico: str | None) -> int:
    if not cfg.telegram:                       # ALLERTA_TELEGRAM=off: mai parlare con Telegram
        print("Telegram spento: passo saltato")
        return 1 if len(falliti) == n_passi or allarme_scarico else 0   # senza Telegram resta l'esito del lavoro
    if cfg.chat_utente is None:                # senza la chat i controlli e gli avvisi non arrivano a nessuno
        print("ERRORE: manca la chat dell'amministratore (ALLERTA_TELEGRAM_ADMIN_CHAT su Azure, "
              "oppure 'allerta telegram collega' in locale)")
        return 1
    from .telegram_api import ErroreTelegram
    try:
        cfg_t, api = _telegram_pronto()
        if api is None:
            return 1
        _passo_telegram(cfg_t, api)
    except ErroreTelegram as err:
        if not err.incerto:
            return _telegram_fallito(err, falliti)
        # rete verso Telegram giù (cade 1-6 volte al giorno per un minuto): il passo riparte da capo al giro dopo.
        # Allarme ed esecuzione fallita solo dopo RETE_GIRO_SOGLIA giri di fila, poi una volta al giorno
        print(f"ATTENZIONE rete verso Telegram giù ({err}): si riprova al giro dopo")
        n = _conta_falliti("telegram:rete:giro", True)
        if n is None:                          # senza contatore non si sa da quanto: si fallisce come prima
            return _telegram_fallito(err, falliti)
        if n >= RETE_GIRO_SOGLIA and (n - RETE_GIRO_SOGLIA) % 24 == 0:
            print(f"ERRORE rete verso Telegram giù da {n} giri di fila")
            falliti.append(f"rete verso Telegram giù da {n} giri di fila")
            _avvisa_giro_fallito(falliti)
            return 1
    except Exception as err:
        return _telegram_fallito(err, falliti)
    else:
        _conta_falliti("telegram:rete:giro", False)
        _conta_falliti("telegram:rete:risposte", False)   # il giro ha appena letto i tocchi: la rete c'è
    if len(falliti) == n_passi:
        _avvisa_giro_fallito(falliti)
    elif allarme_scarico:
        _avvisa_giro_fallito([allarme_scarico])
    return 1 if allarme_scarico else 0   # su Azure un'esecuzione fallita manda l'email di avviso


def _telegram_fallito(err: Exception, falliti: list[str]) -> int:
    print(f"ERRORE nel passo telegram: {type(err).__name__}: {err}")
    falliti.append(f"telegram: {type(err).__name__}")
    _avvisa_giro_fallito(falliti)
    return 1


def _conta_falliti(chiave: str, fallito: bool, store=None) -> int | None:
    """Contatore dei fallimenti di fila nella tabella kv: +1 se fallito, 0 altrimenti (scritto solo se cambia).
    Usa lo store già aperto se c'è. Restituisce il nuovo valore; None se il db non risponde (il contatore non deve
    mai fermare il lavoro)."""
    from contextlib import nullcontext
    from .store import Store
    try:
        with (nullcontext(store) if store is not None else Store(DB)) as s:
            vecchio = s.kv_leggi(chiave)
            n = int(vecchio or 0) + 1 if fallito else 0
            if vecchio != str(n):
                s.kv_scrivi(chiave, str(n))
    except Exception as err:
        print(f"ERRORE contatore {chiave}: {type(err).__name__}")
        return None
    return n


def _conta_scarico_fallito(fallito: bool) -> str | None:
    """Conta i giri di fila in cui lo scaricamento dal Ministero fallisce. Gli altri passi vanno avanti e il giro
    sembra riuscito: al giro numero SCARICO_SOGLIA, e poi una volta al giorno, restituisce il testo dell'allarme
    (il giro esce con 1, così su Azure parte l'email). Dal 4 al 13/12/2026 il guasto è rimasto muto per 9 giorni."""
    n = _conta_falliti("scarico:falliti", fallito)
    if n and n >= SCARICO_SOGLIA and (n - SCARICO_SOGLIA) % 24 == 0:
        return f"scaricamento dal Ministero fallito da {n} giri di fila"
    return None


def _passo_dataset(cfg) -> str | None:
    """Invia il dataset aperto al repository dei dati. Non ferma mai il giro e non cambia l'esito degli altri passi:
    restituisce il testo dell'allarme solo al DATASET_SOGLIA-esimo fallimento di fila (poi ogni 24 giri)."""
    if not cfg.dataset:          # con ALLERTA_DATASET=off il contatore resta fermo (non si azzera): scelta voluta
        return None
    fallito = False
    try:
        from .configurazione import carica_segreti
        from .github_dati import RepoDati
        token = carica_segreti(SEGRETI).get("ALLERTA_DATASET_TOKEN")
        if not token or not cfg.dataset_repo:
            raise ValueError("mancano ALLERTA_DATASET_TOKEN o ALLERTA_DATASET_REPO")
        fatto = RepoDati(token, cfg.dataset_repo).aggiorna(_dati_dataset(), "Aggiornamento dei richiami")
        print("dataset: aggiornato" if fatto else "dataset: invariato")
    except Exception as err:
        fallito = True
        print(f"ERRORE nel passo dataset: {type(err).__name__}: {err}")
    return _conta_dataset_fallito(fallito)


def _conta_dataset_fallito(fallito: bool) -> str | None:
    """Come _conta_scarico_fallito, per l'invio del dataset (chiave kv dataset:falliti)."""
    n = _conta_falliti("dataset:falliti", fallito)
    if n and n >= DATASET_SOGLIA and (n - DATASET_SOGLIA) % 24 == 0:
        return f"invio del dataset fallito da {n} giri di fila"
    return None


def _avvisa_giro_fallito(falliti: list[str]) -> None:
    from datetime import datetime, timezone
    from .store import Store
    from .telegram import avvisi_funzionamento
    try:
        cfg, api = _telegram_pronto()
        if api is not None:
            with Store(DB) as store:
                avvisi_funzionamento(api, store, cfg, datetime.now(timezone.utc), "; ".join(falliti), [])
    except Exception as err:            # anche Telegram è giù: resta solo il log
        print(f"ERRORE avviso di giro fallito: {type(err).__name__}")


def _configura_output() -> None:
    for flusso in (sys.stdout, sys.stderr):
        if hasattr(flusso, "reconfigure"):
            flusso.reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    _configura_output()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser(prog="allerta")
    sub = p.add_subparsers(dest="cmd", required=True)

    def comando(nome, func, aiuto, dal=False):
        c = sub.add_parser(nome, help=aiuto)
        if dal:
            c.add_argument("--dal", type=date.fromisoformat, default=_dal_default())
        c.set_defaults(func=func)
        return c

    comando("prepara", _cmd_prepara, "scarica archivio, PDF e immagini", dal=True)
    comando("estrai", _cmd_estrai, "legge i moduli con gpt-4.1-mini, verifica sui PDF e salva le estrazioni", dal=True)
    comando("mostra", _cmd_mostra, "elenca gli avvisi registrati", dal=True)
    comando("prepara-golden", _cmd_prepara_golden, "scarica N richiami recenti e crea il CSV da compilare").add_argument(
        "--n", type=int, default=30)
    comando("valuta", _cmd_valuta, "confronta lettura+verifica con il golden set").add_argument(
        "golden", nargs="?", default="golden/golden.csv")
    comando("schede", _cmd_schede, "elenca le schede e i motivi che nessuna scheda riconosce")
    comando("approfondisci", _cmd_approfondisci, "mostra schede e statistiche per le estrazioni salvate").add_argument(
        "--dal", type=date.fromisoformat, default=None)
    comando("genera", _cmd_genera, "genera card e testi degli episodi pronti", dal=True)
    t = comando("telegram", _cmd_telegram, "risposte, controlli e pubblicazione sul canale Telegram")
    t.add_argument("azione", nargs="?", choices=["collega", "aggiorna-testi"], default=None,
                   help="collega: salva la chat dell'utente; aggiorna-testi: riscrive i post già usciti")
    t.add_argument("--utente", default=None, help="username Telegram da collegare (con 'collega')")
    t.add_argument("--senza-pubblicare", action="store_true",
                   help="risposte e controlli all'utente, ma niente post nel canale (prova)")
    comando("giro", _cmd_giro, "giro orario completo: prepara, estrai con gpt-4.1-mini, genera, Telegram")
    comando("risposte", _cmd_risposte, "legge una volta i tocchi sui pulsanti del bot (lavoro ogni minuto su Azure)")
    comando("da-controllare", _cmd_da_controllare, "elenca gli episodi da controllare con i motivi")
    comando("anteprima", _cmd_anteprima, "genera un episodio in anteprime/, anche con schede non revisionate"
            ).add_argument("chiave")
    comando("esporta-dati", _cmd_esporta_dati, "scrive il dataset aperto (richiami.json e richiami.csv)"
            ).add_argument("--cartella", default=(USCITE / "dataset").as_posix())
    if argv is None and len(sys.argv) == 1:
        # esecuzione singola su Azure (infra/command.ps1): gli argomenti arrivano in ALLERTA_ARGS, perché
        # "az containerapp job start --args" scambia "--dal" per una sua opzione
        import os
        import shlex
        argv = shlex.split(os.environ.get("ALLERTA_ARGS", "")) or None
    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
