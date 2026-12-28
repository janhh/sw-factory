# Software Factory for OpenCode

En liten, generisk og filbasert software factory for utvikling med OpenCode og Ollama. Fabrikken planlegger, implementerer, verifiserer og gjennomgår **én feature om gangen**, med menneskelig godkjenning både etter plan og etter ferdig resultat.

Målet er kontrollerbar automasjon med lavt tokenforbruk – ikke en uovervåket agent som kjører evig.

## Funksjoner

- Fire OpenCode-roller med ulike Ollama-modeller og avgrensede tillatelser.
- To menneskelige porter: plangodkjenning og sluttgodkjenning.
- Deterministisk statusmaskin med kontrollerte overganger og maksimalt to automatiske reparasjonsrunder.
- Korte feature-planer og leveranserapporter på engelsk; brukerveiledning og svar på norsk.
- Read-only dashboard med sanntidsoppdateringer via Server-Sent Events og polling-fallback.
- Kun Python-standardbibliotek og statisk HTML/CSS/JavaScript. Ingen npm-, pip-, database- eller plugin-installasjon.
- Konfliktsikker installasjon i nye og eksisterende prosjekter.

## Forutsetninger

- Python 3.10 eller nyere.
- OpenCode V2 med Ollama-kobling konfigurert.
- Modellene under må være tilgjengelige i OpenCode. Kontroller med `/models` og koble til Ollama med `/connect` ved behov.
- Git anbefales for målprosjektet, men er ikke nødvendig for installasjonen eller dashboardet.

Ingen Ollama-nøkler eller andre hemmeligheter lagres i dette repoet.

## Hurtigstart

Kommandoene antar at `sw-factory` og det nye prosjektet ligger side om side. Tilpass stiene ved behov.

### Nytt prosjekt

```bash
mkdir my-project
cd my-project
git init
python3 ../sw-factory/install.py .
opencode
```

Start deretter første feature i OpenCode:

```text
/factory new Legg til eksport av resultater som CSV
```

### Eksisterende prosjekt

Installer fra katalogen hvor dette repoet ligger:

```bash
python3 /path/to/sw-factory/install.py /path/to/existing-project
cd /path/to/existing-project
opencode
```

Installasjonen overskriver ikke prosjektets `AGENTS.md`, `README.md` eller en eventuell rotfil `opencode.json`. OpenCode slår sammen eksisterende konfigurasjon med den nye `.opencode/opencode.json`.

Hvis en fil som selve installasjonen administrerer allerede finnes med annet innhold, avbrytes hele installasjonen før det skrives nye filer. Dette beskytter eksisterende oppsett mot utilsiktet overskriving. Slå eventuelt sammen slike konflikter manuelt før du prøver igjen.

Installasjon i selve `sw-factory`-kildemappen er blokkert. Hvis du ved en feil står der og kjører `python3 ../sw-factory/install.py .`, avbrytes skriptet før noe skrives. Gå først til det egentlige prosjektet og kjør kommandoen derfra.

## Feature-for-feature

La oss anta at OpenCode oppretter ID `F001`.

### 1. Planlegg

```text
/factory new Legg til eksport av resultater som CSV
```

Fabrikken oppretter feature-artefakter, lar `planner` lese relevante prosjektfiler og stopper ved `awaiting_plan_approval`. Ingen produksjonskode er implementert ennå.

Les planen og velg ett av alternativene:

```text
/factory approve F001
/factory revise F001 Avgrens eksporten til CSV uten å endre dataformatet
```

### 2. Bygg, test og gjennomgå

Når planen godkjennes, sender fabrikken arbeidet til `builder`, registrerer faktiske testresultater og lar den skrivebeskyttede `reviewer` kontrollere diffen mot akseptkriteriene.

- Ved PASS stopper fabrikken ved `awaiting_final_approval`.
- Ved FAIL går konkrete funn tilbake til builder, helst i samme agentsesjon.
- Etter to automatiske reparasjonsrunder blokkeres featuren i stedet for å bruke flere tokens på en løkke.

### 3. Godkjenn eller be om endringer

```text
/factory approve F001
```

Da er featuren ferdig. For endringer i stedet:

```text
/factory revise F001 Eksporten må også håndtere en tom resultatliste
```

