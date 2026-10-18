# Zielauswahl und Interaktion

## Zentrale Laufzeitobjekte
`TargetManager` ist die einzige Quelle für registrierte interaktive Instanzen und die aktuelle Auswahl. Die Instanz-ID ist eindeutig; `asset_id` darf bei mehreren Instanzen desselben Assets gleich sein. Ein `TargetObject` hält Anzeigename, Kategorie, Position, Kollisionsradius, Interaktivität, Targetability, Fraktion, Aktivitäts-/Zerstörungsstatus, Scene-Node-Referenz und optional den Laufzeit-Schadensstatus. `interactive` bleibt für Interaktion und Trefferregeln erhalten; `targetable` bestimmt separat, ob die Instanz als ausgewähltes/gelocktes Ziel erworben werden kann (Standard: `True`). Das eigene Spielerschiff ist `targetable=False`, bleibt aber interaktiv. Testwürfel werden nicht registriert.

Jedes platzierte Highway Gate wird als eigene interaktive, targetable Weltinstanz mit stabiler Instanz-ID und Kategorie `highway_gate` registriert. Der gemeinsame TargetManager muss es über 3D-Ray-Auswahl und die direkte ID-Auswahl erwerben können. Routenverfügbarkeit ist ein separater Zustand: ein beschädigtes Gate bleibt auswählbar, auch wenn es keine Durchfahrt erlaubt. Auswahl allein startet keine Highway-Einfahrt und erteilt keine Interaktionsfreigabe. Ein persistent bei null Hülle verborgenes Gate bleibt als Laufzeitinstanz erhalten; eine spätere ID-basierte Objektliste kann es weiterhin aufführen.

Schilde und Hülle sind Laufzeitwerte in `DamageSystem`, nicht in der gemeinsam genutzten Assetdefinition. Der Ziel-Datensatz referenziert bei Schaden geeigneten Objekten deren Status. Die `configs.damage`-Maximalwerte des `interceptor_mk1` werden beim Erzeugen der Spielerinstanz geladen; Platzhalterwerte sind ausdrücklich Testdaten.

## 3D-Auswahl
`camera_world_ray` verwendet `camLens.extrude` mit der tatsächlichen Mausposition und Kamera-Transformation. Der Ray wird gegen die registrierten Kollisionssphären geprüft; dekorative Würfel sind nicht in diesem Register. Treffer werden nach Entfernung ausgewertet, nur interaktive, targetable, aktive und nicht zerstörte Objekte kommen infrage. Nicht targetable Sphären werden beim Auswahl-Ray übersprungen, sodass ein gültiges Ziel dahinter auswählbar bleibt.

Die linke Maustaste wird beim Loslassen ausgewertet. Bewegung bis einschließlich 4 Pixel gilt als Klick am Loslasspunkt; größere Bewegung steuert ausschließlich das Schiff und löst keine Auswahl aus. Die absolute Pointerposition wird im Viewport auf den Lens-Ray abgebildet; sie wird weder begrenzt noch zentriert.

Ein Klick auf Leerraum löscht die Auswahl. Entfernen eines Ziels löscht die Auswahl ebenfalls. Auswahl verändert weder Feuerfreigabe noch Schussrichtung.

## Objektliste (spätere GUI-Phase)
Eine künftige Listenzeile enthält eine Ziel-ID, keinen unabhängigen Zielzustand. Die Auswahl einer Zeile muss dieselbe `select_target(id)`-Aktion wie ein 3D-Treffer auslösen. Veraltete Zeilen dürfen nicht auswählbar sein; ein Doppelklick ist nicht erforderlich. Eine Objektliste ist derzeit nicht implementiert.

Filter ändern nur die angezeigten Zeilen, nicht die aktuelle Auswahl. Bleibt das ausgewählte Ziel durch einen Filter verborgen, bleibt seine ID ausgewählt. Die Objektliste ist noch nicht implementiert; der kompakte HUD-Prototyp liest dagegen bereits dieselbe aktuelle Zielauswahl.

