# Software Factory for OpenCode & Antigravity

En liten, generisk og filbasert software factory for utvikling med **OpenCode (Ollama)** eller **Antigravity**. Fabrikken planlegger, implementerer, verifiserer og gjennomgår **én feature om gangen**, med menneskelig godkjenning både etter plan og etter ferdig resultat.

Målet er kontrollerbar automasjon med lavt tokenforbruk – ikke en uovervåket agent som kjører evig.

## Funksjoner

- To utbyttbare adaptere fra samme kilde-repo: `--target opencode` (`.opencode/`) og `--target antigravity` (`.agents/`).
- Fire roller med avgrensede tillatelser og token-effektive standardmodeller.
- Prosjekteide verifiseringsprofiler med en lokal runner og hash-basert tillitsgodkjenning.
- To faste menneskelige porter for plan og leveranse, samt en egen tillitsport ved nye eller endrede verifiseringsprofiler.
- SHA-256-sporing av alle administrerte filer i `.factory/install.json`, med `--dry-run` og `--force` for trygg oppgradering og target-bytte.
- Deterministisk statusmaskin med kontrollerte overganger og maksimalt to automatiske reparasjonsrunder.
- Korte feature-planer og leveranserapporter på engelsk; brukerveiledning og svar på norsk.
- Read-only dashboard som automatisk viser riktige kommandoer for aktivt target, med Server-Sent Events og polling-fallback.
- Kun Python-standardbibliotek og statisk HTML/CSS/JavaScript. Ingen npm-, pip-, database- eller plugin-installasjon.
- Konfliktsikker installasjon i nye og eksisterende prosjekter.

## Forutsetninger

- Python 3.10 eller nyere.
- **OpenCode-target:** OpenCode V2 med Ollama-kobling konfigurert (sjekk modeller med `/models`).
- **Antigravity-target:** Antigravity CLI (`agy`) innlogget på personlig konto eller Workspace-konto (standardmodellene er gratisplan-kompatible `Gemini Helium`-modeller).
- Git anbefales for målprosjektet, men er ikke nødvendig for installasjonen eller dashboardet.

Ingen nøkler eller andre hemmeligheter lagres i dette repoet.

## Hurtigstart

`--target opencode|antigravity` er **påkrevd** ved ny installasjon (ingen skjult standard).

### Nytt prosjekt

```bash
mkdir my-project
cd my-project
git init
python3 ../sw-factory/install.py . --target opencode      # eller: --target antigravity
```

Start deretter i valgt verktøy:

- **OpenCode:** kjør `opencode` og start første feature med `/factory new Legg til eksport av resultater som CSV`.
- **Antigravity:** kjør `agy --agent factory` og start første feature med `/factory-new Legg til eksport av resultater som CSV`.

### Eksisterende prosjekt

```bash
python3 /path/to/sw-factory/install.py /path/to/existing-project --target antigravity --dry-run
python3 /path/to/sw-factory/install.py /path/to/existing-project --target antigravity
```

Installasjonen overskriver ikke prosjektets `AGENTS.md`, `README.md`, en eventuell rotfil `opencode.json` eller `verification/`.

Hvis en fil allerede finnes med annet innhold, avbrytes hele installasjonen før det skrives nye filer.

Installasjon i selve `sw-factory`-kildemappen er blokkert.

## Feature-for-feature

Kommandoene under viser OpenCode-syntaks; i Antigravity bruker du bindestrek i stedet for mellomrom (`/factory-new`, `/factory-approve`, `/factory-verification`, `/factory-revise`, `/factory-resume`, `/factory-status`).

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
- En godkjent og uendret verifiseringsprofil kjøres gjennom runneren uten en egen shell-forespørsel.
- En ny eller endret profil stopper ved `awaiting_verification_trust` uten å starte scriptet. Brukeren kan velge tillit, enkeltkommandoer eller blokkering.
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

## Verifiseringsprofiler og lokal runner

Et målprosjekt kan eie gjenbrukbare kontrollscripts og profiler. Fabrikken installerer den generelle runneren, men oppretter eller overskriver ikke prosjektets valideringslogikk.

```text
verification/
├── profiles.json
└── scripts/
    └── static.py
```

En profil har en fast kommando uten vilkårlige builder-argumenter. `files` må omfatte hovedscript og alle lokale helper-moduler som inngår i den kjørbare verktøykoden:

