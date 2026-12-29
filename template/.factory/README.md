# Lokal Software Factory

Start OpenCode i prosjektroten. Standardagenten er `factory`.

## Arbeidsflyt

```text
/factory new Kort beskrivelse av featuren
/factory approve F001
/factory approve F001
```

Første godkjenning gjelder planen. Andre godkjenning gjelder ferdig implementering, verifisering og review. Bruk faktisk feature-ID fra OpenCode. Hvis en ny eller endret verifiseringsprofil stopper arbeidet underveis, bruk i stedet den konkrete `/factory verification ...`-beslutningen som vises.

Be om endringer eller fortsett etter en blokkering:

```text
/factory revise F001 Beskriv hva som må endres
/factory resume F001
/factory status
/factory status F001
```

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

Dashboardet er read-only og oppdateres med Server-Sent Events. Ingen agent eller modell kjøres mens du ser på det. Stopp serveren med Ctrl+C.

## Midlertidige verifiseringsfiler

Bruk kun `/tmp/opencode/` for midlertidige filer. Dette området har unntak fra eksternkatalog- og lese/skrivegodkjenning. Resten av `/tmp` og andre områder utenfor repoet krever fortsatt godkjenning. Prosjektets shell-regler gjelder fortsatt for testkommandoer. Ikke legg hemmeligheter her eller følg ukjente symlenker.

## Verifiseringsprofiler

Prosjektet kan eie scripts og `verification/profiles.json`. Planner velger godkjente profiler i feature-katalogens `verification.json`, og builder kjører dem gjennom:

```bash
python3 .factory/tools/verify.py F001 static
```

En ny eller endret profil/scriptversjon krever menneskelig tillit før den kjøres. Forespørselen viser profilbeskrivelse, `verification/profiles.json`, alle hashede script-/helper-stier, kommando, årsak og hash. Gjennomgå disse konkrete filene før `trust`:

```text
/factory verification F001 trust
/factory verification F001 guarded
/factory verification F001 block
```

`trust` lagrer den eksakte SHA-256-hashen lokalt og fortsetter builder. `guarded` bruker direkte kommandoer med normale shell-godkjenninger uten å lagre tillit. `block` stopper arbeidet. Profilens `files` må dekke scriptet i kommandoen og alle lokale helper-moduler i verifiseringsverktøyet. Inline-/modulkjøring og absolute script-stier avvises. Output lagres med et fast tak, og på POSIX ryddes prosessgruppen ved timeout, normal avslutning og avbrudd i runneren.

Lokal tillit lagres i `.factory/local/verification-approvals.json`, som er Git-ignorert og stengt for builder. Ikke rediger filen manuelt. Runneren er ikke en sandkasse; gjennomgå scriptet før du velger `trust`.

## Filer

- `features/Fxxx-.../feature.md`: forespørsel, omfang, akseptkriterier og plan.
- `features/Fxxx-.../verification.json`: planlagt og godkjent profilomfang.
- `features/Fxxx-.../report.md`: implementasjon, verifisering, review og menneskelige beslutninger.
- `state.json` og `events.jsonl`: lokal kjøretilstand, ignorert av Git.
- `config.json`: lokal dashboard-port og grense for automatisk reparasjon.
- `local/verification-approvals.json`: lokal, Git-ignorert tillit til eksakte profilversjoner.
- `tools/`: installert Python-verktøy; administreres av installasjonsprogrammet.
- `verification/`: prosjekteide profiler og scripts; administreres ikke av fabrikken.

Feature-Markdown kan versjonshåndteres. Ikke rediger `state.json` eller `events.jsonl` manuelt; bruk CLI-en gjennom fabrikkagenten.
