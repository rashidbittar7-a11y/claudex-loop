# Claudex-Loop in GitHub Actions

Bei jedem Pull Request auf `main` prüfen Claude und Codex die Änderung unabhängig voneinander,
und die Tests laufen auf Linux, Windows und macOS. Gibt es Befunde oder rote Tests, korrigiert
ein Modell den Branch, danach wird alles neu geprüft.

| Runde | Prüfung | Korrektur bei Befunden |
|---|---|---|
| 1 | Tests, Claude, Codex | Claude |
| 2 | Tests, Claude, Codex | Codex |
| 3 | Tests, Claude, Codex | keine, Ergebnis steht fest |

Das Ergebnis erscheint als Kommentar und als Status `Claudex Gate`. Grün wird er nur, wenn alle
Tests bestehen und beide Modelle `APPROVED` melden. Fehlende oder ungültige Antworten zählen
nie als Zustimmung. Gemergt wird nie automatisch.

## Einrichtung

1. **Actions**: Workflows aktivieren (bei Forks anfangs aus).
2. **Settings → Secrets and variables → Actions → Secrets**: `ANTHROPIC_API_KEY` und `OPENAI_API_KEY`.
3. Diesen Branch nach `main` mergen.
4. **Settings → Rules → Rulesets → New ruleset → Import a ruleset**: `main-ruleset.json`.
5. **Settings → Secrets and variables → Actions → Variables**: `CLAUDEX_ENABLED` = `true`.

Ausschalten: `CLAUDEX_ENABLED` löschen. Erneut starten: PR schließen und wieder öffnen.

## Grenzen

- **Schleifen**: höchstens 2 Korrekturen pro Lauf und 6 pro PR (`MAX_FIXES_PER_PR` in `loop.py`).
  Pushes des Loops starten keinen neuen Lauf. Ein neuer Push von dir bricht den alten Lauf ab.
- **Kosten**: Claude ist auf 5 USD pro Review und 10 USD pro Korrektur begrenzt. Für Codex gibt
  es hier nur Zeitlimits, daher ein Budget im OpenAI-Projekt setzen.
- **Rechte**: Jobs mit KI oder Repository-Code haben kein Schreibrecht. Korrekturen kommen als
  Patch in einen eigenen Job ohne API-Schlüssel. Änderungen an `.github/` und an Agent-Dateien
  werden verworfen.
- **Fork-PRs** erhalten keine Secrets und werden nicht von den Modellen geprüft.
- **Eigene PRs** kann man auf GitHub nicht selbst genehmigen. Dafür erlaubt das Ruleset Admins,
  einen PR bewusst per Bypass zu mergen. Der Bypass übergeht auch ein rotes `Claudex Gate`.
