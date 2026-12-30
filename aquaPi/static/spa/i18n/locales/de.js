export default
{
	app: {
		name: 'aquaPi',
		subtitle: 'Deine Fische lieben es!',
		loading: {
			message: 'Lade<br>Daten',
		}
	},

	pages: {
		register: {
			label: 'Registrierung'
		},
		login: {
			label: 'Anmelden'
		},
		logout: {
			label: 'Abmelden'
		},
		home: {
			label: 'Start'
		},
		dashboard: {
			label: 'Dashboard',
			title: 'Dashboard',
			heading: 'Dashboard',
			ungrouped: '@:pages.settings.ungrouped',
		},
		settings: {
			label: 'Parameter',
			heading: 'Parameter',
			hintEmpty: 'Keine Elemente gefunden',
			ungrouped: 'Ohne Gruppe',
			inputs: 'Eingänge',
			outputs: 'Ausgänge',
			noControllerInBranch: 'Kein Regler in diesem Zweig',
			escalation: {
				title: 'Eskalation',
				channel: 'Eskalieren an',
				afterMinutes: 'Nach (Min)',
				save: 'Eskalation speichern',
				none: 'Keine',
			},
			fields: {
				unit: 'Einheit',
				calibrationPoints: 'Kalibrierung',
				unfairAvg: 'Ungewichteter Mittelwert [0=aus]',
				stdDevSamples: 'Anzahl Messwerte',
				stdDevMetric: 'Messgröße',
				stdDevScale: 'Skalierungsfaktor (≈ 10 ÷ Normalwert)',
				stdDevAutoScale: 'Skalierung automatisch kalibrieren (einmalig, über 24h)',
				inputPort: 'Eingangsport',
				outputPort: 'Ausgangsport',
				alertPort: 'Sende an',
				initval: 'Anfangswert',
				value: 'Wert',
				readInterval: 'Leseintervall',
				inverted: 'Invertiert',
				avg: 'Mittelwert [1=direkt]',
				frequency: 'Wiederholung alle',
				duration: 'Dauer',
				anchor: 'Startzeit',
				weekdays: 'Wochentage',
				repeat: 'Wiederholung',
				conditions: 'Alarm-Bedingungen',
				alertCondClass: 'Bedingung',
				alertCondWatchedNode: 'Beobachtetes Element',
				alertCondLimit: 'Grenzwert',
				alertCondDuration: 'Mindestdauer (Min)',
				receives: 'Empfängt von',
				setpoint: 'Sollwert [{unit}]',
				hysteresis: 'Hysterese [{unit}]',
				pFact: 'P-Faktor (%/{unit})',
				iFact: 'I-Faktor',
				dFact: 'D-Faktor',
				fadeIn: 'Einblenddauer',
				fadeOut: 'Ausblenddauer',
				ascendDescend: 'Auf-/Abblendzeit',
				cycle: 'PWM-Zykluszeit',
				minimum: 'Minimum [%]',
				maximum: 'Maximum [%]',
				step: 'Schrittweite',
				percept: 'Wahrnehmungskorrektur',
				capacity: 'Verlaufskapazität (In-Memory)',
			},
		},
		wiring: {
			label: 'Verschaltung',
			heading: 'Verschaltung',
			addNode: 'Element hinzufügen',
			autoArrange: 'Automatisch anordnen',
			editNode: 'Element „{name}“ bearbeiten',
			nodeType: 'Elementtyp',
			nodeName: 'Name',
			receives: '@:pages.settings.fields.receives',
			group: 'Gruppe',
			hintEmpty: 'Noch keine Elemente - am schnellsten über "Vorlagen", oder einzeln über "Element hinzufügen"',
			hintSelecting: 'Elemente anklicken, um sie für eine Vorlage auszuwählen ({count} ausgewählt)',
			errNameType: 'Bitte Typ wählen und Namen eingeben',
			confirmDelete: 'Element "{name}" löschen? Bestehende Verbindungen werden entfernt.',
			templatesSnapshots: 'Vorlagen & Sicherungen',
			templates: 'Vorlagen',
			snapshots: 'Sicherungen',
			templatesListHeading: 'Regelgruppen-Vorlagen',
			templateName: 'Vorlagenname',
			templatePredefined: 'vordefiniert',
			snapshotName: 'Sicherungsname',
			saveSelection: 'Auswahl als Vorlage speichern',
			saveSnapshot: 'Aktuelle Konfiguration speichern',
			selectedCount: '{count} Element(e) ausgewählt',
			insert: 'Einfügen',
			restore: 'Wiederherstellen',
			close: 'Schließen',
			hintNoTemplates: 'Noch keine Vorlagen gespeichert',
			hintNoSnapshots: 'Noch keine Sicherungen gespeichert',
			confirmDeleteTemplate: 'Vorlage "{name}" löschen?',
			confirmDeleteSnapshot: 'Sicherung "{name}" löschen?',
			confirmRestoreSnapshot: 'Sicherung "{name}" wiederherstellen? Dies ersetzt die komplette aktuelle Konfiguration.',
			restoringSnapshot: 'Sicherung wird wiederhergestellt, bitte warten…',
			discard: 'Verwerfen',
			saveChanges: 'Übernehmen',
			confirmDiscard: 'Alle ungespeicherten Änderungen verwerfen?',
			confirmLeaveUnsaved: 'Es gibt ungespeicherte Änderungen an dieser Konfiguration.',
			draftDirtyBlocksTemplates: 'Bitte zuerst Änderungen speichern oder verwerfen.',
			deleteConnection: 'Verbindung löschen',
			changesDiscarded: 'Änderungen verworfen',
			portIn: 'Eingang (zum Verbinden ziehen)',
			portOut: 'Ausgang (zum Verbinden ziehen)',
			errors: {
				diffShape: 'Ungültiges Diff-Format',
				unknownDeleteId: 'Unbekannte Element-ID zum Löschen: {id}',
				updateNotObject: 'Jeder Änderungseintrag muss ein Objekt sein',
				unknownUpdateId: 'Unbekannte oder gelöschte Element-ID: {id}',
				duplicateUpdateId: 'Mehrfache Änderung für Element-ID: {id}',
				createNotObject: 'Jeder Erstellungseintrag muss ein Objekt sein',
				unknownNodeType: 'Unbekannter oder nicht erstellbarer Elementtyp: {type}',
				nameRequired: 'Name darf nicht leer sein',
				duplicateName: 'Ein Element namens "{name}" existiert bereits',
				duplicateTempId: 'Doppelte temporäre ID: {tempId}',
				receivesNotList: '„Empfängt von“ muss eine Liste von Element-IDs sein',
				fieldsNotObject: 'Felder müssen ein Objekt sein',
				unknownReceivesId: 'Unbekannte Element-ID für „Empfängt von“: {id}',
				receivesNotSupported: '{type} unterstützt keine Änderung von „Empfängt von“',
				fieldsNotSupported: '{type} unterstützt keine Bearbeitung von Feldern',
				notANumber: '{key} muss eine Zahl sein',
				incompatibleDataRange: '„{id}“ liefert {dataRange}-Daten und kann nicht als Eingang verwendet werden',
				cycleDetected: 'Diese Verschaltung würde einen Kreis erzeugen',
				receivesNotAccepted: 'Dieser Elementtyp akzeptiert kein „Empfängt von“',
				receivesTooMany: 'Dieser Elementtyp akzeptiert höchstens eine Verbindung bei „Empfängt von“',
				missingValue: '"{node}" hat keinen Wert für {fieldLabel}',
				notConnected: '"{node}" ist mit nichts verbunden',
				applyFailedUnexpected: 'Anwenden der Verschaltung fehlgeschlagen: {detail}',
			},
		},
		about: {
			label: 'Über @:app.name',
			heading: 'Über @:app.name',
			intro: '@:app.name ist ein privates Hobbyprojekt, in der Freizeit entwickelt und kostenlos als Open Source geteilt. Markus Kuhn hat es für sein eigenes Aquarium gebaut, Thomas Kuhn hat moderne, responsive Webtechnik und Gestaltung eingebracht. Wir hoffen, dass es auch deinem Aquarium hilft. Einen kommerziellen Support gibt es nicht, aber Feedback, Fragen, Fehlerberichte und Beiträge sind auf GitHub sehr willkommen.',
			version: 'Version',
			project: 'Projekt',
			reportIssue: 'Problem melden',
			api: 'REST-API',
			license: 'Lizenz',
			disclaimer: 'Ohne jede Gewährleistung. @:app.name steuert Geräte an deinem Aquarium - prüfe dein Becken trotzdem regelmäßig.',
			thirdParty: 'Verwendete Software',
			tc420: 'TC420-Bibliothek',
			fonts: 'Schriften',
			installed: 'Bei der Installation geladen, unter anderem',
			allLicenses: 'Vollständige Lizenztexte',
		},
		users: {
			label: 'Benutzer',
			heading: 'Benutzerverwaltung',
			username: 'Benutzername',
			email: 'E-Mail',
			emailHint: 'Optional, wird nur für den Passwort-Reset-Link benötigt',
			anonymousFieldDisabledHint: 'Für dieses reservierte Konto nicht verfügbar',
			password: 'Passwort',
			newPassword: 'Neues Passwort',
			passwordHintOptional: 'Leer lassen, um das Passwort nicht zu ändern',
			suggestPassword: 'Neues Passwort vorschlagen',
			revealPassword: 'Passwort anzeigen/verbergen',
			role: 'Rolle',
			addUser: 'Benutzer hinzufügen',
			editUser: 'Benutzer bearbeiten',
			errUsernamePassword: 'Benutzername und Passwort sind erforderlich',
			confirmDelete: 'Benutzer "{name}" löschen?',
			confirmAnonymousRoleChange: 'Diese Rolle gilt dann für jeden nicht angemeldeten Besucher der App. Wirklich ändern?',
			passwordSentEmail: 'Gespeichert. Das Passwort wurde per Email an {email} verschickt.',
			passwordSentLog: 'Gespeichert. Das Passwort konnte nicht per Email verschickt werden, siehe Server-Log.',
		}
	},

	auth: {
		login: {
			form: {
				heading: 'Login',
				username: {
					label: 'Benutzername',
					errors: {
						empty: 'Benutzername ist erforderlich'
					}
				},
				password: {
					label: 'Passwort',
					errors: {
						empty: 'Passwort ist erforderlich'
					}
				},
				btnSubmit: {
					label: 'Login'
				},
				btnCancel: {
					label: 'Abbrechen'
				},
				hintMandatory: '* Pflichtfelder',
				errors: {
					invalid: 'Benutzername oder Passwort ist falsch'
				}
			}
		},
		resetPassword: {
			request: {
				heading: 'Passwort zurücksetzen',
				linkLabel: 'Passwort vergessen?',
				hint: 'Benutzername eingeben - falls eine E-Mail-Adresse hinterlegt ist, senden wir einen Link zum Zurücksetzen.',
				username: {
					label: 'Benutzername'
				},
				btnSubmit: {
					label: 'Link senden'
				},
				btnBack: {
					label: 'Zurück zum Login'
				},
				sentHint: 'Falls dieses Konto existiert und eine E-Mail-Adresse hinterlegt ist, wurde ein Link gesendet. Bitte E-Mails prüfen.'
			},
			confirm: {
				heading: 'Neues Passwort setzen',
				password: {
					label: 'Neues Passwort'
				},
				password2: {
					label: 'Passwort wiederholen'
				},
				btnSubmit: {
					label: 'Passwort setzen'
				},
				invalidHint: 'Dieser Link ist ungültig oder abgelaufen.',
				btnRequestNew: {
					label: 'Neuen Link anfordern'
				},
				errors: {
					mismatch: 'Passwörter stimmen nicht überein'
				},
				successToast: 'Passwort wurde zurückgesetzt - bitte neu einloggen'
			}
		}
	},

	dashboard: {
		configurator: {
			headline: 'Dashboard Konfiguration',
			hint: 'Welche Elemente sollen angezeigt werden?',
			btnSave: {
				label: 'Speichern'
			}
		},
		configuration: {
			hintEmpty: 'Es sind noch keine Elemente für das Dashboard ausgewählt',
			btnSetup: 'Elemente konfigurieren'
		},
		widget: {
			elementNotFound: 'Fehler: Element nicht gefunden',
			inputs: {
				label: 'Eingänge'
			},
			setpoint: {
				minimum: 'Sollwert >= ',
				maximum: 'Sollwert <= ',
				equals: 'Sollwert = ',
			},
			history: {
				period: {
					label: 'Zeitraum %s'
				},
				forceDailySampling: {
					label: 'Tagesmittelwerte'
				}
			},
			scaleAux: {
				formula: 'Messwert * {factor} + {offset}',
			},
			avgAux: {
				unweighted: 'Ungewichtet',
				movingAvg: 'Gleitender Mittelwert ({n})',
			},
			stdDevAux: {
				calibrating: 'Kalibriere noch...',
				calibratingWithRemaining: 'Kalibriere, noch {remaining} ...',
			},
			sunCtrl: {
				// odd cloudiness -> shorter, darker clouds (Cloud class,
				// ctrl_nodes.py's `cloudiness & 1` check); even -> longer,
				// milder ones. Wording alternates mood (moody/dark for odd,
				// cosy/calm for even) on top of the increasing amount, to
				// hint at that without showing the raw number.
				cloudiness: {
					c0: 'wolkenlos',
					c1: 'mürrische Wolken huschen vorbei',
					c2: 'gemütliche Wölkchen',
					c3: 'launische Wolkenfetzen',
					c4: 'gemächlich ziehende Wolken',
					c5: 'düsteres Wolkentreiben',
					c6: 'schwermütig – "Obscured by Clouds"',
					c7: 'stürmisch, bleib besser zuhause',
				},
			},
			schedule: {
				always: 'Dauerhaft an',
				daily: 'Täglich {start}–{end}',
				repeat: 'Alle {freq} für {dur}, ab {anchor}',
			},
		}
	},

	misc: {
		dummyComponentText: 'Einfach nur \'ne Dummy-Komponente für Testzwecke',
		genericLabel: 'Bezeichnung',
		genericValue: 'Wert',
		noActiveAlerts: 'Keine aktiven Warnungen',
		actions: {
			edit: 'Bearbeiten',
			delete: 'Löschen',
			save: 'Speichern',
			cancel: 'Abbrechen',
		},
		recordList: {
			add: 'Hinzufügen',
			remove: 'Entfernen',
			empty: 'Noch keine Einträge',
		},
		calibration: {
			heading: 'Kalibrierung',
			measured: 'Messwert ({unit})',
			reference: 'Referenz ({unit})',
			readSensorStart: 'Live-Wert kontinuierlich übernehmen. Tipp: für schnellere Updates das Leseintervall der Quelle während der Kalibrierung vorübergehend verkürzen.',
			readSensorStop: 'Live-Verfolgung beenden',
			apply: 'Kalibrierung übernehmen',
			preview: 'Ergebnis: Offset {offset}, Faktor {factor}',
			identicalMeasured: 'Beide Messwerte sind identisch - keine gültige Kalibrierung möglich',
			jblHint: 'Referenzwerte laut JBL: eine neue Sonde liefert ca. 0 mV bei pH 7 und ca. 186 mV bei pH 4 (Sondenspannung am Verstärkereingang, nicht zwingend identisch mit dem hier gemessenen Wert). Als verschlissen gilt eine Sonde bei einem Nullpunkt-Offset von mehr als ±40 mV oder einer Spannungsdifferenz von weniger als 90 mV zwischen pH 7 und pH 4.',
			measuredDiff: 'Messwert-Differenz zwischen den Punkten: {diff}',
			restoreIntervalReminder: 'Kalibrierung übernommen. Falls du das Leseintervall der Quelle für schnellere Live-Werte vorübergehend verkürzt hast: nicht vergessen, es wieder auf den ursprünglichen Wert zurückzusetzen.',
			historyHeading: 'Kalibrierverlauf',
			historyEmpty: 'Noch keine Kalibrierung erfasst',
		},
		footer: {
			servedBy: 'Server: {os}',
			platform: ' auf {model}',
			pct: '{pct}%',
			cpuLabel: 'CPU',
			ramLabel: 'RAM',
			swapLabel: 'Swap',
			diskLabel: 'Speicher',
		},
		language: {
			label: 'Sprache',
			de: 'Deutsch',
			en: 'English',
		},
		dialog: {
			confirm: 'Bestätigen',
			cancel: 'Abbrechen',
			ok: 'OK',
			valueRequired: 'Ein Wert ist erforderlich',
		},
		toast: {
			saveSuccess: 'Erfolgreich gespeichert',
			saveError: 'Speichern fehlgeschlagen',
			deleteSuccess: 'Erfolgreich gelöscht',
			deleteError: 'Löschen fehlgeschlagen',
			loadError: 'Laden fehlgeschlagen: {what}',
			what: {
				nodes: 'Elemente',
				nodeTypes: 'Elementtypen',
				templates: '@:pages.wiring.templates',
				snapshots: '@:pages.wiring.snapshots',
				users: '@:pages.users.label',
				nodeSettings: 'Elementeinstellungen',
				history: 'Verlaufsdaten',
			},
		},
		duration: {
			sec: 's',
			secs: 's',
			min: 'min',
			mins: 'min',
			hour: 'h',
			hours: 'h',
			day: 'Tag',
			days: 'Tage',
			month: 'Monat',
			months: 'Monate',
			halfYear: '1/2 Jahr',
			year: 'Jahr',
			years: 'Jahre',
		},
		nodeTypes: {
			aux: 'Verknüpfung',
			ctrl: 'Steuerung',
			history: 'Diagramm',
			in_endp: 'Eingang',
			out_endp: 'Ausgang',
			alerts: 'Störung',
		},
		alertConds: {
			AlertAbove: 'Über',
			AlertBelow: 'Unter',
		},
		stdDevMetric: {
			stddev: 'Standardabweichung',
			variance: 'Varianz',
		},
		everyDay: 'jeden Tag',
		weekday: {
			0: 'Mo', 1: 'Di', 2: 'Mi', 3: 'Do', 4: 'Fr', 5: 'Sa', 6: 'So',
		},
		dataRange: {
			default: {
				label: 'Wert'
			},
			analog: {
				label: 'Messwert'
			},
			binary: {
				label: 'Status',
				value: {
					on: 'An',
					off: 'Aus'
				}
			},
			percent: {
				label: 'Status',
				value: {
					on: 'An',
					off: 'Aus'
				}
			},
			string: {
				label: 'Text'
			},
			aux: {
				label: 'Berechnet',
			},
		}
	}
}

// vim: set noet ts=4 sw=4:

