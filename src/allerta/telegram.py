"""Bot Telegram: controlli all'utente (conferma o scarto) e pubblicazione nel canale (spec, sezione 13).
Funzioni chiamate dal giro orario; nessun processo sempre attivo."""
import hashlib
import json
import re
import time
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .configurazione import Config, salva_config
from .episodi import Episodio
from .generazione import DATI, impronta_dati
from .telegram_api import ErroreTelegram
from .testi import avvertenze, lotti, motivo, scadenze, scadenze_mostrate


def codice_chiave(chiave: str) -> str:
    """Codice corto per i pulsanti: Telegram accetta al massimo 64 byte di dati per pulsante."""
    return hashlib.sha1(chiave.encode()).hexdigest()[:16]


def _nella_finestra(giorno: date, cfg: Config, ora: datetime) -> bool:
    return giorno >= date.fromisoformat(cfg.pubblica_dal) and giorno >= (ora.date() - timedelta(days=cfg.giorni_max))


def _iso(t: str) -> datetime:
    return datetime.fromisoformat(t)


# ---------------- controlli ----------------
def conferma_possibile(ep: Episodio, motivi_extra=()) -> bool:
    """Conferma = "i valori letti corrispondono alla foto": solo quando il problema sono valori da verificare."""
    if ep.stato != "da_controllare" or motivi_extra:
        return False
    if any("diversi" in m for m in ep.motivi):
        return False
    for p in ep.prodotti:
        r = p.richiamo or {}
        if not r or r.get("incompleto"):
            return False
        # nessuna scadenza va bene (ortaggi freschi: casella vuota nel modulo, lo dice il controllo); una illeggibile no
        if not lotti(p) or not all(v for v in lotti(p) + scadenze(p)):
            return False
        if not ((r.get("motivo") or {}).get("valore") and (r.get("avvertenze") or {}).get("valore")):
            return False
    return True


MAX_CONTROLLO = 3900          # Telegram accetta messaggi fino a 4.096 caratteri


def _corto(testo: str, n: int = 600) -> str:
    return testo if len(testo) <= n else testo[: n - 1] + "…"


def testo_controllo(ep: Episodio, motivi: list[str], conferma: bool) -> str:
    coda = ["", f"Motivo: {_corto(motivo(ep) or '?')}", f"Avvertenze: {_corto(avvertenze(ep) or '?')}", "",
            f"Cosa controllare: {_corto('; '.join(motivi))}", "",
            "Conferma solo se i valori corrispondono al modulo nelle foto." if conferma
            else "Questo richiamo non si può confermare: si può solo scartare."]
    righe = [f"🔎 Da controllare: {ep.marca} ({ep.data.strftime('%d/%m/%Y')})", ""]
    spazio = MAX_CONTROLLO - len("\n".join(righe + coda)) - 40
    for i, p in enumerate(ep.prodotti):
        r = p.richiamo or {}
        ll = ", ".join(v or "?" for v in lotti(p)) if r else "?"
        ss = ", ".join(scadenze_mostrate(p)) if r else "?"
        riga = _corto(f"• {p.titolo} – lotto {ll} – scadenza {ss}")
        if len(riga) + 1 > spazio:
            righe.append(f"… e altri {len(ep.prodotti) - i} prodotti (vedi le foto)")
            break
        righe.append(riga)
        spazio -= len(riga) + 1
    return "\n".join(righe + coda)


def _etichetta(ep: Episodio) -> str:
    altri = f" e altri {len(ep.prodotti) - 1}" if len(ep.prodotti) > 1 else ""
    return f"{ep.marca} – {ep.prodotti[0].titolo}{altri} ({ep.data.strftime('%d/%m')})"


def _chiudi(api, store, cfg: Config, chiave: str, messaggio_id: int | None, esito: str, annulla: bool = False) -> None:
    """Controllo deciso o superato: via le foto del modulo, il messaggio diventa una riga (chat pulita, resta il registro).
    Una decisione tiene il pulsante Annulla, per un tocco sbagliato."""
    info = json.loads(store.kv_leggi(f"controllo:{chiave}") or "{}")
    for f in info.get("foto", []):
        _prova(api.delete_message, cfg.chat_utente, f)
    if messaggio_id:
        pulsanti = [("↩️ Annulla", f"u:{codice_chiave(chiave)}")] if annulla else None
        _prova(api.edit_message_text, cfg.chat_utente, messaggio_id, f"{esito}: {info.get('etichetta') or chiave}", pulsanti)
    store.kv_scrivi(f"controllo:{chiave}", json.dumps({**info, "foto": []}, ensure_ascii=False))


