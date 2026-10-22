# PROTOTIPO — trascrizione simulata di `/onboarding` con Federica

> **Usa e getta** (LB-89, "Bozza dell'intervista proattiva", mappa LB-87). Vive solo sul
> branch `prototype/lb-89-intervista-proattiva`, non va mai in `develop`.
>
> **Forma.** Né un'app HTML né varianti di UI: la domanda è "come si comporta
> l'intervista turno per turno", quindi il prototipo è una trascrizione da leggere e
> correggere.
>
> **Dati.** Sono **reali** (letti il 2026-10-22) la dispensa Grocy e i risultati di
> `pt yazio search`. Sono **d'esempio** tutte le risposte di Federica, i suoi dati Garmin e
> YAZIO e i numeri del target: non sono fatti su di lei. `pt goals set` non esiste ancora
> (deciso in LB-92): il suo output è inventato.
>
> **Si legge, non si chiede.** La clone di Federica legge Garmin, YAZIO e Hevy di
> Federica e la dispensa Grocy di famiglia. Non legge il diario, i file e le memorie di
> Luca.

Data dell'onboarding d'esempio: **2026-10-22**. Turni numerati `T1…`; ogni turno è un
messaggio di Claude e la risposta di Federica. Le note in corsivo tra parentesi quadre
spiegano a Luca il perché di un passaggio: nella skill vera non si vedono.

---

## Fase 0 — Controlla cosa funziona, senza chiedere

Claude lancia, prima di scrivere qualsiasi cosa:

```
$ pt weight --from 2026-09-22                    (output d'esempio)
14 pesate, ultima 2026-10-21: 60.4 kg, media 7 giorni 60.0 kg
$ pt trend --json                                (output d'esempio)
profilo Garmin: F, nata 1984-03-12, 165 cm — ok
4 settimane: pesate sì, intake: 0 giorni completi
$ pt activities --from 2026-09-22               (output d'esempio)
12 corse, mar/gio/dom, 40-55 min, active_kcal 330-430 (media 380)
$ pt intake --from 2026-10-15                    (output d'esempio)
2026-10-19  640 kcal   2026-10-20  910 kcal      (giorni incompleti)
$ pt workouts --from 2026-09-22                  (output d'esempio)
nessuna seduta Hevy
$ pt grocy list --json                           (output reale)
67 prodotti; 40 in casa
```

*[Il caso "profilo Garmin incompleto o senza pesate" resta nella nebbia della mappa
("Non ancora specificato"): qui si mostra solo il percorso in cui tutto funziona.]*

---

## Fase 1 — Apertura e settimana di allenamento

**T1 · Claude**

> Ciao Federica. Ti faccio qualche domanda per poterti preparare i menù da subito,
> senza aspettare settimane di diario. Ci vogliono circa 25 minuti, fallo quando hai
> tempo: scrivo tutto solo alla fine. A ogni domanda puoi
> rispondere "non so" o "preferisco non dirlo".
>
> Ho già letto quello che i tuoi account mi mostrano, quindi non te lo chiedo:
>
> - **Garmin**: profilo completo (165 cm), 14 pesate nell'ultimo mese, media
>   dell'ultima settimana 60.0 kg.
> - **Corsa**: 12 uscite in 4 settimane, sempre martedì, giovedì e domenica, 40-55 minuti.
> - **YAZIO**: due giorni con qualcosa registrato (19 e 20 ottobre), troppo pochi per
>   dirmi cosa mangi.
> - **Hevy**: nessuna seduta.
>
> Ti propongo questa settimana tipo:
>
> | lun | mar | mer | gio | ven | sab | dom |
> |---|---|---|---|---|---|---|
> | riposo | corsa | riposo | corsa | riposo | riposo | corsa |
>
> È giusta? Fai altro sport che Garmin non registra (pesi, yoga, nuoto)?

**T1 · Federica**

> Sì, giusta. Il sabato a volte faccio una camminata lunga, ma non sempre.