## Rückmeldung
Die Runtime präsentiert Auswahl unabhängig von Auswahlregeln mit vier getönten 2D-Eckstücken aus `content/textures/ui/target_marker.png`. Kamera- und Lens-Projektion erfolgen relativ zur tatsächlichen Kamera, nicht zur Schiffsausrichtung. Die Größe folgt der Projektion des Kollisionsradius mit einem konfigurierbaren Pixel-Mindestmaß; Lens-Projektionen außerhalb des Frustums behalten ihre projizierten Koordinaten zur Größen- und Richtungsberechnung. Der Marker bleibt unverändert und darf den Viewport überragen. Ein am Rand geklemmter Richtungshinweis erscheint erst, wenn die vollständigen projizierten Markergrenzen den sichtbaren Viewport nicht mehr schneiden. Teilweises Verlassen zeigt weiter nur den normalen Marker; erneuter Eintritt blendet den Richtungshinweis aus. Beide Anzeigen sind gegenseitig exklusiv. Für die Eckelemente gilt die Atlas-/API-Konvention ausdrücklich invertiert zur üblichen Bildschirmbenennung: `target_top_left`/`target_top_right` liegen unterhalb, `target_bottom_left`/`target_bottom_right` oberhalb des projizierten Zentrums. Diese Zuordnung nicht anhand der Namen vertauschen. `aspect2d` verwendet horizontal `[-aspect, +aspect]`, vertikal `[-1, +1]` und positives Z nach oben; Pixelabstände werden mit `2 / viewport_height` umgerechnet. Die Kamera blickt in Panda3D entlang lokalem `+Y`. Für Ziele hinter der Kamera projiziert die Anzeige `(camera_x, -camera_y, camera_z)`, sodass nur die Tiefe gespiegelt wird und links/rechts/oben/unten ihr Vorzeichen behalten. Exakt rückwärts (keine X- oder Z-Komponente) zeigt die stabile Tie-Break-Richtung nach rechts. Spielerretikel (`crosshair-162.png`) und Richtungshinweis verwenden Sprites unter `content/textures/ui/crosshairs/`. Die Spielerretikel-Sichtbarkeit hängt nicht von Cooldown oder Feuerbereitschaft ab; diese bleiben allein Zuständigkeit der Waffenlogik. Auswahl bleibt allein im `TargetManager` gespeichert.

Ein separates Lead-Element (`crosshair-179.png`) akzeptiert ausschließlich eine explizit gelieferte Weltposition über die UI-Komponente. Runtime berechnet es derzeit nur für ein ausgewähltes aktives Asteroidenziel mit bekannter stationärer Bewegung (explizit `(0, 0, 0)`) und aktive montierte Waffen. Ein Mount trägt bei, wenn sein Interzept innerhalb der Projektillebensdauer und Waffenreichweite liegt, die Zielrichtung gültig und innerhalb des Feuerkegels ist und der Schussweg durch die Eigenschiff-Dreiecksgeometrie frei bleibt. Cooldown und Energieverfügbarkeit werden für Lead-Kandidaten ausdrücklich nicht berücksichtigt; tatsächliche Schüsse bleiben davon abhängig. Deaktivierte Mounts tragen nicht bei und feuern nicht. Ohne gültigen Kandidaten wird das Lead ausgeblendet. Die Ressource liegt tatsächlich unter `crosshairs/` (nicht dem gelegentlich falsch geschriebenen `corsshairs/`). Das kompakte HUD zeigt Name sowie Schild-/Hüllenwerte rechts oben, solange ein aktives Ziel ausgewählt ist; unten rechts schaltet ein Waffenpanel den aktiven Status je eingebauter Waffenhalterung.

Wird ein ausgewähltes Objekt entfernt, löscht der `TargetManager` die Auswahl; der Marker wird beim nächsten Runtime-Update verborgen. Eine spätere GUI muss HUD und Liste aus demselben Zustand aktualisieren.

## Erweiterbarkeit und Sicherheit
Gegner, Stationen, Tore und andere Objekte verwenden dasselbe Zielprotokoll. Klassenverhalten gehört nicht in GUI-Widgets. Ziele sind nicht automatisch angreifbar; Feuer und Auswahl sind getrennte Aktionen.

