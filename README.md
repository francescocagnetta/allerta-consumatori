# Allerta Consumatori

[![test](https://github.com/francescocagnetta/allerta-consumatori/actions/workflows/test.yml/badge.svg)](https://github.com/francescocagnetta/allerta-consumatori/actions/workflows/test.yml)

*[English below](#english)*

Pubblica in automatico, entro poche ore, ogni **richiamo alimentare** diffuso dal Ministero della Salute, con i dati
esatti (marca, prodotto, lotto, scadenza, motivo, cosa fare) e una breve scheda sull'agente di rischio:
contaminazioni da *Listeria* o *Salmonella*, micotossine, allergeni non dichiarati, corpi estranei e altro.

Canale Telegram: **[t.me/allertaconsumatori](https://t.me/allertaconsumatori)**

## Perché

Gli avvisi di richiamo escono sul sito del Ministero, ma quasi nessuno li va a cercare. Allerta Consumatori li porta
dove le persone li vedono, in una forma che si legge in pochi secondi e si gira ai propri cari.

## Principi

1. **Nessun dato sbagliato.** Lotto e scadenza devono sempre corrispondere alla fonte. Il modello di AI legge il
   modulo, ma ogni valore viene poi **verificato dal programma sul testo del PDF ufficiale**; se qualcosa non torna,
   il richiamo non esce da solo e passa a un controllo umano (Conferma / Scarta dal bot).
2. **Allerta, non allarme.** Toni misurati, nessuna parola allarmistica (c'è un elenco di parole vietate controllato
   in automatico), e ogni avviso dice sempre cosa fare.
3. **Solo dati verificabili.** I campi dell'avviso sono copiati dalla fonte, non scritti dall'AI. Gli approfondimenti
   vengono da [schede](schede/) scritte e riviste una volta, con le fonti citate.
4. **Fonte sempre citata**, con il link all'avviso ufficiale.

## Come funziona

Ogni ora un "giro" esegue:

1. `prepara`: scarica l'archivio dei richiami (con Playwright), i moduli PDF e le immagini delle pagine;
2. `estrai`: `gpt-4.1-mini` su Azure OpenAI legge i campi dalle immagini del modulo; poi il programma verifica ogni
   valore sul testo del PDF e decide se il richiamo è *pronto* o *da controllare*;
3. `genera`: crea le card (immagini) e i testi per ogni episodio;
4. `telegram`: pubblica i richiami pronti, manda all'amministratore quelli da controllare (pulsanti Conferma / Scarta)
   e avvisa se qualcosa non funziona; ogni giorno copia di sicurezza dell'archivio.

Il giro è un lavoro di Azure Container Apps pianificato ogni ora (`allerta giro`); un secondo lavoro, ogni minuto,
legge i tocchi sui pulsanti del bot (`allerta risposte`). Un solo giro alla volta: mentre lavora esiste `dati/giro.lock`.
Se lo scaricamento dal Ministero fallisce per 3 giri di fila parte un allarme.

La qualità della lettura si misura su un insieme di riferimento compilato a mano ([`golden/`](golden/)) con
`allerta valuta` (serve l'endpoint di Azure OpenAI: `ai_endpoint` in `config/allerta.json` o `ALLERTA_AI_ENDPOINT`, con
`az login`).

## Comandi

`allerta --help` li elenca. In breve:

| Comando | Cosa fa |
|---|---|
| `giro` | giro orario completo: prepara, estrai, genera, Telegram |
| `risposte` | legge una volta i tocchi sui pulsanti del bot |
| `prepara`, `estrai`, `genera` | i singoli passi del giro |
| `telegram` | risposte, controlli e pubblicazione; `telegram collega` salva la tua chat, `telegram aggiorna-testi` riscrive i post già usciti |
| `mostra`, `schede`, `approfondisci`, `da-controllare`, `anteprima` | strumenti di consultazione e di prova (`anteprima` genera un episodio in `anteprime/`) |
| `prepara-golden`, `valuta` | creano e misurano il golden set |

## Avvio rapido

Serve Python 3.12 o più recente.

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"      # su Linux/macOS: .venv/bin/python
.venv/Scripts/python -m playwright install chromium
.venv/Scripts/python -m pytest                       # i test che usano la rete sono esclusi (-m live per lanciarli)
.venv/Scripts/python -m allerta --help
```

Configurazione: [`config/allerta.json`](config/allerta.json) (non segreta) e `config/segreti.env` (esclusa da git) con
`TELEGRAM_TOKEN=...`. La chat dell'amministratore (dove arrivano controlli e allarmi) si collega in locale con
`allerta telegram collega`; su Azure arriva dal segreto dei lavori come `ALLERTA_TELEGRAM_ADMIN_CHAT`.

- **Telegram:** chiave del bot e collegamento della chat in [`strumenti/LEGGIMI.md`](strumenti/LEGGIMI.md).
- **Azure:** Bicep e script in [`infra/`](infra/) (Container Apps Jobs a consumo, Azure Files, Azure OpenAI);
  costi stimati in [`infra/COSTS.md`](infra/COSTS.md).

## Dati aperti / Open data

I richiami sono pubblicati anche come dati aperti (CC BY 4.0) nel repository
[allerta-consumatori-dati](https://github.com/francescocagnetta/allerta-consumatori-dati). Per precisione, lotti e
date di scadenza compaiono solo quando sono stati verificati sul PDF ufficiale; altrimenti il campo resta vuoto.

Recalls are also published as open data (CC BY 4.0) in
[allerta-consumatori-dati](https://github.com/francescocagnetta/allerta-consumatori-dati). Lots and expiry dates are
included only when verified against the official PDF; otherwise the field is left empty.

## Avvertenza

Progetto indipendente, **non affiliato al Ministero della Salute**. In caso di differenze fa fede sempre l'avviso
ufficiale pubblicato su [salute.gov.it](https://www.salute.gov.it/).

## Licenza

Codice: [GNU AGPL-3.0](LICENSE). Chi usa questo codice per offrire un servizio in rete deve rendere disponibile il
proprio codice sorgente modificato. I font in [`fonts/`](fonts/) hanno la propria licenza SIL OFL 1.1.

---

## English

**Allerta Consumatori** ("Consumer Alert") automatically publishes every **food recall** issued by the Italian Ministry
of Health, within a few hours, with the exact data (brand, product, lot, best-before date, reason, what to do) and a
short explainer on the hazard: *Listeria* or *Salmonella* contamination, mycotoxins, undeclared allergens, foreign
bodies and more. Posts are in Italian, on the Telegram channel [t.me/allertaconsumatori](https://t.me/allertaconsumatori).

**Accuracy first.** A vision model reads each recall form, then the program **verifies every value against the text of
the official PDF**. Anything that does not match is held back for a human check (Confirm / Discard buttons in a private
Telegram bot) instead of being published. Extraction quality is measured against a hand-labelled golden set
(`allerta valuta`). Explainers come from reviewed hazard sheets in [`schede/`](schede/), with sources.

**Stack:** Python, Playwright, pypdf/pypdfium2, Pillow; Azure OpenAI `gpt-4.1-mini` for reading; Telegram Bot API;
two Azure Container Apps Jobs (an hourly run and a per-minute reader of button taps; Bicep in [`infra/`](infra/)).
The code and docs are in Italian.

**Quick start:** see the commands above (`pip install -e ".[dev]"`, `pytest`, `python -m allerta --help`).

Independent project, not affiliated with the Italian Ministry of Health; the official notice always prevails.
Licensed under the [GNU AGPL-3.0](LICENSE).
