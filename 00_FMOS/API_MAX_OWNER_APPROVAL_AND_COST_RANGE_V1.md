# API MAX, enkel ejergodkendelse og sikkert usikkerhedsinterval · v1

**Owner decision 2026-11-28 (M1):** only `weekly-api-calibration-shadow.yml` and `shadow-admission-ai-decider.yml` use the superseding November USD60 selector; all other November USD42 callers remain unchanged. Both return to USD40 at 2026-12-01 00:00 UTC. Existing global USD100, reserves and single-request USD3 are unchanged; the weekly lane cap is specified below. Owner-present addendum 2026-11-28 19:07 CET: USD60 supersedes USD46 for these two callers only; it is an admission ceiling, not a spending target. No extra paid requests authorized.

## Midlertidig caller-grænse, ejerbeslutning 28. november 2026

Kun for UTC-måneden 2026-11 hæves eksisterende workflow-callers med
`--hard-stop-usd 40` til 42 USD. Fra reset 2026-12-01 00:00 UTC
anvendes automatisk 40 USD igen, medmindre ejeren særskilt beslutter andet.
Den kontoomfattende owner hard stop er fortsat 100 USD, normalt mål 50 USD,
global reserve 4 USD, eksisterende lane-caps (SHADOW_COMPASS_V2 8 USD)
og generisk enkeltkaldsgrænse 3 USD. Ingen eksisterende 30/50/100-callers,
strengere reserver eller andre betalingsgates ændres.