```json
{
  "schema_version": 1,
  "profiles": {
    "static": {
      "description": "Static project checks",
      "command": ["python3", "verification/scripts/static.py"],
      "files": ["verification/scripts/static.py"],
      "timeout_seconds": 120
    }
  }
}
```

Profilnavn bruker små bokstaver, tall og bindestrek. Filstier må være kanoniske, relative og uten symlinker. Kommandoen kjøres som et argumentarray, ikke gjennom `shell=True`, og må referere minst én av de hashede scriptfilene. Rotfiler i kommandoen må også stå i `files`. Inline-kjøring (`-c`/`-e`), modul-lastere (`-m` og tilsvarende) og absolute script-operander avvises.

Planner dokumenterer valideringen i `feature.md` og lager en maskinlesbar `verification.json` i samme feature-katalog:

```json
{
  "schema_version": 1,
  "profiles": [
    { "name": "static", "action": "use" }
  ]
}
```

`action` er `use` for en eksisterende profil eller `create_or_update` når planen også omfatter endring av prosjektets profil/script. Plangodkjenning validerer at hver `use`-profil finnes og at hash-grunnlaget kan leses, men godkjenner ikke hashen til script som ennå ikke er laget. `create_or_update` kan derfor brukes for en profil som skal opprettes. Eldre features uten filen har ingen automatisk profilkjøring.

Builder kjører bare den smale runner-kommandoen:

```bash
python3 .factory/tools/verify.py F001 static
```

Runneren kontrollerer status, godkjent planomfang, profil og en SHA-256-hash av profildefinisjon og oppgitte filer. Den returnerer JSON med blant annet `passed`, `failed`, `timeout`, `error`, `trust_required`, `trust_rejected` eller `not_in_plan`. Policy-resultater er ikke testresultater. Standard output og standard error tømmes kontinuerlig med et fast tak på lagret output. På POSIX kjøres profilen i egen prosessgruppe; gjenværende prosessbarn avsluttes ved timeout, normal avslutning og avbrudd i runneren.

Ved `trust_required` registrerer factory den konkrete forespørselen og stopper uten å starte scriptet. Før avgjørelsen skal brukeren få profilens beskrivelse, `verification/profiles.json`, hver hashet script-/helper-sti, nøyaktig kommando, årsak og full hash. Dashboardet viser samme kontekst under feature-detaljene. Brukeren må gjennomgå disse filene før `trust`. Brukeren velger deretter:

```text
/factory verification F001 trust
/factory verification F001 guarded
/factory verification F001 block
```

- `trust` lagrer hashen lokalt og fortsetter builder gjennom runneren.
- `guarded` lagrer ikke tillit. Builder bruker direkte kontrollkommandoer med vanlige shell-godkjenninger.
- `block` stopper arbeidet uten å kjøre profilen.

Tillitsdatabasen ligger i `.factory/local/verification-approvals.json`, er Git-ignorert og kan ikke redigeres av builder. Avslag registreres per feature slik at samme versjon ikke løkke-spør i den featuren. Et slikt avslag har presedens selv om en annen feature senere stoler på samme versjon; bare eksplisitt omgjøring i den avslåtte featuren fjerner avslaget. En endret profil eller en endret verktøyfil får ny hash og krever ny tillit før automatisk kjøring. `guarded` og `block` kan fortsatt brukes hvis filen endres eller forsvinner mens forespørselen venter.

**Runneren er ikke en sandkasse.** Et lokalt godkjent script har den kjørende brukerens rettigheter. Hash-kontrollen binder godkjenningen til bestemt innhold; den gjør ikke skadelig kode trygg. `shell: * → ask` bør derfor beholdes for alle direkte kommandoer.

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

| Agent | OpenCode (Ollama) | Antigravity (modell-tier) | Rolle |
|---|---|---|---|
| `factory` | `ollama/glm-5.4:cloud#low` | `inherit` | Orkestrerer og eier statusoverganger; skriver ikke produksjonskode. |
| `planner` | `ollama/glm-5.4:cloud#high` | `inherit` | Lager omfang, akseptkriterier, plan og valideringsstrategi. |
| `builder` | `ollama/deepseek-v4.1-flash:cloud#low` | `flash` | Implementerer og kjører relevante tester. |
| `reviewer` | `ollama/glm-5.3-flash:cloud#low` | `flash` | Kontrollerer faktisk diff og testbevis uten å redigere. |

