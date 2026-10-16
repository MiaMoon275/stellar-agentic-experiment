# Zielauswahl und Interaktion

## Zentrale Laufzeitobjekte
`TargetManager` ist die einzige Quelle für registrierte interaktive Instanzen und die aktuelle Auswahl. Die Instanz-ID ist eindeutig; `asset_id` darf bei mehreren Instanzen desselben Assets gleich sein. Ein `TargetObject` hält Anzeigename, Kategorie, Position, Kollisionsradius, Interaktivität, Fraktion, Aktivitäts-/Zerstörungsstatus, Scene-Node-Referenz und optional den Laufzeit-Schadensstatus. Testwürfel werden nicht registriert.

Schilde und Hülle sind Laufzeitwerte in `DamageSystem`, nicht in der gemeinsam genutzten Assetdefinition. Der Ziel-Datensatz referenziert bei Schaden geeigneten Objekten deren Status. Die `configs.damage`-Maximalwerte des `interceptor_mk1` werden beim Erzeugen der Spielerinstanz geladen; Platzhalterwerte sind ausdrücklich Testdaten.

## 3D-Auswahl
`camera_world_ray` verwendet `camLens.extrude` mit der tatsächlichen Mausposition und Kamera-Transformation. Der Ray wird gegen die registrierten Kollisionssphären geprüft; dekorative Würfel sind nicht in diesem Register. Treffer werden nach Entfernung ausgewertet, nur interaktive, aktive und nicht zerstörte Objekte kommen infrage.

Die linke Maustaste wird beim Loslassen ausgewertet. Bis zu 4 Pixel Mausweg gilt sie als Klick; darüber bleibt sie ausschließlich Flugsteuerung. Die Klickposition wird vor dem Cursor-Capture gespeichert, sodass die Joystick-Rezentrierung den Auswahlstrahl nicht verschiebt.

Ein Klick auf Leerraum löscht die Auswahl. Entfernen eines Ziels löscht die Auswahl ebenfalls. Auswahl verändert weder Feuerfreigabe noch Schussrichtung.

## Objektliste (spätere GUI-Phase)
Eine künftige Listenzeile enthält eine Ziel-ID, keinen unabhängigen Zielzustand. Die Auswahl einer Zeile muss dieselbe `select_target(id)`-Aktion wie ein 3D-Treffer auslösen. Veraltete Zeilen dürfen nicht auswählbar sein; ein Doppelklick ist nicht erforderlich. Eine Objektliste ist derzeit nicht implementiert.

Filter ändern nur die angezeigten Zeilen, nicht die aktuelle Auswahl. Bleibt das ausgewählte Ziel durch einen Filter verborgen, bleibt seine ID ausgewählt. Die Objektliste ist noch nicht implementiert; der kompakte HUD-Prototyp liest dagegen bereits dieselbe aktuelle Zielauswahl.

## Rückmeldung
Die Runtime zeigt einen größenabhängigen Marker am ausgewählten Ziel. Er wird aus der aktuellen Ziel-ID abgeleitet, nicht als dauerhaftes Objektflag gespeichert. Das kompakte HUD zeigt Name sowie Schild-/Hüllenwerte rechts oben, solange ein aktives Ziel ausgewählt ist. Die vollständige HUD- und Objektlisten-Integration bleibt offen.

Wird ein ausgewähltes Objekt entfernt, löscht der `TargetManager` die Auswahl; der Marker wird beim nächsten Runtime-Update verborgen. Eine spätere GUI muss HUD und Liste aus demselben Zustand aktualisieren.

## Erweiterbarkeit und Sicherheit
Gegner, Stationen, Tore und andere Objekte verwenden dasselbe Zielprotokoll. Klassenverhalten gehört nicht in GUI-Widgets. Ziele sind nicht automatisch angreifbar; Feuer und Auswahl sind getrennte Aktionen.

## Independent weapon and target systems
`TargetManager` verwaltet eindeutige Weltinstanzen und genau eine explizite Ziel-ID. Der Interaktionsadapter projiziert den Klick durch die aktive Panda3D-Kameralinse und wählt die nächste interaktive Kollisionssphäre; Leerraum löscht die Auswahl. Das Waffensystem liest diesen Zustand nicht.

Das sichtbare, schlichte Waffenfadenkreuz folgt der aktuellen Mausposition und verwendet dieselbe Bildschirmkoordinate wie der Kamerastrahl. Während linker Maus-Capture aktiv ist, wird der physische Zeiger zentriert; das bewegliche Joystick-Kreuz bleibt ausschließlich Steuerungsfeedback und ist nicht das Waffenziel. Die Runtime bestimmt entlang des Kamerastrahls den Eintrittspunkt des nächsten aktiven, interaktiven registrierten Kollisionssphärenziels. Trifft der Strahl kein Ziel, liegt der Zielpunkt stabil 1000 m entlang des Strahls.