*[La settimana non si chiede: si propone da Garmin e si conferma (LB-88). La camminata
del sabato non entra in `training_schedule`, che elenca solo ciò che si fa sempre;
pesa invece sulla domanda del PAL (T2).]*

---

## Fase 2 — Obiettivo e attività (le quattro risposte del primo target)

**T2 · Claude**

> Quattro domande brevi per stimare quanto ti serve mangiare.
>
> 1. **Obiettivo**: perdere un po' di grasso, oppure restare come sei?
> 2. **Fuori dallo sport**, la tua giornata tipo:
>    a) per lo più seduta
>    b) seduta, ma cammini molto (più di ~8000 passi)
>    c) in piedi per buona parte della giornata
>    d) in piedi con lavoro fisico
> 3. **Le corse** le registra sempre il Garmin? (Le leggo già io: mi serve sapere se
>    qualcuna sfugge.)
> 4. **Carboidrati e grassi**: hai una preferenza? Per esempio "meno pane e pasta", o
>    "non rinuncio all'olio".

**T2 · Federica**

> 1. Perdere un po' di pancia, niente di drastico.
> 2. b, seduta in ufficio ma vado a piedi.
> 3. Sì, sempre.
> 4. No, mangio un po' di tutto.

*[Sono le quattro risposte del commento di LB-92 su LB-88. Il calcolo si fa più avanti
(Fase 8), quando si sa anche cosa mangia: qui la persona risponde e basta.]*

---

## Fase 3 — Salute

**T3 · Claude**

> Ora qualche domanda sulla salute. Servono a due cose: evitare cibi che ti fanno male
> e capire quando devo dirti di sentire un medico invece di cambiare il menù. Per
> ognuna puoi rispondere "preferisco non dirlo".
>
> 1. Intolleranze o allergie alimentari?
> 2. Condizioni mediche o farmaci che toccano l'alimentazione (tiroide, glicemia,
>    pressione…)?
> 3. Sei in gravidanza o allatti?
> 4. Hai avuto in passato problemi con il cibo (diete molto restrittive, abbuffate)?
> 5. Infortuni o dolori che ti limitano nello sport?
> 6. Il ciclo è regolare? Me lo segno solo per leggere bene le pesate: nei giorni prima
>    del ciclo il peso può salire di 1-2 kg d'acqua.

**T3 · Federica**

> 1. No. 2. No. 3. No. 4. Preferisco non dirlo. 5. Ogni tanto il ginocchio destro dopo
> le corse lunghe. 6. Sì, regolare.

**T3 · Claude** (stesso turno, in coda)

> Grazie. Il ginocchio lo segno nel profilo: se il dolore cresce o non passa in pochi
> giorni, è una cosa da far vedere a un medico o a un fisioterapista, non da gestire
> col menù.

*[Salute prima dei cibi: un'allergia cambia le liste proposte nelle fasi dopo. Tutto
va in `PROFILE.md` "Salute" (LB-90); niente diventa regola. Il "preferisco non dirlo"
alla 4 resta scritto così: non si insiste.]*

---

## Fase 4 — Pasti, dimensioni e come registri

**T4 · Claude**

