# DIPUL-Geozonen-JSON: kompaktes Verarbeitungsschema

Untersucht wurde `UASZones_DEU_2026-07-09_2026-06-17T0000Z.json`
(ca. 1,20 GB, 88.599 Features). Die Datei ist eine GeoJSON-`FeatureCollection`
mit DIPUL-Erweiterungen, insbesondere einer vertikalen Schicht je Geometrie.
Alle unten als vorhanden beschriebenen Felder kommen in diesem Export bei jedem
Feature vor. Zukünftige Exporte können trotzdem neue Enumwerte oder Felder
enthalten.

## Dokumentstruktur

| Pfad | Typ | Bedeutung / beobachtete Werte |
|---|---|---|
| `type` | String | immer `"FeatureCollection"` |
| `name` | String | `"dipul_ed318"` |
| `metadata.validFrom` | ISO-8601-String | Beginn des Gültigkeitsfensters, UTC |
| `metadata.validTo` | ISO-8601-String | Ende des Gültigkeitsfensters, UTC |
| `metadata.provider` | `LocalizedText[]` | Datenanbieter |
| `features` | `Feature[]` | 88.599 Einträge in diesem Export |

Beispiel:

```json
{
  "type": "FeatureCollection",
  "name": "dipul_ed318",
  "metadata": {
    "validFrom": "2026-07-09T00:00:00Z",
    "validTo": "2026-08-06T00:00:00Z",
    "provider": [
      {"text": "DFS Deutsche Flugsicherung GmbH", "lang": "de-DE"}
    ]
  },
  "features": []
}
```

## Feature

| Feld | Typ | Bedeutung / beobachtete Werte |
|---|---|---|
| `type` | String | immer `"Feature"` |
| `id` | String | eindeutige ID; kann rein numerisch aussehen, daher nicht als Zahl lesen |
| `geometry` | `Geometry` | horizontale und vertikale Ausdehnung |
| `properties` | `Properties` | fachliche Bedeutung der Zone |

In diesem Export sind `id`, `properties.identifier` und
`properties.extendedProperties.externalReference` bei allen Features identisch.
IDs sind innerhalb der Datei eindeutig. Dies ist praktisch, sollte aber nicht
anstelle des jeweiligen Feldes als dauerhaftes Schema-Versprechen behandelt
werden.

### Geometry

```text
Geometry.coordinates = Polygon[]
Polygon              = LinearRing[]
LinearRing           = Position[]
Position             = [longitude, latitude]
```

| Feld | Typ | Bedeutung / beobachtete Werte |
|---|---|---|
| `type` | String | in diesem Export nur `"MultiPolygon"` |
| `coordinates` | `number[][][][]` | GeoJSON-Koordinaten in der Reihenfolge Länge, Breite |
| `layer.lower` | Zahl | Untergrenze; hier immer `0.0` |
| `layer.lowerReference` | String | hier immer `"AGL"` (über Grund) |
| `layer.upper` | Zahl | Obergrenze |
| `layer.upperReference` | String | `"AGL"` oder `"AMSL"` (über mittlerem Meeresspiegel) |
| `layer.uom` | String | `"m"` oder `"ft"` |

Die GeoJSON-Ringregeln gelten: Der erste Ring eines Polygons ist die Außenkontur,
weitere Ringe sind Löcher; der erste und letzte Punkt eines Rings sind gleich.
Alle Positionen dieses Exports haben genau zwei Komponenten. Es gibt keine
separate CRS-Angabe; die Koordinaten sind wie bei GeoJSON als WGS-84-Längen- und
Breitengrade zu verarbeiten.

Horizontale und vertikale Prüfung müssen getrennt erfolgen. Insbesondere dürfen
Höhen mit verschiedenen Einheiten oder Referenzen nicht direkt verglichen
werden. Ein Layer kann z. B. unten `0 ft AGL`, oben aber `2000 ft AMSL` verwenden.

### Properties

| Feld | Typ | Bedeutung / beobachtete Werte |
|---|---|---|
| `identifier` | String | fachliche ID |
| `country` | String | ISO-3166-1-Alpha-3; hier `"DEU"` |
| `name` | `LocalizedText[]` | ein oder mehrere Zonennamen; hier 1 bis 30 |
| `type` | String | hier immer `"REQ_AUTHORIZATION"` |
| `variant` | String | hier immer `"COMMON"` |
| `reason` | `string[]` | ein bis drei Gründe, siehe Enums |
| `otherReasonInfo` | `LocalizedText[]` | hier genau ein Rechtsgrundlagen-Text |
| `zoneAuthority` | `ZoneAuthority[]` | hier genau `{ "purpose": "AUTHORIZATION" }` |
| `extendedProperties` | Objekt | DIPUL-spezifische Zusatzdaten |

`LocalizedText` hat stets die Form:

```json
{"text": "MOENCHENGLADBACH (CTR)", "lang": "de-DE"}
```

`lang` ist ein Sprach-Tag. Beobachtet wurden `de-DE`/`en-GB` sowie in
`generatedName` die kürzeren Tags `de`/`en`.

### ExtendedProperties

| Feld | Typ | Bedeutung |
|---|---|---|
| `externalReference` | String | externe Referenz; hier gleich der Feature-ID |
| `generatedName` | `LocalizedText[][]` | je `name`-Eintrag eine Gruppe; hier jeweils `de` und `en` |
| `links` | `Link[]` | hier je ein deutscher und englischer Verweis |
| `typeCode` | String | genauere DIPUL-Kategorie, siehe Enums |