def _prova(azione, *args) -> bool:
    """Chiamata a Telegram il cui fallimento non deve fermare il giro (es. risposta a un tocco ormai scaduto)."""
    try:
        azione(*args)
        return True
    except ErroreTelegram as err:
        print(f"ATTENZIONE Telegram: {err}")
        return False


def invia_controlli(api, store, cfg: Config, episodi: list[Episodio], cartella_avvisi: Path,
                    registro: dict[str, dict], ora: datetime, sleep=time.sleep) -> int:
    """Manda all'utente gli episodi da controllare (nei dati o bloccati in generazione) non ancora inviati
    con questa impronta. Un'impronta nuova (dati cambiati) si rivaluta, anche dopo uno scarto."""
    if not cfg.chat_utente:
        return 0
    for c in store.controlli("inviato"):
        if (registro.get(c["chiave"]) or {}).get("stato") == "pronto":
            # diventato pronto senza decisione (es. ora la card ci sta): il controllo aperto non serve più
            _chiudi(api, store, cfg, c["chiave"], c["messaggio_id"], "✅ Non serve più: è pronto ed esce nel canale")
            store.salva_controllo(c["chiave"], c["impronta"], "risolto", c["messaggio_id"])
    inviati = 0
    for ep in episodi:
        reg = registro.get(ep.chiave) or {}
        imp = impronta_dati(ep)
        gia = store.controllo(ep.chiave)
        # confermato dall'utente per questi dati: per la generazione è pronto (cli genera)
        confermato = bool(gia and gia["stato"] == "confermato" and gia["impronta"] == imp)
        # motivi propri della generazione (es. didascalia troppo lunga): contano solo per un episodio pronto nei dati
        # o confermato; per uno da controllare il registro ripete i motivi dei dati, magari con un nome del prodotto
        # ormai vecchio (e le righe dei dati hanno l'impronta con il prefisso DATI)
        motivi_extra = ([m for m in reg.get("motivi", []) if m not in ep.motivi]
                        if reg.get("stato") == "da_controllare" and not str(reg.get("impronta", "")).startswith(DATI)
                        and (ep.stato == "pronto" or confermato) else [])
        if not (ep.stato == "da_controllare" or (ep.stato == "pronto" and motivi_extra)):
            continue
        if not _nella_finestra(ep.data, cfg, ora):
            continue
        # già mandato con questi dati; ma un confermato bloccato in generazione lo si dice (prima restava in silenzio:
        # La Quercia, Salumi Emmedue, Latteria Chiuro, dal 26/10 al 14/11/2026)
        if gia and gia["impronta"] == imp and not (confermato and motivi_extra):
            continue
        conferma = conferma_possibile(ep if ep.stato == "da_controllare" else replace(ep, stato="pronto"), motivi_extra)
        pagine = [f for p in ep.prodotti for e in p.avvisi for f in sorted(cartella_avvisi.glob(f"{e.slug}_p*.jpg"))][:10]
        try:      # un controllo che non parte non ferma gli altri: si riprova al giro dopo
            if gia and gia["stato"] == "inviato":
                # il vecchio messaggio perde i pulsanti: i suoi dati non valgono più
                _chiudi(api, store, cfg, ep.chiave, gia["messaggio_id"], "↩️ Superato (dati cambiati, arriva un nuovo controllo)")
            foto = []
            if len(pagine) == 1:
                foto = [api.send_photo(cfg.chat_utente, pagine[0], None, False)]
            elif pagine:
                foto = api.send_media_group(cfg.chat_utente, pagine, None, False)
            codice = codice_chiave(ep.chiave)
            pulsanti = ([("Conferma", f"c:{codice}")] if conferma else []) + [("Scarta", f"s:{codice}")]
            motivi = motivi_extra if confermato else [*ep.motivi, *motivi_extra]   # i dati li hai già confermati
            mid = api.send_message(cfg.chat_utente, testo_controllo(ep, motivi, conferma), pulsanti)
        except ErroreTelegram as err:
            print(f"ERRORE controllo {ep.chiave}: {err} (si riprova al prossimo giro)")
            continue
        store.salva_controllo(ep.chiave, imp, "inviato", mid)
        store.kv_scrivi(f"controllo:{ep.chiave}", json.dumps({"foto": foto, "etichetta": _etichetta(ep)}, ensure_ascii=False))
        inviati += 1
        sleep(cfg.pausa_secondi)
    return inviati