> Come sono fatte le tue giornate di solito?
>
> 1. Quali pasti fai? Colazione, pranzo, merenda, cena… anche spuntini?
> 2. Qual è il pasto più grande, e quale il più piccolo?
> 3. Ci sono pasti in cui una porzione piccola ti lascia la fame? (Per esempio "a cena
>    mi serve un piatto pieno".)

**T4 · Federica**

> Colazione, pranzo, merenda e cena. La cena è il pasto vero, la colazione è piccola.
> La merenda la faccio verso le 17, se no a cena arrivo affamata. A pranzo mangio al
> lavoro il martedì e il giovedì, gli altri giorni a casa.

**T5 · Claude**

> Allora ti propongo questa divisione delle calorie del giorno:
>
> | colazione | pranzo | merenda | cena |
> |---|---|---|---|
> | 20% | 30% | 10% | 40% |
>
> Con il tuo target (te lo calcolo alla fine, sarà intorno alle 1450 kcal nei giorni
> senza corsa) vuol dire circa 290 / 435 / 145 / 580 kcal.
>
> E ti propongo due regole:
>
> - **"Merenda sempre, verso le 17"**
> - **"Pranzo del martedì e del giovedì al lavoro: deve essere trasportabile e si
>   mangia freddo o al microonde"**
>
> Vanno bene?

**T5 · Federica**

> La divisione sì. Al lavoro ho il microonde, quindi va bene anche caldo. La merenda
> non sempre verso le 17: il martedì e il giovedì corro alle 18 e mangio prima, alle
> 16.30.

**T6 · Claude**

> Correggo:
>
> - **"Merenda sempre; nei giorni di corsa (mar, gio) prima delle 16.30"**
> - **"Pranzo del martedì e del giovedì al lavoro: trasportabile, c'è il microonde"**
>
> Ultima cosa su questa parte: come registrerai in YAZIO. Ti propongo il metodo che usa
> Luca, che funziona bene con i miei comandi:
>
> - carne, pesce, pasta e riso si pesano **crudi**;
> - per un piatto fatto in casa crei una ricetta in YAZIO, pesi il piatto cotto e metti
>   come numero di porzioni i grammi cotti, così 1 porzione = 1 g.
>
> Ti va bene così?

**T6 · Federica**

> Crudi sì. Le ricette in YAZIO non le ho mai fatte, me lo spieghi quando serve?

**T7 · Claude**

> Certo: te lo spiego la prima volta che un menù ha un piatto da registrare come
> ricetta. Mi segno "pesa a crudo; ricette YAZIO da spiegare alla prima occasione".

*[La divisione la propone Claude dalle risposte a parole: Federica non deve pensare in
percentuali. Va in `onboarding.meal_split`; le due regole in `diet_rules` (LB-90).
Il metodo di registrazione arriva prima dei cibi perché decide quale prodotto YAZIO
scegliere: con "pesa a crudo", per il merluzzo si scarta "Merluzzo cotto"
(`9d406190…`, verificato ma cotto) e si prende un prodotto crudo.]*

---

## Fase 5 — Cibi, pasto per pasto

### Colazione

**T8 · Claude**

> Cosa mangi a colazione? Scegli quello che ti piace, anche più di uno.
>
> **In dispensa adesso:**
> skyr Mila · fiocchi d'avena (Avena istantanea Prozis, Oatmeal Prozis in 5 gusti) ·
> granola proteica Prozis · ricottine light · mele · uvetta · crema di arachidi ·
> proteine in polvere (Koro, Prozis)
>
> **Altre colazioni comuni:**
> yogurt greco · kefir · latte e cereali · fette biscottate e marmellata · pane e
> marmellata · pane e uova · porridge · torta fatta in casa
>
> E da bere: caffè, tè, latte? Con zucchero?

**T8 · Federica**

> Yogurt greco con un po' di granola, oppure fette biscottate integrali con
> marmellata. Caffè con un cucchiaino di zucchero, sempre.

**T9 · Claude**

> Hai scelto lo yogurt greco: ti vanno anche **skyr** o **kefir**? Sono simili, con
> tante proteine.
> E con le fette biscottate, un po' di **ricotta** o **crema di arachidi** sotto la
> marmellata? Ti terrebbero sazia più a lungo.

**T9 · Federica**

> Skyr sì, kefir sì, ce l'ho in frigo, lo bevo io. La crema di arachidi no, troppo
> pesante la mattina. Ricotta sì.

**T10 · Claude**

> Ecco i prodotti YAZIO che userò. Correggimi se una marca è sbagliata.
>
> | Cibo | Prodotto YAZIO | id |
> |---|---|---|
> | yogurt greco | Yogurt greco Total 0% (Fage) | `a2d72576…` |
> | skyr | Skyr Mila (dispensa) | `a8a56112…` |
> | kefir | Kefir bio bianco (Milk) | `396984d9…` |
> | granola | Granola proteica Prozis cioccolato e nocciole (dispensa) | `848b9922…` |
> | fette biscottate integrali | Fette biscottate integrali (Mulino Bianco) | `a2ba95aa…` |
> | marmellata | Marmellata albicocca extra (Hero) | `04ed143d…` |
> | ricotta | Ricottine Light Santa Lucia (dispensa) | `12d9be9a…` |
> | caffè | Caffè espresso amaro | `07b8b38d…` |
> | zucchero | (cerco "zucchero semolato") | … |
>
> E ti propongo due regole:
>
> - **"Colazione sempre dolce"**
> - **"Caffè con un cucchiaino di zucchero a colazione, ogni giorno"** (cibo fisso:
>   lo metto in ogni menù)

**T10 · Federica**

> Il kefir è quello della Milk, sì. Lo yogurt di solito è quello della Coop, non Fage.
> Le regole vanno bene.

**T11 · Claude**

> Cerco lo yogurt greco Coop.
>
> ```
> $ pt yazio search "yogurt greco 0% Coop"
> ```
>
> Il kefir è in frigo ma la dispensa non lo ha: alla fine lo aggiungo a Grocy, e ti
> chiedo quanto ne resta.

*[Cosa mostra questo pezzo:*
*— Le liste partono dalla dispensa reale. La dispensa è piena di prodotti di Luca
(Prozis, Koro), quindi la skill aggiunge sempre una lista di cibi comuni, se no il
menù di Federica assomiglierebbe a quello di Luca.*
*— Cibi vicini (T9): dopo una scelta, la skill propone 2-3 cibi simili, e uno che
migliora il pasto (ricotta, per la sazietà).*
*— Ricerca YAZIO: una tabella alla fine di ogni pasto, non una domanda per cibo.
Regola di scelta: prodotto della dispensa se c'è (il suo `yazio_id`); altrimenti la
marca detta dalla persona; altrimenti un prodotto italiano, in grammi, preferendo i
`verified`. Esempio reale: `pt yazio search "kefir"` dà solo prodotti tedeschi
(`de`), quindi la skill riprova con "kefir bianco" e trova Milk (`it`). Se non trova
niente, l'id resta vuoto (LB-90, decisione 7).*
*— Niente grammi: le porzioni le sceglie il menù.]*

### Pranzo

**T12 · Claude**

> Pranzo. Ricordo: martedì e giovedì al lavoro, con il microonde.
>
> **In dispensa adesso:**
> riso basmati integrale · caserecce Rummo · ceci · fagioli · edamame · piselli ·
> tonno · petto di pollo · patate e carote bollite · carciofi · radicchio · noodles di
> konjac · wrap integrali · passata di pomodoro · parmigiano
>
> **Altri pranzi comuni:**
> insalatona (con tonno, uova, legumi) · pasta al pomodoro · riso freddo · piadina o
> panino · zuppa di legumi · avanzi della cena · pesce (salmone, merluzzo)
>
> E come condisci: olio, quanto più o meno? Bevi qualcosa oltre all'acqua?

**T12 · Federica**

> Al lavoro insalatona con tonno o ceci, oppure riso freddo. A casa pasta al pomodoro
> o avanzi della cena. Olio sì, sull'insalata. Solo acqua.

**T13 · Claude**

> Hai detto insalatona: ti vanno anche **pollo**, **uova** o **salmone affumicato** al
> posto del tonno? E il **radicchio** come base, che è in casa?

**T13 · Federica**

> Pollo sì, salmone sì, uova no, non mi piacciono. Radicchio no, è amaro.

**T14 · Claude**

> Ti propongo:
>
> - **"Niente uova"**
> - **"Niente radicchio"**
>
> E una domanda sulla dispensa: ci sono prodotti in casa che sono di qualcun altro e
> che non vuoi nei tuoi menù? (Il menù usa tutto quello che c'è in casa.)

**T14 · Federica**

> Gli albumi li uso, le uova intere no. Le bustine di proteine Prozis sono campioni di
> Luca, lasciale stare.

**T15 · Claude**

> Correggo e aggiungo:
>
> - **"Niente uova intere; gli albumi vanno bene"**
> - **"Niente radicchio"**
> - **"Non usare le bustine Prozis (campioni di Luca)"**
>
> E la tabella del pranzo:
>
> | Cibo | Prodotto YAZIO | id |
> |---|---|---|
> | insalata mista | Insalata mista (verified) | `9d565f4a…` |
> | tonno | Tonno Rio Mare Super Naturale (dispensa) | `628bba3e…` |
> | ceci | Ceci Coop (dispensa) | `a3e6f7f2…` |
> | pollo | Petto di pollo crudo Coop (dispensa) | `a33799e2…` |
> | salmone affumicato | Salmone Affumicato | `a96d1972…` |
> | riso | Riso basmati integrale Coop (dispensa) | `247050a1…` |
> | pasta | Caserecce Rummo (dispensa) | `be7f58a9…` |
> | passata | Passata di pomodoro Mutti (dispensa) | `a412ffc8…` |
> | olio | Olio EVO (dispensa) | `de0134f0…` |
> | albumi | Albumi Naturelle (dispensa) | `a6051de8…` |
>
> "Avanzi della cena" non è un cibo: lo segno come regola, **"Pranzo a casa: va bene
> usare gli avanzi della cena del giorno prima"**. Ok?

**T15 · Federica**

> Ok.

*[Due tipi di esclusione: per gusto (uova, radicchio) e per proprietà (i campioni di
Luca, LB-93 decisione 3). Vanno entrambe in `diet_rules`. "Avanzi" mostra un cibo
detto che non è un prodotto: diventa una regola, non un `declared_food`.]*

### Merenda

**T16 · Claude**

> Merenda, alle 16.30-17. In casa: skyr, mele, ricottine, proteine in polvere, granola,
> crema di arachidi. Altre comuni: frutta, frutta secca, yogurt, una fetta di torta,
> cracker, barretta.

**T16 · Federica**

> Una mela o uno yogurt. Frutta secca a volte. Se corro, qualcosa di più.

**T17 · Claude**

> Ti vanno anche **pera** o **banana**? La banana è comoda prima della corsa.
> E tra la frutta secca: mandorle (in casa), noci, nocciole?
>
> Regola proposta: **"Nei giorni di corsa la merenda è più grande e ha carboidrati
> (es. banana)"**.

**T17 · Federica**

> Banana sì, pera no. Mandorle ok. Regola ok.

*[Qui la regola nasce dalla risposta "se corro, qualcosa di più": la persona non deve
formularla.]*

### Cena

**T18 · Claude**

> Cena, il pasto grande. La mangi con Luca e Pietro?
>
> 1. Cenate insieme tutti i giorni? Stesso piatto, ognuno con le sue porzioni?
> 2. Ci sono serate fisse (pizza, sushi, cena fuori)?
> 3. Chi cucina di solito?

**T18 · Federica**

> Quasi sempre insieme, stesso piatto. Il venerdì pizza fatta in casa. Cucino io o
> Luca, dipende.

**T19 · Claude**

> Cosa vi piace a cena? In dispensa: pollo, tonno, legumi, riso, pasta, patate e carote
> bollite, carciofi, konjac, wrap, passata, parmigiano, olive, mozzarella (finita),
> impasto per pizza (finito). Altre comuni: pesce al forno (branzino, orata, merluzzo,
> salmone), carne rossa, minestrone, verdure al forno, polpette, frittata.

**T19 · Federica**

> Pesce al forno, branzino o salmone. Pollo con verdure. Minestrone d'inverno. Niente
> carne rossa, la mangio poco. Odio i funghi.

**T20 · Claude**

> Ti vanno anche **orata** e **merluzzo** come il branzino? E con il pollo, oltre alle
> verdure, **patate** o **riso**?
>
> La **pizza del venerdì**: la pesi e la registri ingrediente per ingrediente, oppure è
> una serata libera da registrare a stima? Se la pesi, cosa ci metti? In dispensa per
> la pizza ci sono: impasto Coop, mozzarella pizza perfetta, passata Mutti, olio,
> prosciutto crudo, olive nere.
>
> Regole proposte:
>
> - **"Cena in comune con Luca e Pietro: stesso piatto, porzioni proprie"** (questo lo
>   segno nel profilo, è un fatto)
> - **"Niente funghi"**
> - **"Carne rossa al massimo una volta a settimana"**

**T20 · Federica**

> Orata sì, merluzzo no. Patate sì. La carne rossa non serve come regola, se capita
> capita. La pizza la peso, come Luca: impasto, mozzarella, pomodoro, un filo d'olio e
> il crudo quando c'è. Le olive no.

**T21 · Claude**

> Tolgo la regola sulla carne rossa e aggiungo:
>
> - **"Venerdì sera pizza in famiglia: impasto, mozzarella, passata, olio e crudo
>   quando c'è, registrati uno per uno; niente olive"**
>
> Cena:
>
> | Cibo | Prodotto YAZIO | id |
> |---|---|---|
> | branzino | (cerco un prodotto crudo; da evitare "Filetto Branzino (Pescheria)") | … |
> | orata | (cerco) | … |
> | salmone | (cerco "salmone fresco filetto") | … |
> | pollo | Petto di pollo crudo Coop (dispensa) | `a33799e2…` |
> | patate | Patate bollite Coop (dispensa) | `6dfdea46…` |
> | carote | Carote bollite Coop (dispensa) | `10a6beaf…` |
> | minestrone | (cerco) | … |
> | impasto per pizza | Impasto per pizza Coop (dispensa) | `4e98ab1d…` |
> | mozzarella | Mozzarella pizza perfetta Santa Lucia (dispensa) | `d1d61521…` |
> | prosciutto crudo | Prosciutto crudo di Parma (dispensa) | `a4265f78…` |
>
> (Passata e olio sono già nella tabella del pranzo.)

*[La pizza: un piatto si dichiara come i suoi ingredienti (LB-90, decisione 7). Come
registrarla lo sceglie la persona: pesata ingrediente per ingrediente, come Luca, o
serata libera a stima come l'aperitivo del sabato; la skill lo chiede sempre. I grammi
li sceglie il menù del venerdì dentro il budget della cena.
La nota sul branzino viene da una memoria di Luca, che la clone di Federica non vede:
nella skill vera questa riga non ci sarebbe.]*

---

## Fase 6 — Fissi, varietà, pasti fuori casa

**T22 · Claude**

> Quasi finito con i cibi. Tre domande veloci:
>
> 1. C'è qualcosa che vuoi **ogni giorno**? (Hai già detto il caffè zuccherato.)
> 2. Ti stanca mangiare la stessa cosa? Per esempio, preferisci non ripetere la stessa
>    proteina a cena due giorni di fila?
> 3. Mangi fuori casa in modo regolare, oltre al pranzo al lavoro? Cene con amici,
>    aperitivi?

**T22 · Federica**

> 1. Un frutto al giorno, almeno. 2. Sì, a cena non due volte di fila la stessa cosa.
> 3. Ogni tanto un aperitivo il sabato, non sempre.

**T23 · Claude**

> Regole proposte:
>
> - **"Almeno un frutto al giorno"**
> - **"A cena, mai la stessa proteina due giorni di fila"**
> - **"Aperitivo del sabato: pasto libero, non pesato; se c'è, registrarlo a stima"**

**T23 · Federica**

> Tutte ok.

---

## Fase 7 — Cucina e integratori

**T24 · Claude**

> Due cose ancora:
>
> 1. **In cucina**: cosa sai fare e cosa hai? (Forno, friggitrice ad aria, robot da
>    cucina…) Preferisci piatti veloci?
> 2. **Integratori**: ne prendi? Per ognuno: quale, quanto, quando, e se tutto l'anno.

**T24 · Federica**

> 1. Cucino bene, cose semplici. Forno e friggitrice ad aria. Nei giorni di lavoro
>    veloce.
> 2. Vitamina D, una pastiglia da 1000 a colazione, da ottobre ad aprile. Ferro, una
>    pastiglia a cena, solo d'inverno.

**T25 · Claude**

> Segno nel profilo: cucina bene, piatti semplici; forno e friggitrice ad aria; nei
> giorni di lavoro piatti veloci.
>
> Integratori, scritti così:
>
> | Nome | Dose | Pasto | Mesi |
> |---|---|---|---|
> | Vitamina D 1000 UI | 1 compressa | colazione | ott-apr |
> | Ferro | 1 compressa | cena | dic-feb (dimmi se "inverno" vuol dire altro) |
>
> La prima volta che li prendi, registrali in YAZIO come prodotto (non come voce
> rapida): al primo menù prendo il prodotto da lì.
>
> Il ferro: se lo prendi su indicazione del medico, va bene così. Se lo prendi da sola,
> vale la pena chiedere al medico un esame del ferro, perché in eccesso fa male.

**T25 · Federica**

> Inverno vuol dire novembre-febbraio. Il ferro me l'ha dato il medico.

*[Integratori: niente `pt yazio search` (LB-90, decisione 9); l'id e i grammi
arrivano dal diario al primo `/plan-menu`. La frase sul ferro segue la memoria di Luca
"Supplement proposals" (esami del sangue: lo dici, la persona decide), che la clone di
Federica non ha: va scritta nella skill.]*

---

## Fase 8 — Primo target

**T26 · Claude**

> Ecco il tuo target. È una **stima**: l'errore tipico è di circa ±240 kcal. Lo misuro
> davvero il **26 novembre** (onboarding + 35 giorni), quando ci saranno 4 settimane di
> pesate e di diario.
>
> | Passo | Valore |
> |---|---|
> | Metabolismo a riposo (Mifflin-St Jeor: F, 42 anni, 165 cm, 60.0 kg) | 1260 kcal |
> | − 10% (l'equazione sovrastima spesso) | 1134 kcal |
> | × 1.5 (seduta, ma cammini molto) | 1701 kcal, mantenimento senza sport |
> | − 15% per perdere grasso (255 kcal, sotto il massimo di 500) | **1446 kcal**, giorno senza corsa |
> | pavimento 1200 kcal | rispettato |
> | giorno di corsa: + 50% delle kcal attive del Garmin (es. 380 → +190) | ~1636 kcal |
> | proteine: 1.6 g/kg (perdere grasso, senza pesi) | 96 g |
> | grassi: 30% | 48 g |
> | carboidrati: il resto | 158 g |
>
> Lo scrivo negli obiettivi di YAZIO. Prima ti mostro la differenza:
>
> ```
> $ pt goals set --kcal 1446 --protein 96 --carb 158 --fat 48 --dry-run   (output inventato)
> kcal     1800 → 1446
> protein    90 →   96
> carb      225 →  158
> fat        60 →   48
> ```
>
> Scrivo?

**T26 · Federica**

> Sì.

*[Regole di LB-92, punti 1-7. La giornata di corsa non cambia l'obiettivo YAZIO: la
aggiunge il menù del giorno con la regola del giorno di cardio (`ride-goal.md`,
allargato a "cardio" in LB-92).]*

---

## Fase 9 — Primo sync della dispensa

**T27 · Claude**

> Ultimo controllo sulla dispensa. Il 19 e il 20 ottobre hai registrato in YAZIO alcune
> cose che sono anche in dispensa. Prima di scalarle da Grocy ti chiedo se erano già
> state contate:
>
> ```
> $ pt grocy sync --dry-run                                  (output d'esempio)
> Ricottine Light Santa Lucia (58): 2026-10-20, 100 g → 450 → 350 g
> ```
>
> Dopo il 20, qualcuno ha contato le ricottine in frigo e aggiornato Grocy? Se sì,
> questi 100 g sono già fuori dal conto.

**T27 · Federica**

> Non lo so. Ora in frigo ce ne sono 3 vaschette, quindi 300 g.

**T28 · Claude**

> Allora conto adesso, così il dato è giusto: `pt grocy stock set 58 300`. Questo segna
> anche i tuoi 100 g del 20 come già contati.
>
> E il kefir: quanto ne hai in frigo, e quando scade?

**T28 · Federica**

> Una bottiglia intera da 500 g, scade il 30.

*[LB-93, decisione 4. Qui la risposta "non lo so" porta a una conta, che risolve il
dubbio senza ricostruire la storia. Il kefir diventa un prodotto Grocy (regola 2 di
"Pantry"): non `always_home`, perché lo beve solo lei.]*

---

## Fase 10 — Riepilogo e scrittura

**T29 · Claude**

> Ecco cosa scrivo. Controlla e dimmi "ok" o cosa cambiare.
>
> **`PROFILE.md`** (fatti): corpo e dispositivi (Garmin, bilancia); corsa mar/gio/dom;
> obiettivo "perdere un po' di grasso" con il puntatore al documento degli obiettivi;
> pesa a crudo, ricette YAZIO da spiegare alla prima occasione; cucina bene, forno e
> friggitrice ad aria, veloce nei giorni di lavoro; salute (ginocchio destro dopo le
> corse lunghe; ciclo regolare, nota per le pesate; domanda 4 "preferisco non dirlo");
> famiglia (cena in comune, stesso piatto, porzioni proprie; spesa alla IperCoop
> Mirandola); storico dei dati: diario affidabile dal 2026-10-22.
>
> **`plan_inputs.yaml`**:
> - `training_schedule`: corsa martedì, giovedì, domenica;
> - `diet_rules`: le 14 regole confermate (colazione dolce; caffè zuccherato; merenda;
>   pranzo al lavoro; avanzi; niente uova intere; niente radicchio; niente funghi;
>   bustine Prozis di Luca; merenda dei giorni di corsa; pizza del venerdì; un frutto;
>   varietà a cena; aperitivo del sabato);
> - `supplements`: vitamina D (ott-apr), ferro (nov-feb), senza id per ora;
> - `onboarding`: `until: 2026-11-19`, `meal_split` 20/30/10/40, `declared_foods`
>   (24 cibi con id YAZIO, 2 senza).
>
> **`docs/goals/2026-10-22.md`**: il calcolo qui sopra, "stima", ±240 kcal, prima misura
> 2026-11-26, regola del giorno di corsa.
>
> **YAZIO**: obiettivi 1446 / 96 / 158 / 48 (fatto).
>
> **Grocy**: ricottine contate a 300 g; kefir aggiunto, 500 g, scade il 30.
>
> **Nessuna memoria di Claude Code.**

**T29 · Federica**

> Ok.

**T30 · Claude**

> Fatto. Da domani puoi chiedermi il menù con `/plan-menu`. Due cose per te:
>
> 1. **Pesati ogni mattina**, a digiuno: il 26 novembre ci servono 4 settimane di
>    pesate.
> 2. **Registra tutto in YAZIO**, anche quello che mangi fuori dai menù, a stima se
>    non puoi pesare.

---

## Lunghezza

30 turni di Claude, 29 risposte di Federica, ~20-25 minuti di lettura e risposta per lei.
Le fasi più lunghe sono i cibi (T8-T21, 14 turni), perché ogni pasto ha lista, cibi
vicini e tabella YAZIO.