### 4. Status og gjenopptak

```text
/factory status
/factory status F001
/factory resume F001
```

`resume` brukes etter at årsaken til en blokkering er løst. Fabrikken fortsetter fra lagret fase uten å gjenta fullført arbeid.

For rå status uten noe modellkall kan du også bruke terminalen:

```bash
python3 .factory/tools/factory.py list
python3 .factory/tools/factory.py show F001
```

## Dashboard

Kjør fra målprosjektets rot, gjerne i et eget terminalvindu:

```bash
python3 .factory/tools/factory.py dashboard
```

Åpne:

```text
http://127.0.0.1:8765
```

Porten kan endres for én kjøring:

```bash
python3 .factory/tools/factory.py dashboard --port 9000
```

Eller varig i prosjektets `.factory/config.json`:

```json
{
  "dashboard": { "port": 9000 },
  "workflow": { "max_repair_rounds": 2 }
}
```

Dashboardet grupperer features i **Trenger deg**, **Under arbeid**, **Blokkert** og **Ferdig**. Klikk på et kort for plan, testoppsummering, review og neste OpenCode-kommando.

Siden har kun GET-endepunkter og kan ikke godkjenne eller endre features. Den binder til `127.0.0.1`. Statusoppdateringer bruker SSE; hvis sanntidsforbindelsen faller ut, leser nettleseren status hvert femte sekund og prøver å koble til igjen. Verken serveren eller ventende features starter modellkall.

## Roller og modeller

| Agent | Standardmodell | Rolle |
|---|---|---|
| `factory` | `ollama/kimi-k3.1-pro:cloud#medium` | Orkestrerer og eier statusoverganger; skriver ikke produksjonskode. |
| `planner` | `ollama/kimi-k3.1-pro:cloud#medium` | Lager omfang, akseptkriterier, plan og valideringsstrategi. |
| `builder` | `ollama/deepseek-v4.1-flash:cloud#low` | Implementerer og kjører relevante tester. |
| `reviewer` | `ollama/glm-5.3-flash:cloud#low` | Kontrollerer faktisk diff og testbevis uten å redigere. |

Modellvalgene ligger i `template/.opencode/agents/` i dette repoet. I et installert prosjekt ligger de under `.opencode/agents/`. Bruk `/models` for å kontroller gyldige ID-er før du endrer dem.

Agentfilene administreres av installasjonsprogrammet og kan bli erstattet ved oppgradering. Versjonshåndter lokale tilpasninger, eller gjør endringen i kilde-repoet før du installerer og oppgraderer.

## Hvordan tokenforbruket holdes nede

- Flash-modeller og lav reasoning brukes for implementering og review; den sterkere modellen brukes til koordinering og planlegging.
- Hver subagent får én avgrenset oppgave og konkrete filstier, ikke hele hovedsamtalen som arbeidsoppdrag.
- Planner og reviewer returnerer korte resultater. Logger og fulle diff-lister limes ikke inn i rapporter.
- Builder tester før reviewer kalles inn.
- Samme builder-sesjon gjenbrukes for reparasjoner når OpenCode gjør det mulig.
- Reparasjoner er avgrenset, og kritiske uklarheter blokkeres for menneskelig avgjørelse.
- Statusmaskin, installasjon og dashboard bruker ingen LLM-tokens.
- Det finnes ingen alltid-på-agent, automatisk feature-kø eller modell-warming.

Et Pro-abonnement endrer ikke behovet for disse tiltakene: færre unødvendige steg gir også raskere og mer forutsigbare kjøringer.

## Filer i et installert prosjekt

```text
.opencode/
├── opencode.json
├── agents/
│   ├── factory.md
│   ├── planner.md
│   ├── builder.md
│   └── reviewer.md
└── commands/factory/
    ├── new.md
    ├── approve.md
    ├── revise.md
    ├── resume.md
    └── status.md
.factory/
├── README.md
├── FACTORY.md
├── config.json
├── install.json
├── tools/
└── features/
    └── F001-example/
        ├── feature.md       # Kan versjonshåndteres
        ├── report.md        # Kan versjonshåndteres
        ├── state.json       # Lokal, ignorert av Git
        └── events.jsonl     # Lokal, ignorert av Git
```