def elabora_risposte(api, store, cfg: Config, ora: datetime, attesa: int = 0, dopo_annullo=None) -> int:
    """Legge i tocchi sui pulsanti. Solo la chat dell'utente decide; ogni decisione vale una volta, salvo Annulla
    finché il richiamo non è uscito nel canale. dopo_annullo(chiave): rimanda subito il controllo (comando
    risposte); nel giro orario lo rimanda invia_controlli, che viene dopo."""
    offset = store.kv_leggi("tg_offset")
    aggiornamenti = api.get_updates(int(offset) if offset else None, attesa)
    # codice → chiave; lo stato si rilegge a ogni tocco: con il lavoro ogni minuto (Azure) "Conferma" e "Annulla"
    # arrivano spesso nello stesso blocco, e l'Annulla deve vedere il controllo già confermato
    per_codice = {codice_chiave(c["chiave"]): c["chiave"] for c in store.controlli()}
    decisioni = 0
    for u in aggiornamenti:
        store.kv_scrivi("tg_offset", str(u["update_id"] + 1))
        cb = u.get("callback_query")
        if not cb:
            continue
        msg = cb.get("message") or {}
        chat = (msg.get("chat") or {}).get("id")
        if cfg.chat_utente is None or (cb.get("from") or {}).get("id") != cfg.chat_utente or chat != cfg.chat_utente:
            _prova(api.answer_callback_query, cb["id"], "Non autorizzato")
            continue
        azione, _, codice = (cb.get("data") or "").partition(":")
        ctrl = store.controllo(per_codice[codice]) if codice in per_codice else None
        if not ctrl or azione not in ("c", "s", "u"):
            _prova(api.answer_callback_query, cb["id"], "Controllo non trovato")
            continue
        if msg.get("message_id") != ctrl["messaggio_id"]:
            # tocco su un controllo vecchio: i dati sono cambiati dopo, vale solo l'ultimo messaggio
            _prova(api.answer_callback_query, cb["id"], "Superato: usa il controllo più recente")
            continue
        if azione == "u":
            if ctrl["stato"] not in ("confermato", "scartato", "scartato_auto"):
                _prova(api.answer_callback_query, cb["id"], "Niente da annullare")
            elif store.pubblicazione(ctrl["chiave"]):
                _prova(api.answer_callback_query, cb["id"], "Già pubblicato: non si può annullare")
            else:
                info = json.loads(store.kv_leggi(f"controllo:{ctrl['chiave']}") or "{}")
                store.elimina_controllo(ctrl["chiave"])
                _prova(api.edit_message_text, chat, ctrl["messaggio_id"],
                       f"↩️ Annullato: {info.get('etichetta') or ctrl['chiave']}. Te lo rimando qui sotto.")
                _prova(api.answer_callback_query, cb["id"], "Annullato: te lo rimando")
                if dopo_annullo:
                    dopo_annullo(ctrl["chiave"])
                decisioni += 1
            continue
        if ctrl["stato"] != "inviato":
            _prova(api.answer_callback_query, cb["id"], "Già deciso")
            continue
        stato = "confermato" if azione == "c" else "scartato"
        store.salva_controllo(ctrl["chiave"], ctrl["impronta"], stato, ctrl["messaggio_id"])
        _chiudi(api, store, cfg, ctrl["chiave"], ctrl["messaggio_id"],
                "✅ Confermato (esce al prossimo giro)" if stato == "confermato" else "❌ Scartato", annulla=True)
        _prova(api.answer_callback_query, cb["id"], "Confermato" if stato == "confermato" else "Scartato")
        decisioni += 1
    return decisioni