## Current runtime: independent weapon and target systems
`TargetManager` verwaltet eindeutige Weltinstanzen und genau eine explizite Ziel-ID. Der Interaktionsadapter projiziert den Klick durch die aktive Panda3D-Kameralinse und wählt die nächste interaktive Kollisionssphäre; Leerraum löscht die Auswahl. Das Waffensystem liest diesen Zustand nicht.

Das Spieler-Waffenfadenkreuz verwendet `crosshair-162.png`, folgt der aktuellen Mausposition und verwendet dieselbe Bildschirmkoordinate wie der Kamerastrahl. Seine Präsentation ist unabhängig von Nachladen und Feuerfreigabe; ein sichtbares Fadenkreuz bestätigt keine schussbereite Waffe. Der OS-Zeiger bleibt absolut, unbeschränkt und verborgen; es gibt kein zusätzliches Joystick-Kreuz. Die Runtime bestimmt entlang des Kamerastrahls den Eintrittspunkt des nächsten aktiven, interaktiven registrierten Kollisionssphärenziels. Trifft der Strahl kein Ziel, liegt der Zielpunkt stabil 1000 m entlang des Strahls.

Halten der rechten Maustaste sendet eine Feueranfrage an jede aktive montierte Waffe. Jede Waffe berechnet ihre Flugrichtung von ihrer transformierten Mündung zum gemeinsamen Weltzielpunkt; damit konvergieren versetzte Mündungen, statt parallele Mausstrahlen zu erzeugen. Pro Waffe werden Cooldown, Energie, Feuerkegel und Eigenschiff-Blockierung gegen diese tatsächliche Richtung geprüft. Auswahl startet kein Feuer, steuert keine Projektile und bindet sie nicht an ein Ziel. Bei Fokusverlust werden gehaltene Eingaben gelöscht und neue Feueranfragen blockiert. Das Waffenpanel fängt linke und rechte Maustasteneingaben innerhalb seiner Bounds ab, damit HUD-Aktionen weder Zielauswahl, Flugsteuerung noch Feuer auslösen.

Jede montierte Waffe verwendet den Anchor-Transform und den modul-lokalen `muzzle_offset`. `firing_cone_angle` ist der maximal zulässige Winkel (Halbwinkel) zwischen Waffenachse und der individuellen Richtung von der Mündung zum Weltzielpunkt. Cooldowns gelten pro Anchor mit `1 / fire_rate` Sekunden. Eine Anfrage außerhalb des Kegels oder mit blockierter Eigenschiffgeometrie weist nur den Schuss dieser Waffe ab.

Vor dem Erzeugen wird die individuelle Mündungs-Zielstrecke gegen die transformierten Dreiecksnetze von Rumpf und montierten Modulen geprüft. Eine AABB-Vorprüfung und ein beim Szenenaufbau erzeugter BVH begrenzen die Kandidaten; der finale Test bleibt ein zweiseitiger Dreiecks-Raytest. Das eigene Schiff wird nicht pauschal ignoriert. Projektile bewegen sich mit konfigurierter Geschwindigkeit und `dt` entlang ihrer beim Abschuss festgelegten Mündungs-Zielrichtung, enden beim ersten interaktiven Sphärentreffer, bei maximaler Reichweite oder nach Ablauf ihrer Lebenszeit und erzeugen genau ein Schadensereignis. `DamageSystem` verbraucht zuerst Schild, dann Hülle. Testweltwerte sind Testdaten, keine Balancewerte.

Projektile ignorieren ihre Besitzerinstanz bei der Trefferprüfung. Ihre einmal berechnete Richtung bleibt nach dem Abschuss unverändert. Die Runtime zeichnet einen leuchtenden Kern mit kurzem Trail; Visual-Knoten werden aus einem auf 128 Einträge begrenzten Pool wiederverwendet. Fadenkreuz und Zielpunkt bestimmen keine Treffer oder Schäden: Kollision, Reichweite, Lebensdauer und bestätigtes Schadensereignis bleiben maßgeblich.

Die rendererunabhängigen Komponenten liegen in `game/target_system.py`, `game/interaction.py`, `game/weapons.py` und `game/damage.py`; `game/runtime.py` adaptiert Kamerastrahlen, Zielpunkt-Schnitt, Montage-NodePaths, Fadenkreuz und Projektilvisuals.

