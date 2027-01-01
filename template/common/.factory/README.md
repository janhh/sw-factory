# Lokal Software Factory

Aktivt adapter-target (OpenCode eller Antigravity) er registrert i `.factory/install.json`.

## Arbeidsflyt

### OpenCode (`--target opencode`)

Start med `opencode` i prosjektroten (standardagent: `factory`):

```text
/factory new Kort beskrivelse av featuren
/factory approve F001
/factory approve F001
/factory verification F001 trust   # eller guarded / block
/factory revise F001 Beskriv hva som må endres
/factory resume F001
/factory status
/factory status F001
```

### Antigravity (`--target antigravity`)

Start med `agy --agent factory` i prosjektroten:

```text
/factory-new Kort beskrivelse av featuren
/factory-approve F001
/factory-approve F001
/factory-verification F001 trust   # eller guarded / block
/factory-revise F001 Beskriv hva som må endres
/factory-resume F001
/factory-status
/factory-status F001
```

Første godkjenning gjelder planen. Andre godkjenning gjelder ferdig implementering, verifisering og review. Bruk faktisk feature-ID. Hvis en ny eller endret verifiseringsprofil stopper arbeidet underveis, bruk i stedet den konkrete `verification`-beslutningen som vises.

Tokenfri råstatus fra terminalen:

```bash
python3 .factory/tools/factory.py list
python3 .factory/tools/factory.py show F001
```

## Dashboard

```bash
python3 .factory/tools/factory.py dashboard
# http://127.0.0.1:8765
```

Dashboardet leser aktivt `target` fra `.factory/install.json` og viser tilhørende neste-steg-kommandoer. Det er read-only og oppdateres med Server-Sent Events. Ingen agent eller modell kjøres mens du ser på det. Stopp serveren med Ctrl+C.

## Midlertidige verifiseringsfiler

Bruk kun det dedikerte området for aktiv adapter (`/tmp/opencode/` for OpenCode eller `/tmp/sw-factory/` for Antigravity). Resten av `/tmp` og andre områder utenfor repoet krever fortsatt godkjenning. Prosjektets shell-regler gjelder fortsatt for testkommandoer. Ikke legg hemmeligheter her eller følg ukjente symlenker.

## Verifiseringsprofiler

Prosjektet kan eie scripts og `verification/profiles.json`. Planner velger godkjente profiler i feature-katalogens `verification.json`, og builder kjører dem gjennom:

```bash
python3 .factory/tools/verify.py F001 static
```

En ny eller endret profil/scriptversjon krever menneskelig tillit før den kjøres. Forespørselen viser profilbeskrivelse, `verification/profiles.json`, alle hashede script-/helper-stier, kommando, årsak og hash. Gjennomgå disse konkrete filene før `trust`.

`trust` lagrer den eksakte SHA-256-hashen lokalt og fortsetter builder. `guarded` bruker direkte kommandoer med normale godkjenninger uten å lagre tillit. `block` stopper arbeidet. Lokal tillit lagres i `.factory/local/verification-approvals.json`, som er Git-ignorert og stengt for builder. Runneren er ikke en sandkasse; gjennomgå scriptet før du velger `trust`.

## Filer

- `features/Fxxx-.../feature.md`: forespørsel, omfang, akseptkriterier og plan.
- `features/Fxxx-.../verification.json`: planlagt og godkjent profilomfang.
- `features/Fxxx-.../report.md`: implementasjon, verifisering, review og menneskelige beslutninger.
- `state.json` og `events.jsonl`: lokal kjøretilstand, ignorert av Git.
- `config.json`: lokal dashboard-port og grense for automatisk reparasjon.
- `install.json`: aktivt adapter-target, administrert filliste og SHA-256-hasher.
- `local/verification-approvals.json`: lokal, Git-ignorert tillit til eksakte profilversjoner.
- `tools/`: installert Python-verktøy; administreres av installasjonsprogrammet.
- `verification/`: prosjekteide profiler og scripts; administreres ikke av fabrikken.

Feature-Markdown kan versjonshåndteres. Ikke rediger `state.json` eller `events.jsonl` manuelt; bruk CLI-en gjennom fabrikkagenten.
