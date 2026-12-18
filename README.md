# MyTV
MyTV Playlist Manager — catalogo centralizzato delle sorgenti per l'app Android MyTV.

## URL della playlist

```text
https://raw.githubusercontent.com/SheverinM/MyTV/main/MyTV.m3u
```

Nella versione 0.13 dell'app, aprire **Sorgenti** → **Configura liste M3U**. Aggiungere l'URL su una nuova riga (max 5). Premere **Salva e cerca**. L'aggiornamento automatico dell'app è previsto su rete non a consumo dopo circa 24 ore; gli indirizzi individuati sono salvati come riserve e le sorgenti attive non sono sostituite senza un tentativo di riproduzione riuscito.

## Gestione

- `channels.json`: catalogo modificabile, con numeri, nomi, gruppi, sorgenti principali e alternative, mantenendo l'ordine del backup.
- `MyTV.m3u`: playlist generata automaticamente; ogni riserva è una voce M3U con lo stesso nome e numero, come richiesto dal lettore della versione 0.13.
- `update.py`: valida il catalogo, deduplica sorgenti, rigenera la playlist e, con `--check`, verifica la raggiungibilità dei manifesti HLS.
- `status.json`: esito dell'ultimo controllo da parte della rete GitHub (creato al primo avvio dell'automazione).
- `.github/workflows/update.yml`: automazione giornaliera alle 05:17 UTC e avvio manuale da Actions → Aggiorna MyTV → Run workflow. Anche le modifiche a catalogo, script, test o workflow avviano l'aggiornamento.

Per aggiungere o aggiornare una sorgente autorizzata, modificare `channels.json` su GitHub e salvare. I risultati vengono pubblicati automaticamente. Per rimuoverla definitivamente si modifica il catalogo; un semplice errore di rete non comporta eliminazioni automatiche.

## Limiti e sicurezza

Il repository è pubblico: non inserire credenziali, indirizzi privati, cookie, URL con token o link che richiedono abbonamento. Utilizzare esclusivamente streaming che si è autorizzati a condividere. Il catalogo iniziale riprende il backup e il file M3U già in uso; i collegamenti non includono il token temporaneo presente nel backup. Non ospitiamo contenuti video. Eventuali nuove fonti esterne vanno verificate prima di integrarle; non importiamo automaticamente playlist di terzi.

Il controllo remoto verifica solo che l'endpoint restituisca un manifesto HLS in HTTPS, non il primo fotogramma, la continuità del video o l'accessibilità dal Paese/dispositivo dell'utente. Un HTTP 403, per esempio, può dipendere da restrizioni geografiche. Tutte le sorgenti sono conservate, anche quando il controllo non riesce. Il collaudo di MyTV sul dispositivo resta decisivo.

L'automazione usa un runner standard GitHub-hosted e non richiede token personali, servizi esterni a pagamento né pubblicazione dell'APK. GitHub può sospendere le automazioni dei repository pubblici inattivi dopo 60 giorni.

## Test locali (Python 3)

```sh
python3 -m unittest discover -s tests -v
python3 update.py
python3 update.py --check
```
