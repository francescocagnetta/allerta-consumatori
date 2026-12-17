# Telegram e giro orario

## Chiave del bot

Crea `config/segreti.env` (escluso da git) con questa riga (e, per il deploy su Azure, anche la seconda):

```
TELEGRAM_TOKEN=<la chiave data da @BotFather>
TELEGRAM_ADMIN_CHAT=<numero della chat dell'amministratore, serve per il deploy su Azure>
```

Non incollare mai la chiave in chat, nei messaggi o nei file versionati. Su Azure la chiave arriva ai lavori come
segreto di Container Apps (variabile `TELEGRAM_TOKEN`), non da file.

## Dati aperti

Il giro può pubblicare i richiami come dati aperti nel repository `francescocagnetta/allerta-consumatori-dati`.
Serve un token GitHub a grana fine, creato su GitHub in Settings > Developer settings > Personal access tokens >
Fine-grained tokens:

- Repository access: solo `allerta-consumatori-dati` (Only select repositories);
- Permissions > Repository permissions: Contents = Read and write (nient'altro);
- Expiration: 1 anno (rinnovarlo prima della scadenza: se scade il giro continua, ma i dati non si aggiornano).

Mettilo in `config/segreti.env` (escluso da git) con questa riga:

```
ALLERTA_DATASET_TOKEN=<il token a grana fine>
```

Su Azure si accende con `infra/azure.ps1 -Dataset on` (con `-Create` `-Dataset off|on` è obbligatorio, come `-Telegram`,
e con `on` legge il token da quel file; il segreto `dataset-token` va solo al lavoro del giro). Non incollare mai il token in chat, nei messaggi o nei file versionati.

## Collegare la tua chat

1. Su Telegram scrivi `/start` a @allertaconsumatori_bot.
2. Dal progetto: `.venv\Scripts\python -m allerta.cli telegram collega --utente <tuo username>`.

La chat viene salvata in `config/allerta.json` (`chat_utente`): solo da lì si accettano Conferma e Scarta.
La chat dell'amministratore si dà con `ALLERTA_TELEGRAM_ADMIN_CHAT` (su Azure dal segreto) o con `allerta telegram collega` in locale; l'ambiente vince sul file. Senza chat, con Telegram acceso, il giro esce con errore.

## Comandi

- `allerta telegram`: legge le risposte, scarta dopo 24 ore i controlli senza risposta, manda i nuovi controlli, pubblica nel canale.
- `allerta telegram --senza-pubblicare`: come sopra, ma niente post nel canale (per provare i controlli).
- `allerta telegram aggiorna-testi`: riscrive la didascalia dei post già usciti quando è cambiata (per esempio dopo un nuovo formato). Va lanciato dopo `allerta genera`; le card non cambiano.
- `allerta giro`: giro completo (prepara, estrai con gpt-4.1-mini, genera, telegram) sulla stessa finestra della pubblicazione (dal 24/09/2026, al massimo 30 giorni). Un passo che fallisce non ferma gli altri.
- `allerta risposte`: legge una volta i tocchi sui pulsanti del bot (su Azure gira ogni minuto, perché Telegram tiene un tocco solo 150 secondi).

Un solo giro alla volta: mentre lavora esiste `dati/giro.lock`. Se un giro si è chiuso male, il file scade da solo (dopo 2 ore, o dopo `ALLERTA_LOCK_TTL_MINUTES` minuti su Azure) o si cancella a mano.
Se una pubblicazione si interrompe senza risposta da Telegram, non viene ripetuta: arriva un avviso al bot per controllare il canale.

Con `ALLERTA_TELEGRAM=off` nessun comando parla con Telegram.