Kilde: [Shadow Compass v2 run 46042639884](https://github.com/Donh91/Investering-Framework-Archive-v1/actions/runs/46042639884): lane PASS, global guard BLOCKED ved eksponering 36.043742 USD og resterende 3.956258 USD. Ved samme eksponering giver 42 USD resterende 5.956258 USD. Dette er en beregning, ikke et produktions-PASS eller ny betalingsautoritet.

## Aktuel eksplicit ejerbeslutning, 13. november 2026

**OVERRIDER KUN BELØBENE for det samlede API-månedsbudget i de
historiske afsnit nedenfor:** Ejeren har i interaktiv chat udtrykkeligt
godkendt et nyt kontoomfattende budget på **50 USD pr. UTC-måned i alt**
i stedet for 40 USD normalt / 45 USD absolut. Det er ikke et tillæg.
Kildekvittering: https://github.com/Donh91/Investering-Framework-Archive-v1/issues/1596#issuecomment-6864310705

**Uændret:** mindst 4 USD beskyttet reserve (betalingsadgang kun når
forbrug + gamle usikre POST-upper + alle bindende engangsreservationer
+ ny reservation er højst 46 USD), eksisterende 3 USD pr. generisk
kald, strengere gamle rute-/lane-caps, tidligere usikre POSTs uden
genforsøg og autoriseret konkret ejerevent. Den særskilte Task2 Astra
High real-data undtagelse er præcis én 10 USD-reservation efter
kvalificeret high-impact review af eksisterende PR #2115. Ingen
ekstra scheduler, ny betalingsautoritet, automatisk Astra, handler
eller ophævelse af uafklarede forpligtelser.

Budget-CLI, en GitHub-kommentar eller denne dokumenttekst udløser
aldrig alene betaling. Koden i
`scripts/api_agent/check_monthly_cost_guard.py` og den komplette
binding til eksisterende workflow er den testbare kontrol. Felter
og historiske tal længere nede er arkiv, ikke gældende beløbsgrænse.


**Ejer:** original Archive #1156 og Research Lab Sol #1476. **Status:** Source-only operator contract, ikke et ekstra workflow, en ny agent eller en betalingsgodkendelse i sig selv.

## 1. Hvad ejeren behøver skrive fremover

> Godkend én MAX-analyse af [original mission/PR], brug senest **verificerede** Sol-model, kun offentligt tilladte kilder, samlet normalbudget 40 USD og absolut loft 45 USD. Ingen genforsøg med tidligere usikre POSTs.

Denne sætning er til eksisterende S1. S1 skal knytte godkendelsen til originalt issue, entydigt `work_id`, konkret model og kilde-HEAD, og give den til en **allerede eksisterende** autentificeret ejer-dispatch. Den må ikke direkte fortolke en chatbesked som en GitHub Actions-betaling.

Et modelnavn er ikke et privilegium. Når eksempelvis `gpt-6.2-sol` findes hos udbyderen, skal **modellen, dens aktuelle input/output-priser, den aktive Sol-rolle og den oprindelige task-registry** først være verificeret og gennemgået via almindelig original PR og CI. Den eksisterende budgetberegning er versionsneutral, men afviser ukendte/pris-usikre model-ID'er. Astra er fortsat ikke tilladt som autonom API-model.

## 2. Én regneregel på tværs af alle eksisterende ruter

`bekræftet forbrug + konservativ gammel POST-eksponering + ubrugte, bindende reservationer + ny forespørgsels øvre pris <= 45 USD`

* Normalbudget: **40 USD** pr. UTC-måned, med særlig ejergodkendelse af de sidste 5 USD. Undlad at hæve rutine-lane-budgetter, sætte reserve til nul eller øge den individuelle grænse for at bruge tolerancen.
* Absolut, kontoomfattende tolerance: **45 USD**, ikke et ekstra tillæg pr. job. Den seneste brugerbesked autoriserer ikke andre end den eksisterende ejer-dispatch.
* En gammel tvetydig POST får `lower=0` og et konservativt, begrundet `upper`. Indtil den faktisk er afstemt, reserveres øvre værdi. Ingen tidsbaseret udløb. Gamle forsøg har **ingen** ret til en ny HTTP POST.
* For 41870364609 (første FMOS-pass) og 41949497953 (Research Lab MAX) reserveres foreløbigt **op til 3 USD hver** i den eksisterende policy-risikoledgers `API_PENDING_BILLING_RISK_V1.json`, med kildehenvisninger til de oprindelige GitHub-kørsler og engangs-claim. 3 USD er et **governed admission risk estimate**, ikke en bekræftet providerfaktura eller en selvstændig udbydergaranti. Hvis den antagelse falsificeres eller udbyderen viser højere muligt forbrug, stands nye betalte POSTs, øg risikoestimatet under review og stop ved 45.
* Den enkelte nye forespørgsels maksimale reservation er fortsat **3 USD**, og et strengere existing lane-cap, større eksisterende minimumsreserve eller bindende betalingsregel har forrang. `--hard-stop-usd 30` og `--reserve-usd 12` forbliver 30/12, indtil en separat sikkerhedsgodkendt eksisterende rute reelt ændres.
* De uafklarede risiko-poster er **ikke** ny betalt API-spend. Ukendt faktura eller manglende ledger er ikke nul og må aldrig give PASS.

### Lokal, gratis prisforhåndsvisning (sender ingen POST)

```bash
python scripts/api_agent/check_monthly_cost_guard.py \
  --receipt-root research/api_agent/outputs \
  --hard-stop-usd "$(if [ "$(date -u +%Y-%m)" = 2026-11 ]; then printf 42; else printf 40; fi)" --reserve-usd 4 \
  --task SENIOR_REPAIR_AUDIT --model gpt-6.1-sol --effort max \
  --owner-work-id S1-MAX-APPROVED-20261106 \
  --input-token-upper 300000 --output-token-upper 45000
```

Svaret viser `exposure_range_min_usd`, `exposure_range_max_usd`, `pending_liability_upper_usd`, `normal_remaining_usd` og `approval_quote`. En PASS-kvittering her betyder **kun budgetforhåndsvisning**, ikke en godkendt source/owner-claim, uafhængigt review, API-kald eller release.

### For de sidste 5 USD

Den eksisterende **ejergodkendte og reviewede** caller skal eksplicit bruge `--hard-stop-usd 45` og nøjagtigt samme `work_id`, tilstrækkelig reservation, pris- og kildebevis, opdateret engangs-claim og aktuelle model-/lane-kontroller. Et arbitrært CLI-argument, dokument eller Issue-comment giver ikke selv rettigheder til at betale.

## 3. Faste kontrolpunkter før én ny MAX POST

1. Ægte GitHub issue-comment fra eksisterende owner, original `work_id` og public source SHA. Den nye MAX-brief fra merged PR #1952 er input, ikke en kørsel.
2. Faktiske regler/independent review/recovery på alle berørte HIGH_IMPACT source-/workflow-/betalingsændringer. #1944 må ikke auto-merges pga. grønne tests.
3. Kontroller model-pris og faktisk task-registry, `store`/30-dages samtykke, 1 aktiv mission, 1 claim og 1 POST. MAX er advisory uden kode-, merge- og handelsautoritet.
4. Kør budgetkontrollen inklusive risikoledger og alle native claims. Samme event, work_id, API-request og native original-branch writer må ikke kunne reserveres to gange. 403 fra policy-read er UNKNOWN, ikke ingen regler.
5. Gem provider-response-handle før GET-only opsamling. Afbrudt forbindelse uden handle -> reserver konservativt, **ingen anden POST**. Gennemfør separat efterkontrol af udbyderfaktura, ledger, kvittering og main/consumer.
6. Brug ORIGINAL ejerkæde #1476 -> #1156. Ingen ny scheduler, controller, parallel wallet/trade, automatisk Astra eller adgang til private Vault.

## 4. Acceptance og teknisk gæld

Budget-koden og `API_INTELLIGENCE_POLICY_v2.json` kan testes uafhængigt. Den konkrete eksisterende Sol-dispatch og fem-missionspakke har fortsat gamle 30/12-parametre, gammel single-use lås og betalings-/recovery-gates. **Denne budgetreparation ændrer ikke automatisk disse callers eller gør dem releaseklare**. Efter review skal en særskilt original rute-gennemgang dokumentere det samme tal, hvor det er bindende, og en kilde-bound engangs-claim skal være bevist på aktuel main før betalt launch.

**Ingen blankocheck på fremtidige modeller:** De behøver ikke ny budgetlogik, men et verificeret model/pris/rolle-snapshot og en konkret owner-autentificeret original mission. Kontrollens negative test skal afvise `gpt-6.2-sol` indtil dette er gjort.

## 2026-11-28 owner decision for the W49 weekly calibration

During November 2026 UTC, the existing weekly calibration workflow selects a
USD 5.50 weekly lane cap and a USD 60 monthly caller hard stop. At December 1
UTC these automatically return to USD 2.50 and USD 40. The lane reserve stays
USD 0.20, the monthly reserve USD 4, and the account and single-call limits
USD 100 and USD 3. The independent Shadow admission November selector is USD 60, returning to
USD 40 on December 1 UTC; its lane cap and reserve remain unchanged. The
shared monthly reserve applies to both callers, so admission remains conditional
on actual exposure and concurrent reservations. The existing weekly slot may attempt at most one paid call.