def scarti_automatici(api, store, cfg: Config, ora: datetime) -> int:
    scartati = 0
    for c in store.controlli("inviato"):
        if ora - _iso(c["inviato_il"]) >= timedelta(hours=cfg.ore_scarto):
            store.salva_controllo(c["chiave"], c["impronta"], "scartato_auto", c["messaggio_id"])
            if cfg.chat_utente:
                _chiudi(api, store, cfg, c["chiave"], c["messaggio_id"],
                        f"⏱️ Scartato in automatico dopo {cfg.ore_scarto} ore senza risposta", annulla=True)
            scartati += 1
    return scartati


def collega(api, cfg: Config, percorso_config: Path, utente: str | None) -> list[dict]:
    """Chat private che hanno scritto /start al bot; salva quella dell'utente indicato."""
    trovate = []
    for u in api.get_updates(None):
        m = u.get("message") or {}
        if (m.get("text") or "").strip().startswith("/start") and (m.get("chat") or {}).get("type") == "private":
            da = m.get("from") or {}
            trovate.append({"chat_id": m["chat"]["id"], "username": da.get("username") or "", "nome": da.get("first_name") or ""})
    if utente:
        nome = utente.lstrip("@").lower()
        scelta = next((t for t in trovate if t["username"].lower() == nome), None)
        if scelta:
            cfg.chat_utente = scelta["chat_id"]
            salva_config(cfg, percorso_config)
            api.send_message(scelta["chat_id"], "Collegato: riceverai qui i richiami da controllare.")
    return trovate


# ---------------- pubblicazione nel canale ----------------
ROMA = ZoneInfo("Europe/Rome")


def silenzioso(ora: datetime, cfg: Config) -> bool:
    """Dalle 22 alle 7, ora italiana (con l'ora legale), il post arriva senza notifica sonora."""
    h = ora.astimezone(ROMA).hour
    return h >= cfg.silenzio_dalle or h < cfg.silenzio_alle


def immagini_album(cartella: Path) -> list[Path]:
    card = [cartella / n for n in ("card_1_avviso.png", "card_2_approfondimento.png") if (cartella / n).exists()]
    elenco = sorted(cartella.glob("elenco_*.png"), key=lambda p: int(re.search(r"(\d+)", p.stem).group(1)))
    return card + elenco


def pubblica(api, store, cfg: Config, ora: datetime, sleep=time.sleep) -> int:
    """Pubblica in ordine di data gli episodi pronti non ancora usciti. Un errore di Telegram ferma il giro
    (si riprende al successivo, senza saltare l'ordine né pubblicare due volte)."""
    pronti = []
    for c in store.contenuti():
        if c["stato"] != "pronto" or not c["cartella"]:
            continue
        cartella = Path(c["cartella"])
        try:
            giorno = date.fromisoformat(c["chiave"][:10])
        except ValueError:
            continue
        if not _nella_finestra(giorno, cfg, ora) or not (cartella / "didascalia_telegram.txt").exists():
            continue
        fatta = store.pubblicazione(c["chiave"])
        if fatta:
            if fatta["impronta"] != c["impronta"] and store.kv_leggi(f"cambiato:{c['chiave']}") != c["impronta"]:
                if cfg.chat_utente:
                    api.send_message(cfg.chat_utente, f"ℹ️ {c['chiave']} è cambiato dopo la pubblicazione: "
                                                      "non è stato ripubblicato.")
                store.kv_scrivi(f"cambiato:{c['chiave']}", c["impronta"])
            continue
        if store.kv_leggi(f"in_corso:{c['chiave']}"):
            # un invio partito e mai registrato (giro interrotto, nessuna risposta): forse è già nel canale.
            # Meglio un post mancante che uno doppio: si registra senza ripubblicare e si avvisa l'utente.
            store.salva_pubblicazione(c["chiave"], c["impronta"], cfg.canale, [])
            if cfg.chat_utente:
                _prova(api.send_message, cfg.chat_utente, f"⚠️ La pubblicazione di {c['chiave']} si è interrotta: "
                                                          "controlla il canale. Non la ripubblico in automatico.")
            continue
        pronti.append((giorno, c["chiave"], c, cartella))
    pubblicati = 0
    for _, chiave, c, cartella in sorted(pronti, key=lambda x: (x[0], x[1])):
        foto = immagini_album(cartella)
        if not foto:
            continue
        didascalia = (cartella / "didascalia_telegram.txt").read_text(encoding="utf-8")
        zitto = silenzioso(ora, cfg)
        store.kv_scrivi(f"in_corso:{chiave}", c["impronta"])
        try:
            if len(foto) == 1:
                ids = [api.send_photo(cfg.canale, foto[0], didascalia, zitto, formato="HTML")]
            else:
                ids = api.send_media_group(cfg.canale, foto, didascalia, zitto, formato="HTML")
        except ErroreTelegram as err:
            if not err.incerto:            # Telegram ha risposto di no: il post non c'è, si riprova
                store.kv_scrivi(f"in_corso:{chiave}", "")
            print(f"ERRORE pubblicazione {chiave}: {err} (si riprova al prossimo giro)")
            break
        store.salva_pubblicazione(chiave, c["impronta"], cfg.canale, ids)
        pubblicati += 1
        sleep(cfg.pausa_secondi)
    return pubblicati


