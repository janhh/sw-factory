# Lokal Software Factory

Start OpenCode i prosjektroten. Standardagenten er `factory`.

## Arbeidsflyt

```text
/factory new Kort beskrivelse av featuren
/factory approve F001
/factory approve F001
```

Første godkjenning gjelder planen. Andre godkjenning gjelder ferdig implementering, verifisering og review. Bruk faktisk feature-ID fra OpenCode.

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

## Filer

- `features/Fxxx-.../feature.md`: forespørsel, omfang, akseptkriterier og plan.
- `features/Fxxx-.../report.md`: implementasjon, verifisering, review og menneskelige beslutninger.
- `state.json` og `events.jsonl`: lokal kjøretilstand, ignorert av Git.
- `config.json`: lokal dashboard-port og grense for automatisk reparasjon.
- `tools/`: installert Python-verktøy; administreres av installasjonsprogrammet.

Feature-Markdown kan versjonshåndteres. Ikke rediger `state.json` eller `events.jsonl` manuelt; bruk CLI-en gjennom fabrikkagenten.