Halten der rechten Maustaste sendet eine Feueranfrage an jede aktive montierte Waffe. Jede Waffe berechnet ihre Flugrichtung von ihrer transformierten Mündung zum gemeinsamen Weltzielpunkt; damit konvergieren versetzte Mündungen, statt parallele Mausstrahlen zu erzeugen. Pro Waffe werden Feuerkegel und Eigenschiff-Blockierung gegen diese tatsächliche Richtung geprüft. Auswahl startet kein Feuer, steuert keine Projektile und bindet sie nicht an ein Ziel. Bei Fokusverlust werden gehaltene Eingaben gelöscht und neue Feueranfragen blockiert. Eine GUI-Fokusunterdrückung wird ergänzt, wenn GUI-Steuerelemente vorhanden sind; solche Controls gibt es derzeit nicht.

Jede montierte Waffe verwendet den Anchor-Transform und den modul-lokalen `muzzle_offset`. `firing_cone_angle` ist der maximal zulässige Winkel (Halbwinkel) zwischen Waffenachse und der individuellen Richtung von der Mündung zum Weltzielpunkt. Cooldowns gelten pro Anchor mit `1 / fire_rate` Sekunden. Eine Anfrage außerhalb des Kegels oder mit blockierter Eigenschiffgeometrie weist nur den Schuss dieser Waffe ab.

Vor dem Erzeugen wird die individuelle Mündungs-Zielstrecke gegen die transformierten Dreiecksnetze von Rumpf und montierten Modulen geprüft. Eine AABB-Vorprüfung und ein beim Szenenaufbau erzeugter BVH begrenzen die Kandidaten; der finale Test bleibt ein zweiseitiger Dreiecks-Raytest. Das eigene Schiff wird nicht pauschal ignoriert. Projektile bewegen sich mit konfigurierter Geschwindigkeit und `dt` entlang ihrer beim Abschuss festgelegten Mündungs-Zielrichtung, enden beim ersten interaktiven Sphärentreffer, bei maximaler Reichweite oder nach Ablauf ihrer Lebenszeit und erzeugen genau ein Schadensereignis. `DamageSystem` verbraucht zuerst Schild, dann Hülle. Testweltwerte sind Testdaten, keine Balancewerte.

Projektile ignorieren ihre Besitzerinstanz bei der Trefferprüfung. Ihre einmal berechnete Richtung bleibt nach dem Abschuss unverändert. Die Runtime zeichnet einen leuchtenden Kern mit kurzem Trail; Visual-Knoten werden aus einem auf 128 Einträge begrenzten Pool wiederverwendet. Fadenkreuz und Zielpunkt bestimmen keine Treffer oder Schäden: Kollision, Reichweite, Lebensdauer und bestätigtes Schadensereignis bleiben maßgeblich.

Die rendererunabhängigen Komponenten liegen in `game/target_system.py`, `game/interaction.py`, `game/weapons.py` und `game/damage.py`; `game/runtime.py` adaptiert Kamerastrahlen, Zielpunkt-Schnitt, Montage-NodePaths, Fadenkreuz und Projektilvisuals.

## Abnahmekriterien
- Ein Klick auf ein interaktives Testobjekt wählt dessen eindeutige Instanz-ID; Asset-ID und Instanz-ID bleiben getrennt.
- 3D-Klickauswahl und Feuer sind unabhängig; die Auswahl richtet keine Projektile aus.
- Nichtinteraktive Objekte werden nicht ausgewählt; ein Leerraumklick löscht die Auswahl.
- Bei überlappenden Treffern gewinnt das nächste interaktive Ziel.
- Ein Klick mit höchstens 4 Pixel Mausweg wird ausgewertet; ein Drag bleibt Flugsteuerung.
- Spielerposition, Scene-Node und Damage-State stimmen mit dem registrierten Laufzeitobjekt überein; Maßwürfel sind nicht registriert.
- Zerstörung entfernt Ziel und Schadensstatus; ein zerstörtes Spielerschiff stoppt Eingaben und wird aus der Szene ausgeblendet.
- Automatisierte Checks: `python -B -m unittest discover -s tests -v` und `python -B main.py --validate`. Sichtbare Maus-, Fokus- und Projektilkontrollen erfordern einen Desktop-Lauf.
- Objektlisten- und Filter-Abnahmekriterien gelten erst nach Implementierung der entsprechenden GUI-Arbeitspakete. Der aktuelle kompakte HUD-Prototyp zeigt den ausgewählten Zielstatus; die Abnahmekriterien für das vollständige HUD gelten weiterhin erst nach Abschluss dieses GUI-Arbeitspakets.