def aggiorna_didascalie(api, store, cfg: Config, sleep=time.sleep) -> int:
    """Riscrive nel canale il testo dei post già usciti la cui didascalia è cambiata (es. nuovo formato).
    Solo su richiesta ("allerta telegram aggiorna-testi"): le card restano quelle pubblicate."""
    aggiornati = 0
    for c in store.contenuti():
        fatta = store.pubblicazione(c["chiave"])
        if c["stato"] != "pronto" or not c["cartella"] or not fatta or not fatta["messaggi"]:
            continue                       # senza id (invio interrotto) non si sa quale messaggio modificare
        file = Path(c["cartella"]) / "didascalia_telegram.txt"
        if fatta["impronta"] == c["impronta"] or not file.exists():
            continue
        try:
            api.edit_message_caption(fatta["canale"], fatta["messaggi"][0], file.read_text(encoding="utf-8"))
        except ErroreTelegram as err:
            if "not modified" not in err.descrizione:
                print(f"ERRORE aggiornamento {c['chiave']}: {err} (si riprova la prossima volta)")
                continue
        store.salva_pubblicazione(c["chiave"], c["impronta"], fatta["canale"], fatta["messaggi"])
        aggiornati += 1
        sleep(cfg.pausa_secondi)
    return aggiornati


# ---------------- avvisi di funzionamento ----------------
def _passate(store, chiave: str, ora: datetime, ore: int) -> bool:
    ultimo = store.kv_leggi(chiave)
    return ultimo is None or ora - _iso(ultimo) >= timedelta(hours=ore)


def avvisi_funzionamento(api, store, cfg: Config, ora: datetime, giro_fallito: str | None,
                         in_attesa: list[Episodio]) -> int:
    """Un messaggio all'utente (senza pulsanti) se il giro fallisce o un episodio resta in attesa oltre 24 ore;
    lo stesso avviso non si ripete prima di altre 24 ore."""
    if not cfg.chat_utente:
        return 0
    inviati = 0
    if giro_fallito and _passate(store, "avviso:giro", ora, 24):
        api.send_message(cfg.chat_utente, f"⚠️ Il giro orario non è riuscito: {giro_fallito}")
        store.kv_scrivi("avviso:giro", ora.isoformat())
        inviati += 1
    bloccati = []
    for ep in in_attesa:
        visto = store.kv_leggi(f"attesa:{ep.chiave}")
        if visto is None:
            store.kv_scrivi(f"attesa:{ep.chiave}", ora.isoformat())
        elif ora - _iso(visto) >= timedelta(hours=24):
            bloccati.append(ep.chiave)
    if bloccati and _passate(store, "avviso:attesa", ora, 24):
        api.send_message(cfg.chat_utente, "⏳ Non riesco a leggere o scaricare da oltre 24 ore: " + ", ".join(bloccati))
        store.kv_scrivi("avviso:attesa", ora.isoformat())
        inviati += 1
    return inviati