## Approved target behavior: main weapons and rockets
The rules below define the broader approved target behavior. P17's renderer-independent calculation, the P18 stationary-asteroid runtime provider and per-mount active controls are implemented; moving-target providers, rockets and guided missiles remain future work.

### Main weapons
Front weapons and turrets use one shared HUD lead point for the currently selected valid target. The renderer-independent intercept calculation is implemented in `game/targeting.py`. Current player runtime integration supplies only selected stationary asteroid snapshots; no moving-target velocity provider or NPC consumer exists. NPC intent, target priority, reaction time and deliberate inaccuracy remain separate from shared hit and projectile rules.

Compute a candidate intercept position per installed mount using target position and velocity, muzzle position and orientation, projectile parameters, and the launch-time world velocity of the shooter. Projectiles inherit the ship's world velocity at launch and then keep their fixed trajectory. This is the approved future motion model; current projectiles use configured speed in a fixed world direction and do not inherit ship motion.

Only active main weapon mounts contribute; cooldown and energy availability are deliberately not lead-eligibility conditions. Exclude a mount if its target direction is invalid or outside its firing cone, the shot path is blocked by the firing ship, range or projectile lifetime is insufficient, or it has no valid intercept solution. Apply mount-specific firing geometry and projectile parameters before combining candidates. The shared point is the arithmetic mean of the remaining **world-space intercept positions**, never a mean of projectile speeds. If no eligible active mount remains, hide/mark the main-weapon lead as unavailable; do not display a stale valid point. If user-visible presentation must distinguish unavailable from hidden, that is HUD design, not a fabricated aim solution.

The HUD exposes manual enable/disable controls for installed main weapon mounts in the lower-right panel. Right mouse requests firing from active front weapons and turrets; actual firing still requires cooldown completion, enough energy, valid cone and unobstructed own-ship geometry. Projectile collision, range/lifetime and confirmed damage remain authoritative. The panel currently controls active state but does not display cooldown or energy readiness.

The shared point is a lead aid, not auto-aim. The player manually moves the screen-wide mouse cursor onto the displayed point. Do not move the cursor, rotate the ship automatically toward the point, or silently redirect a shot to the selected target. A shot follows the actual cursor/fire ray and mount rules. Its hit remains dependent on movement, projectile parameters, weapon alignment and collision.

An arithmetic mean is the approved initial combination. It may be a compromise point rather than an exact intercept for each weapon. If representative test cases show it is unusable for substantially different weapons, propose an alternative candidate-combination rule in a separate change proposal; do not silently replace the required shared visible point.

### Unguided rockets
Unguided rockets do not home after launch and do not change their direction to follow target motion. They use the shared target selection and a distinct rocket lead calculation/crosshair, shown only if at least one suitable enabled unguided-rocket mount is available. Their calculation uses the rocket's own launch and projectile parameters and the approved shooter-velocity model. Space is the default fire key; the binding is configurable.

### Guided missiles
Guided missiles use the same selected target ID but have separate lock-on/acquisition state and steering after launch. Their fire key defaults to `R` and is configurable. The detailed acquisition conditions, lock state/loss, range and post-launch guidance behavior remain open and must be agreed before implementation. The common targeting module may supply reusable target/intercept data where useful; it does not replace missile-specific guidance.

The existing project configuration is `userconfig.json` with `game/user_config.py`; no independent `keyconfig` exists. The proposed key bindings should extend the established configuration unless a separate key-configuration boundary is explicitly approved.

### Invalid and unsupported solutions
Only a mathematically valid candidate may enter the main-weapon mean or be shown as a valid unguided-rocket lead. No active, geometry-compatible mount or no valid candidate means no valid point for that weapon group. Cooldown and energy do not hide the lead; they continue to gate spawning a shot. Mathematical intercept does not guarantee a collision: projectile world motion, flight controls, finite collision shapes, occlusion, range, lifetime and timing remain decisive. Guided-missile lock/steering is separate from this unguided solution.

### P17 renderer-independent calculation contract
`game/targeting.py` implements the calculation without Panda3D, scene nodes, widgets or input polling. Callers provide immutable snapshots using finite world-space 3D tuples in meters and meters/second:

