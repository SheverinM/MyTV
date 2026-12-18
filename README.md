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
- `status.json`: esito dell'ultimo controllo e della ricerca delle riserve da parte della rete GitHub.
- `official_sources.json`: registro delle pagine ufficiali per canale.
- `official.py`: ricerca di URL HLS live pubblicamente dichiarati dalle emittenti.
- `sources.json`: playlist esterne consultate esclusivamente per individuare indirizzi candidati.
- `external.py`: integrazione selettiva e verifica delle nuove riserve HLS, senza copiare le playlist complete.
- `licenses/`: attribuzioni e licenze dei progetti esterni.
- `.github/workflows/update.yml`: automazione giornaliera alle 05:17 UTC e avvio manuale da Actions → Aggiorna MyTV → Run workflow. Anche le modifiche a catalogo, fonti ufficiali, script, test o workflow avviano l'aggiornamento.

Per aggiungere o aggiornare una sorgente autorizzata, modificare `channels.json` su GitHub e salvare. I risultati vengono pubblicati automaticamente. Per rimuoverla definitivamente si modifica il catalogo; un semplice errore di rete non comporta eliminazioni automatiche.

## Ricerca automatica di nuove riserve

1. Il sistema esegue il controllo HLS delle sorgenti già presenti.
2. Solo per i canali senza manifesti raggiungibili dalla rete GitHub consulta la pagina ufficiale registrata, rispettando robots.txt e senza login, cookie, player proprietari o API interne.
3. Considera solo URL HLS direttamente dichiarati nel markup multimediale pubblico o nei metadati strutturati esplicitamente live. Se l'URL è unico, privo di credenziali, sullo stesso host di streaming già noto per quel canale e il manifesto conferma un flusso live non esplicitamente cifrato, viene accodato come riserva.
4. Se la pagina non è consultabile, non espone un URL pubblico, presenta più candidati o indica un nuovo host, il rapporto segnala la necessità di controllo. Non si aggirano limitazioni geografiche, autenticazione, token o DRM; non si scaricano segmenti video.
5. Le sorgenti esistenti non vengono cancellate o sostituite. L'app decide sul dispositivo se utilizzare un indirizzo alternativo.

La configurazione iniziale include 30 pagine ufficiali di dirette e 3 canali da verificare manualmente (NOVE, Super!, Sportitalia). Un sito ufficiale che non pubblica un manifesto HLS utilizzabile può non produrre alcuna nuova riserva. Un eventuale nuovo host può essere verificato e aggiunto manualmente al catalogo, se autorizzato.

## Ricerca ibrida dalle playlist pubbliche

Alle pagine ufficiali si aggiungono due progetti con licenza aperta per le rispettive raccolte:
- [OpenIPTVItaly](https://github.com/xN1ckuz/OpenIPTVItaly) (MIT; si veda `licenses/OpenIPTVItaly.txt`).
- [IPTV-org](https://github.com/iptv-org/iptv) (Unlicense; si veda `licenses/IPTV-org.txt`), limitatamente al file italiano.

Le licenze delle raccolte non attribuiscono diritti sui contenuti delle emittenti. Utilizziamo soltanto riferimenti a stream pubblici in chiaro; non vengono copiate le grafiche o i programmi. Tutti gli altri canali, i VOD, i flussi DASH, gli URL con token o direttive di accesso non supportate, i duplicati e gli host non riconosciuti sono esclusi. Le indicazioni di user-agent presenti nella lista non sono mai applicate: il link deve funzionare direttamente con la richiesta ordinaria del nostro controllo.

Solo un canale già presente, identificato per nome e, quando disponibile, LCN, può ricevere una nuova riserva. Gli host ammessi sono quelli già noti per il canale, i domini delle emittenti e pochi CDN identificati con regole specifiche per il singolo canale. I CDN sconosciuti sono segnalati in `status.json` per verifica. L'indirizzo deve restituire un manifesto HLS live non esplicitamente cifrato senza direttive o credenziali speciali; non scarichiamo segmenti video. I controlli remoti non equivalgono comunque alla riproduzione effettiva sul dispositivo.

Se la fonte esterna non è disponibile o non fornisce nuove riserve confermate, la playlist esistente resta intatta. Le due fonti si possono disattivare o gestire in `sources.json`. Le liste senza licenza chiara non sono state integrate. Nessun aggiornamento APK è richiesto.

## Limiti e sicurezza

Il repository è pubblico: non inserire credenziali, indirizzi privati, cookie, URL con token o link che richiedono abbonamento. Utilizzare esclusivamente streaming che si è autorizzati a condividere. Il catalogo iniziale riprende il backup e il file M3U già in uso; i collegamenti non includono il token temporaneo presente nel backup. Non ospitiamo contenuti video. Non importiamo intere playlist M3U di terzi nell’app. La sola playlist utilizzata da MyTV rimane la nostra M3U.

Il controllo remoto verifica solo che l'endpoint restituisca un manifesto HLS in HTTPS, non il primo fotogramma, la continuità del video o l'accessibilità dal Paese/dispositivo dell'utente. Un HTTP 403, per esempio, può dipendere da restrizioni geografiche. Tutte le sorgenti sono conservate, anche quando il controllo non riesce. Il collaudo di MyTV sul dispositivo resta decisivo.

L'automazione usa un runner standard GitHub-hosted e non richiede token personali, servizi esterni a pagamento né pubblicazione dell'APK. GitHub può sospendere le automazioni dei repository pubblici inattivi dopo 60 giorni.

## Test locali (Python 3)

```sh
python3 -m unittest discover -s tests -v
python3 update.py
python3 update.py --check
```