Modellvalgene ligger under `template/opencode/.opencode/agents/` og `template/antigravity/.agents/agents/` i dette repoet. Antigravity godtar kun tier-verdier (`inherit`, `flash_lite`, `flash`, `pro`) i agent-frontmatter; velg konkret øktmodell med f.eks. `agy --agent factory --model gemini-helium-low` (gratisplan-kompatibel).

Agentfilene administreres av installasjonsprogrammet og spores med SHA-256 i `.factory/install.json`. Lokale endringer blokkerer stille overskriving eller sletting ved `--upgrade` / target-bytte (bruk `--force` hvis du eksplisitt vil overskrive).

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
    ├── verification.md
    ├── revise.md
    ├── resume.md
    └── status.md
.factory/
├── README.md
├── FACTORY.md
├── config.json
├── install.json
├── local/verification-approvals.json  # Lokal tillit, ignorert av Git
├── tools/
└── features/
    └── F001-example/
        ├── feature.md        # Kan versjonshåndteres
        ├── verification.json # Godkjent profilomfang, kan versjonshåndteres
        ├── report.md         # Kan versjonshåndteres
        ├── state.json        # Lokal, ignorert av Git
        └── events.jsonl      # Lokal, ignorert av Git
verification/                  # Prosjekteide profiler/scripts, ikke fabrikkadministrert
```

`feature.md`, `verification.json` og `report.md` er de varige, lesbare feature-artefaktene. `state.json` og `events.jsonl` er lokal kjøretilstand og skal ikke redigeres manuelt. Bruk fabrikkens CLI slik at overganger og hendelser forblir konsistente. Prosjekteide filer under `verification/` og lokal profiltillit under `.factory/local/` berøres ikke av fabrikkoppgraderinger.

## Oppgradering og bytte av target

Vanlig oppgradering (beholder aktivt `target` fra `.factory/install.json`; eldre v1-manifester uten `target` tolkes som `opencode`):

```bash
python3 /path/to/sw-factory/install.py /path/to/project --upgrade --dry-run
python3 /path/to/sw-factory/install.py /path/to/project --upgrade
```

Bytte mellom `opencode` og `antigravity` i et eksisterende prosjekt:

```bash
python3 /path/to/sw-factory/install.py /path/to/project --upgrade --target=antigravity --dry-run
python3 /path/to/sw-factory/install.py /path/to/project --upgrade --target=antigravity
```

Oppgraderingen og target-byttet:

- oppdaterer delte verktøy og dokumentasjon under `.factory/`;
- fjerner administrerte filer (og tomme mapper) fra forrige target når du bytter mellom `opencode` og `antigravity`;
- bruker SHA-256-hasher i `.factory/install.json` (schema v2) slik at lokalt endrede administrerte filer ikke overskrives eller slettes uten `--force`;
- bevarer `.factory/config.json`, `.factory/features/`, `.factory/local/`, prosjektets `verification/`, `AGENTS.md`, eventuell rotfil `opencode.json` og kildekode;
- lar deg migrere sømløst fra eldre v1-manifester uten `file_hashes` (sporing starter fra første v2-oppgradering).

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
- Det medfølgende oppsettet har `shell: * → ask` som generell fallback. Builders egne regler beholder denne fallbacken og gir bare smale unntak for `verify.py`, `git status` og `git diff`.
- Runneren godtar bare feature-ID og profilnavn; tillitsdatabasen og state-CLI-en er stengt for automatisk builder-bruk. Alternative interpreterstier og inline-kommandoer krever derfor vanlig menneskelig godkjenning.
- Lokal hash-tillit er ikke Docker-isolasjon. Gjennomgå script og diff før `trust`.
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

Testene dekker statusoverganger, plan- og sluttgodkjenning, profilhash og tillitsport, revisjon, reparasjonsgrense, lokal prosesskjøring, installasjon, oppgradering, HTTP-API, read-only-håndheving og SSE.

## Bevisste avgrensninger i første versjon

- Ingen parallell implementering eller automatisk kø.
- Ingen godkjenningsknapper eller andre skriveoperasjoner i dashboardet.
- Ingen automatisk gjenopptak av modellarbeid mens fabrikken venter på deg; din beslutningskommando fortsetter arbeidet.
- Ingen container- eller nettverksisolasjon for lokale verifiseringsprofiler.
- Ingen tokenregnskap per feature ennå.
- Ingen automatisk commit, push eller deploy.

Dette gjør første versjon enklere å verifisere og rimeligere å kjøre. Utvid heller etter erfaring fra reelle features enn å begynne med en permanent autonom prosess.