`feature.md` og `report.md` er de varige, lesbare artefaktene. `state.json` og `events.jsonl` er lokal kjøretilstand og skal ikke redigeres manuelt. Bruk fabrikkens CLI slik at overganger og hendelser forblir konsistente.

## Oppgradering

Kjør installasjonsprogrammet fra den nye versjonen av `sw-factory`:

```bash
python3 /path/to/sw-factory/install.py /path/to/project --upgrade
```

Oppgraderingen:

- oppdaterer administrerte OpenCode-filer, dokumentasjon og Python-verktøy;
- bevarer `.factory/config.json`;
- berører ikke `.factory/features/`;
- berører ikke prosjektets `AGENTS.md` eller kildekode;
- sletter ikke gamle eller ukjente prosjektfiler.

Administrerte filer som er tilpasset lokalt, kan bli overskrevet. Ta diff/commit før oppgradering slik at tilpasninger kan slås sammen kontrollert.

## Feature branches og HEAD

Fabrikken oppretter eller bytter ikke branches automatisk. Den arbeider i aktiv worktree og på den branchen som er utsjekket når du starter en feature. Den velger heller ikke en annen base-commit, og gjør ikke automatisk pull, rebase eller merge.

**Riktig branch, HEAD og arbeidstreet er utviklerens ansvar.** Kontroller dette før `/factory new`, og ha helst et rent arbeidstreet eller god oversikt over eksisterende endringer. Opprett selv en feature branch fra ønsket HEAD dersom du vil bruke det:

```bash
git status
git log -1 --oneline
git switch -c feature/csv-export
```

Eventuelle commits havner på aktiv branch. Plan- og sluttgodkjenning bytter ikke branch, så kontroller branch og diff før du godkjenner eller committer.

## Git og sikkerhet

- `git push`, `sudo` og `rm -rf` er blokkert i det medfølgende oppsettet.
- `.env`-filer er blokkert for lesing; `.env.example` er tillatt.
- Tilgang utenfor prosjektkatalogen spør om godkjenning, med ett smalt unntak: `/tmp/opencode/` er tillatt for midlertidige verifiseringsfiler.
- Kun det dedikerte `/tmp/opencode/`-området får unntak for ekstern katalog, lesing og skriving. Den delte `/tmp`-roten og alle andre eksterne områder er fortsatt godkjenningsstyrt. Ikke følg ukjente symlenker eller legg hemmeligheter i midlertidige filer.
- Shell-regler er ikke åpnet av midlertidsunntaket. Et prosjekt med `shell: * -> ask` kan derfor fortsatt be om godkjenning for selve testkommandoen, men ikke i tillegg for katalogtilgangen.
- Målprosjektets øvrige OpenCode-tillatelser gjelder fortsatt. Et prosjekt kan derfor be om godkjenning for tester, redigeringer eller Git-kommandoer selv om fabrikken kjører automatisk mellom menneskeportene.
- Fabrikken pusher, deployer eller endrer aldri remotes.
- Den committer ikke automatisk med mindre prosjektets egne regler uttrykkelig krever det og tillatelsene godkjenner det.

Installer kun agentoppsett i prosjekter du stoler på, og gjennomgå tillatelser og diff før sluttgodkjenning.

## Utvikle fabrikken selv

Fra dette repoet:

```bash
python3 -m unittest discover -v
python3 -m compileall -q sw_factory install.py tests
node --check sw_factory/static/dashboard.js  # Hvis Node er installert
```

Testene dekker statusoverganger, begge godkjenningsporter, revisjon, reparasjonsgrense, installasjon, oppgradering, HTTP-API, read-only-håndheving og SSE.

## Bevisste avgrensninger i første versjon

- Ingen parallell implementering eller automatisk kø.
- Ingen godkjenningsknapper eller andre skriveoperasjoner i dashboardet.
- Ingen automatisk gjenopptak av modellarbeid mens fabrikken venter på deg.
- Ingen tokenregnskap per feature ennå.
- Ingen automatisk commit, push eller deploy.

Dette gjør første versjon enklere å verifisere og rimeligere å kjøre. Utvid heller etter erfaring fra reelle features enn å begynne med en permanent autonom prosess.
