"""Telegram finto per i test: registra le chiamate e restituisce id di messaggio crescenti."""


class FintoTelegram:
    def __init__(self, updates=(), errore_al=None, risposte_rotte=False):
        self.chiamate, self.updates, self.offsets, self._id = [], list(updates), [], 100
        self.attese = []                      # secondi di long polling chiesti a getUpdates
        self.formati = []                     # parse_mode di ogni didascalia inviata
        self.errore_al = errore_al            # dopo quanti invii di immagini alzare ErroreTelegram (una volta)
        self.risposte_rotte = risposte_rotte  # answerCallbackQuery fallisce (query troppo vecchia)
        self.errore_incerto = False           # l'errore di errore_al è di rete (nessuna risposta da Telegram)
        self.errore_updates = None            # eccezione da alzare a ogni getUpdates (rete giù, token revocato)

    def _nuovo(self):
        if self.errore_al is not None:
            if self.errore_al == 0:
                from allerta.telegram_api import ErroreTelegram
                self.errore_al = None
                if self.errore_incerto:
                    raise ErroreTelegram("sendMediaGroup", "TimeoutError", incerto=True)
                raise ErroreTelegram("sendMediaGroup", "Too Many Requests", 30)
            self.errore_al -= 1
        self._id += 1
        return self._id

    def send_media_group(self, chat, foto, didascalia, silenzioso, formato=None):
        if didascalia:
            self.formati.append(formato)
        primo = self._nuovo()
        ids = [primo] + [primo + i for i in range(1, len(foto))]
        self._id = ids[-1]
        self.chiamate.append(("album", chat, [p.name for p in foto], didascalia, silenzioso))
        return ids

    def send_photo(self, chat, foto, didascalia, silenzioso, pulsanti=None, formato=None):
        if didascalia:
            self.formati.append(formato)
        i = self._nuovo()
        self.chiamate.append(("foto", chat, [foto.name], didascalia, silenzioso))
        return i

    def send_message(self, chat, testo, pulsanti=None, silenzioso=False):
        self.chiamate.append(("msg", chat, testo, pulsanti))
        self._id += 1
        return self._id

    def edit_message_text(self, chat, messaggio_id, testo, pulsanti=None):
        self.chiamate.append(("edit", chat, messaggio_id, testo, pulsanti))

    def delete_message(self, chat, messaggio_id):
        self.chiamate.append(("cancella", chat, messaggio_id))

    def edit_message_caption(self, chat, messaggio_id, testo):
        self.chiamate.append(("didascalia", chat, messaggio_id, testo))

    def answer_callback_query(self, callback_id, testo):
        if self.risposte_rotte:
            from allerta.telegram_api import ErroreTelegram
            raise ErroreTelegram("answerCallbackQuery", "query is too old")
        self.chiamate.append(("risposta", callback_id, testo))

    def get_updates(self, offset, attesa=0):
        if self.errore_updates is not None:
            raise self.errore_updates
        self.offsets.append(offset)
        self.attese.append(attesa)
        return [u for u in self.updates if offset is None or u["update_id"] >= offset]

    def tipo(self, t):
        return [c for c in self.chiamate if c[0] == t]