- `TargetMotionSnapshot(target_id, position, velocity)` supplies one target's current position and velocity.
- `ShooterLaunchState(world_velocity)` supplies the firing ship's world velocity at launch.
- `MountInterceptInput` supplies a unique mount ID, world muzzle position, forward axis, projectile speed, maximum range, lifetime and firing-cone half-angle. Its `active`, `enabled`, `ready` and `blocked` booleans are the caller's authoritative candidate facts; all must permit firing.

`WeaponSystem` keeps cooldowns private. Actual fire requests use its active/cooldown/energy checks and the mount-specific cone/obstruction check. Runtime lead candidates use the same geometry/obstruction check without cooldown or energy readiness; active state is supplied from the HUD-controlled runtime mount state. Runtime supplies verified motion only for explicitly stationary asteroids; it does not assume velocities for other categories.

For muzzle position `m`, target position `p`, target velocity `v_t`, shooter launch velocity `v_s`, configured muzzle-relative launch speed `s`, and positive flight time `t`, the solver finds roots of `|p - m + (v_t - v_s)t| = st`. The launch direction is the normalized relative displacement at that time; projectile world velocity is `v_s + s * direction`. The earliest positive real solution is used. The returned intercept is the target's world position `p + v_t t`, not a velocity or displacement average. Configured lifetime bounds `t`; maximum range bounds travel along the resulting world-velocity vector. Degenerate/non-finite inputs, no positive real root, out-of-cone aim, blocked/ineligible mounts, and solutions beyond either bound return no candidate.

`calculate_mount_intercept` returns an `InterceptSolution` or `None`. `calculate_shared_lead` applies it per supplied mount and returns `SharedLead`, whose position is the component-wise arithmetic mean of only valid world intercept positions and whose count reports contributors; an empty candidate set returns `None`. Runtime activates this calculation for its verified stationary asteroid snapshots and passes valid world intercepts to the lead sprite. An unguided rocket can use the same per-mount calculation with its own launch parameters, but rocket firing and guidance are not implemented.

## Future implementation boundary
The full-screen cursor contract is specified in [Flight Controls and Camera](flight-controls-and-camera.md). Main-weapon and rocket lead are presentation of renderer-independent calculation results; they do not own target selection, ship rotation, cursor movement or damage. Active mount state is shared between the HUD, firing and lead selection, while cooldown and energy gate firing only. Rocket integration remains unimplemented.

## Abnahmekriterien
- Ein Klick auf ein interaktives Testobjekt wählt dessen eindeutige Instanz-ID; Asset-ID und Instanz-ID bleiben getrennt.
- 3D-Klickauswahl und Feuer sind unabhängig; die Auswahl richtet keine Projektile aus.
- Nichtinteraktive Objekte werden nicht ausgewählt; ein Leerraumklick löscht die Auswahl.
- Das eigene Spielerschiff ist nicht targetable und kann weder direkt noch per Ray ausgewählt/gelockt werden; sein Ray blockiert kein gültiges Ziel dahinter. `interactive` und Feuer-/Trefferregeln bleiben davon unabhängig.
- Bei überlappenden Treffern gewinnt das nächste interaktive Ziel.
- Ein Klick mit höchstens 4 Pixel Mausweg wird ausgewertet; ein Drag bleibt Flugsteuerung.
- Spielerposition, Scene-Node und Damage-State stimmen mit dem registrierten Laufzeitobjekt überein; Maßwürfel sind nicht registriert.
- Zerstörung entfernt Ziel und Schadensstatus; ein zerstörtes Spielerschiff stoppt Eingaben und wird aus der Szene ausgeblendet.
- Automatisierte Checks: `python -B -m unittest discover -s tests -v` und `python -B main.py --validate`. Sichtbare Maus-, Fokus- und Projektilkontrollen erfordern einen Desktop-Lauf.
- Objektlisten- und Filter-Abnahmekriterien gelten erst nach Implementierung der entsprechenden GUI-Arbeitspakete. Der aktuelle kompakte HUD-Prototyp zeigt den ausgewählten Zielstatus; die Abnahmekriterien für das vollständige HUD gelten weiterhin erst nach Abschluss dieses GUI-Arbeitspakets.