`Link` besteht aus den Stringfeldern `text`, `lang` und `url`. URLs und Texte
sollten als Quelldaten behandelt und nicht beim Einlesen korrigiert oder aus
anderen Feldern neu erzeugt werden.

Bei mehreren Namen ist die Gruppierung relevant:

```json
{
  "name": [
    {"text": "Botschaft der Französischen Republik", "lang": "de-DE"},
    {"text": "Botschaft der Republik Polen", "lang": "de-DE"}
  ],
  "generatedName": [
    [
      {"text": "Botschaft der Französischen Republik", "lang": "de"},
      {"text": "Botschaft der Französischen Republik", "lang": "en"}
    ],
    [
      {"text": "Botschaft der Republik Polen", "lang": "de"},
      {"text": "Botschaft der Republik Polen", "lang": "en"}
    ]
  ]
}
```

## Beobachtete Enums

`reason`:

```text
AIR_TRAFFIC, NATURE, NOISE, POPULATION, PRIVACY, SENSITIVE
```

Die Reihenfolge und Kombination der Gründe ist fachlich nicht als exklusiver
Enumwert zu interpretieren; die Werte einzeln auswerten.

`extendedProperties.typeCode`:

```text
BAHNANLAGE, BEHOERDE, BINNENWASSERSTRASSE, BSL-4-LABOR,
BUNDESAUTOBAHN, BUNDESSTRASSE, DIPLOMATISCHE_VERTRETUNG, FFH-GEBIET,
FLUGHAFEN, FLUGBESCHRAENKUNGSGEBIET, FLUGPLATZ, FREIBAD,
INDUSTRIEANLAGE, INTERNATIONALE_ORGANISATION, JUSTIZVOLLZUGSANSTALT,
KONTROLLZONE, KRAFTWERK, KRANKENHAUS, MILITAERISCHE_ANLAGE,
NATIONALPARK, NATURSCHUTZGEBIET, POLIZEI, SCHIFFFAHRTSANLAGE,
SEEWASSERSTRASSE, SICHERHEITSBEHOERDE, STROMLEITUNG, UMSPANNWERK,
VOGELSCHUTZGEBIET, WINDKRAFTANLAGE, WOHNGRUNDSTUECK
```

Parser sollten unbekannte künftige Enumwerte erhalten und als „nicht bekannt“
behandeln, statt den gesamten Import abzubrechen.

## Gekürztes produktives Feature

Der folgende JSONC-Auszug zeigt echte Werte; Koordinaten und URLs sind
absichtlich gekürzt. Der Ausschnitt ist daher kein eigenständig parsebares JSON:

```jsonc
{
  "type": "Feature",
  "id": "2069",
  "geometry": {
    "type": "MultiPolygon",
    "layer": {
      "upper": 2000.0,
      "upperReference": "AMSL",
      "lower": 0.0,
      "lowerReference": "AGL",
      "uom": "ft"
    },
    "coordinates": [[[[6.46163123, 51.31842056], /* ... */]]]
  },
  "properties": {
    "identifier": "2069",
    "country": "DEU",
    "name": [{"text": "MOENCHENGLADBACH (CTR)", "lang": "de-DE"}],
    "type": "REQ_AUTHORIZATION",
    "variant": "COMMON",
    "reason": ["AIR_TRAFFIC"],
    "otherReasonInfo": [
      {"text": "§ 21h, Abs. 3 (9.) LuftVO", "lang": "de-DE"}
    ],
    "zoneAuthority": [{"purpose": "AUTHORIZATION"}],
    "extendedProperties": {
      "externalReference": "2069",
      "generatedName": [[
        {"text": "MOENCHENGLADBACH (CTR)", "lang": "de"},
        {"text": "MOENCHENGLADBACH (CTR)", "lang": "en"}
      ]],
      "links": [
        {"text": "Kontrollzonen", "lang": "de-DE", "url": "https://dipul.de/..."},
        {"text": "Control zones", "lang": "en-GB", "url": "https://dipul.de/..."}
      ],
      "typeCode": "KONTROLLZONE"
    }
  }
}
```

## Hinweise für eine produktive Implementierung

- Einen Streaming-JSON-Parser verwenden. Einzelne Features können ebenfalls
  sehr groß sein: beobachtet wurden bis zu 2.463 Polygone in einem Feature,
  bis zu 147 Ringe pro Polygon und bis zu 68.954 Punkte in einem Ring.
- Geometrien nicht vereinfachen, runden oder in eine Projektion umrechnen, wenn
  das nicht ausdrücklich Teil der Anwendung ist.
- Überlappende Features separat behalten; mehrere Beschränkungen können für
  denselben Ort gelten.
- ISO-Zeitstempel als UTC-Zeitpunkte lesen und vor Nutzung der Daten das
  `metadata`-Gültigkeitsfenster prüfen. Die genaue Inklusiv-/Exklusiv-Semantik
  der Grenzen ist nicht im JSON kodiert.
- Alle IDs als Strings und Zahlen als mindestens IEEE-754-Double verarbeiten.
- Unbekannte Felder tolerieren und unbekannte Enumwerte verlustfrei erhalten.
- Bei strikter Validierung zunächst gegen dieses beobachtete Schema validieren,
  aber Änderungen in späteren DIPUL-Exporten explizit melden statt sie still zu
  verwerfen.
