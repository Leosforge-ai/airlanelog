import { PRODUCT_NAME } from '../brand.ts'
import { ContactEmail, addressLine, operator } from '../operator.tsx'

/** Every host the browser contacts directly (not the origin of this site). There is none: tests/privacy.test.mjs keeps this list and the built files in step. */
export const thirdPartyHosts: string[] = []

export const authority = {
  name: 'Berliner Beauftragte für Datenschutz und Informationsfreiheit',
  address: 'Alt-Moabit 59-61, 10555 Berlin',
  href: 'https://www.datenschutz-berlin.de/',
}
export const removalSubject = 'REMOVE <registration or ICAO 24-bit address>'

export default function Datenschutz() {
  return (
    <main className="doc" lang="de">
      <h1>Datenschutzerklärung</h1>
      <p className="muted">Stand: 23. Dezember 2026. Diese deutsche Fassung ist verbindlich; eine englische Fassung folgt unten.</p>
      <p className="banner" role="note">
        <strong>Entwurf vor der Veröffentlichung.</strong> Die Angaben zu Hosting und Zugriffsschutz beschreiben die geplante Einrichtung und werden bei der Inbetriebnahme gegen die tatsächliche Einrichtung geprüft; eine anwaltliche
        Prüfung steht aus (siehe docs/COMPLIANCE_GERMANY.md).
      </p>

      <h2>1. Verantwortlicher</h2>
      <p>{operator.name}, {addressLine}, {operator.country}. E-Mail: <ContactEmail />. Diese Adresse ist auch die Anlaufstelle für alle Datenschutzanfragen. Siehe auch das <a href="/impressum">Impressum</a>.</p>

      <h2>2. Kurzfassung</h2>
      <ul>
        <li>Es gibt keine Benutzerkonten. Der Zugang zur Seite ist durch eine Anmeldung geschützt (Abschnitt 3).</li>
        <li>Die Seite setzt <strong>keine Cookies, keine Analyse-, Tracking- oder Werbe-Technik</strong>, lädt <strong>keine Schriften, Skripte, Karten oder Bilder von Dritten</strong> und speichert nichts im lokalen Speicher Ihres Browsers.</li>
        <li>Alle Dateien der Seite, auch die Daten, kommen von derselben Adresse. Ihr Browser kontaktiert keinen anderen Server.</li>
        <li>Die gezeigten Daten sind aus offenen Flugdaten errechnete Schätzungen. Sie enthalten keine Kennzeichen, Registrierungen, Transponderadressen, Flugnummern oder genauen Zeiten einzelner Flugzeuge (Abschnitt 5).</li>
      </ul>

      <h2>3. Hosting und Zugriffsschutz (geplant)</h2>
      <p>
        Die Seite soll über Cloudflare Pages ausgeliefert und mit Cloudflare Access geschützt werden (Anbieter: Cloudflare, Inc., 101 Townsend St, San Francisco, CA 94107, USA). Cloudflare verarbeitet dabei technisch notwendige Daten:
        IP-Adresse, Datum und Uhrzeit, aufgerufene Adresse, Browser- und Gerätekennung, Statuscode und, bei der Anmeldung, die E-Mail-Adresse, mit der Sie sich anmelden. Cloudflare Access setzt für die Anmeldung ein
        unbedingt erforderliches Cookie (<code>CF_Authorization</code>). Das dient der Auslieferung, der Sicherheit und dem Zugriffsschutz. Rechtsgrundlage ist Art. 6 Abs. 1 lit. f DSGVO (berechtigtes Interesse an einem sicheren Betrieb) und
        für das Cookie § 25 Abs. 2 Nr. 2 TDDDG. Cloudflare handelt als Auftragsverarbeiter auf Grundlage eines Auftragsverarbeitungsvertrags. Eine Übermittlung in die USA ist möglich; sie stützt sich auf den EU-US Data Privacy Framework,
        soweit Cloudflare zertifiziert ist, im Übrigen auf Standardvertragsklauseln. Cloudflare Web Analytics wird für diese Seite nicht eingesetzt.
      </p>

      <h2>4. Was die Seite im Browser tut</h2>
      <p>Die Seite lädt ihre eigenen Programm- und Datendateien (JSON) von der eigenen Adresse. Sie legt keine Cookies, keinen lokalen Speicher, keinen Session Storage und keine Datenbank im Browser an. Es werden keine Schriftarten-Dienste, CDNs oder Kartenanbieter eingebunden. Eine Karte mit Live-Positionen gibt es nicht.</p>

      <h2>5. Flugdaten</h2>
      <p>
        {PRODUCT_NAME} berechnet Kraftstoff- und CO2e-Schätzungen für Linienflüge aus Positionen, die Flugzeuge offen senden (ADS-B, bezogen von adsb.lol; Quellen und Lizenzen: <a href="/sources">Quellen und Nachweise</a>). Ein Personenbezug ist nur mittelbar möglich,
        etwa über den Halter eines Flugzeugs. Im Einzelnen:
      </p>
      <ul>
        <li><strong>Nur Linienverkehr:</strong> Privat- und Geschäftsflüge, Militär-, Staats- und Polizeiflugzeuge, Bodenverkehr und Datensätze ohne bekannten gewerblichen Typ und Airline-Kennung werden verworfen, bevor etwas gespeichert wird. Es bleiben nur Zählwerte der verworfenen Datensätze.</li>
        <li><strong>Rohdaten:</strong> Die Tagesdateien werden gestreamt und nicht gespeichert.</li>
        <li><strong>Speicherdauer:</strong> Die gefilterte Arbeitskopie eines Tages (Bronze) wird gelöscht, sobald die Läufe des Vortags, des Tags und des Folgetags geprüft sind, spätestens nach 7 Tagen (einstellbar bis höchstens 30 Tage). Bereinigte Positionen werden 7 Tage gespeichert (einstellbar, nie länger als 90 Tage), ohne Ausnahme. Die Positionen eines Laufs, den ein neu veröffentlichter Lauf desselben Tages ersetzt hat, werden gelöscht, sobald der neue Lauf veröffentlicht ist; ebenso die eines gescheiterten oder abgebrochenen Laufs, sobald ein späterer Lauf desselben Tages veröffentlicht ist. Abgeleitete Flug- und Emissionsdaten (Gold) werden ohne feste Frist aufbewahrt.</li>
        <li><strong>Zuordnung von Flugzeugen:</strong> Die Transponderadresse (ICAO 24-Bit) und die Registrierung werden nur intern gespeichert, um jedem Flugzeug einen eigenen Schlüssel zuzuordnen. Diese Zuordnung bleibt erhalten, solange veröffentlichte Daten existieren, damit Auswertungen je Flugzeug möglich bleiben; sie ist nicht Teil der Seite. Die abgeleiteten Daten tragen nur den eigenen Schlüssel. Ein solcher Schlüssel mit Zeiten und Flughäfen könnte über öffentliche Tracker wieder einem Flugzeug zugeordnet werden; dieses Restrisiko wird für Linienflugzeuge in Kauf genommen.</li>
        <li><strong>Was die Seite zeigt:</strong> Schätzungen je Strecke, je Flugzeugtyp und je Airline sowie Tagessummen je Region. Ein Wert erscheint nur, wenn er auf mindestens 10 Flügen an 3 Tagen mit 2 verschiedenen Flugzeugen beruht; es gibt keine einzelnen Flüge, keine Flugzeugschlüssel, keine Flugnummern und keine Uhrzeiten.</li>
        <li><strong>Rechtsgrundlage:</strong> Art. 6 Abs. 1 lit. f DSGVO (Information der Öffentlichkeit über die Emissionen des Luftverkehrs).</li>
        <li><strong>Entfernung auf Antrag:</strong> Halter eines Flugzeugs können per E-Mail an <ContactEmail /> mit dem Betreff „{removalSubject}“ verlangen, dass die Zuordnung und die davon abgeleiteten Daten gelöscht werden. Ich bearbeite solche Anträge von Hand.</li>
      </ul>

      <h2>6. Empfänger</h2>
      <p>Empfänger ist Cloudflare als Auftragsverarbeiter (Abschnitt 3). Eine Weitergabe zu Werbezwecken findet nicht statt.</p>

      <h2>7. Ihre Rechte</h2>
      <p>
        Sie haben das Recht auf Auskunft (Art. 15), Berichtigung (Art. 16), Löschung (Art. 17), Einschränkung der Verarbeitung (Art. 18), Mitteilung (Art. 19), Datenübertragbarkeit (Art. 20) und Widerspruch (Art. 21 DSGVO), insbesondere gegen
        Verarbeitungen auf Grundlage von Art. 6 Abs. 1 lit. f DSGVO. Wenden Sie sich dazu an <ContactEmail />. Sie haben außerdem das Recht, sich bei einer Aufsichtsbehörde zu beschweren (Art. 77 DSGVO). Zuständig ist für mich:{' '}
        <a href={authority.href}>{authority.name}</a>, {authority.address}. Eine automatisierte Entscheidungsfindung findet nicht statt.
      </p>

      <h2>8. Hinweis zu KI</h2>
      <p>Texte dieser Seite wurden mit Unterstützung von KI entworfen (Art. 50 KI-Verordnung) und sind noch nicht vom Betreiber geprüft.</p>

      <hr style={{ margin: '2rem 0', borderColor: 'var(--line)' }} />

      <div lang="en">
        <h1>Privacy notice, English version</h1>
        <p className="muted">As of 23 December 2026. The German text is binding.</p>
        <p className="banner" role="note"><strong>Draft before publication.</strong> The hosting and access details describe the planned set-up and will be checked against the real one at launch; a review by counsel is pending (docs/COMPLIANCE_GERMANY.md).</p>

        <h2>1. Controller</h2>
        <p>{operator.name}, {addressLine}, {operator.countryEn}. Email: <ContactEmail />. This address is also the contact for all privacy requests. See the <a href="/impressum">Impressum</a>.</p>

        <h2>2. In short</h2>
        <ul>
          <li>There are no user accounts. Access to the site is protected by a login (section 3).</li>
          <li>The site sets <strong>no cookies and uses no analytics, tracking or advertising technology</strong>, loads <strong>no fonts, scripts, maps or images from third parties</strong> and stores nothing in your browser&rsquo;s local storage.</li>
          <li>All files of the site, the data included, come from the same address. Your browser contacts no other server.</li>
          <li>The data shown are estimates calculated from open flight data. They contain no tail numbers, registrations, transponder addresses, flight numbers or exact times of single aircraft (section 5).</li>
        </ul>

        <h2>3. Hosting and access protection (planned)</h2>
        <p>
          The site is to be delivered by Cloudflare Pages and protected with Cloudflare Access (provider: Cloudflare, Inc., 101 Townsend St, San Francisco, CA 94107, USA). Cloudflare processes technically necessary data: IP address, date and time, requested address,
          browser and device identifier, status code and, at login, the email address you sign in with. For the login Cloudflare Access sets one strictly necessary cookie (<code>CF_Authorization</code>). This serves delivery, security and access protection.
          The legal basis is Art. 6(1)(f) GDPR (legitimate interest in secure operation) and, for the cookie, § 25(2) no. 2 TDDDG. Cloudflare acts as a processor under a data processing agreement. A transfer to the USA is possible, based on the EU-US Data Privacy Framework where
          Cloudflare is certified and otherwise on standard contractual clauses. Cloudflare Web Analytics is not used for this site.
        </p>

        <h2>4. What the site does in your browser</h2>
        <p>The site loads its own program and data files (JSON) from its own address. It creates no cookies, no local storage, no session storage and no database in your browser. No font services, CDNs or map providers are included. There is no live position map.</p>

        <h2>5. Flight data</h2>
        <p>
          {PRODUCT_NAME} calculates fuel and CO2e estimates for scheduled flights from positions that aircraft broadcast openly (ADS-B, obtained from adsb.lol; sources and licences: <a href="/sources">Sources and credits</a>). A link to a person is only indirect,
          for example through the owner of an aircraft. In detail:
        </p>
        <ul>
          <li><strong>Scheduled traffic only:</strong> private and business flights, military, state and police aircraft, ground traffic and records without a known commercial type and airline designator are dropped before anything is stored. Only counts of the dropped records remain.</li>
          <li><strong>Raw data:</strong> the daily files are streamed and not stored.</li>
          <li><strong>Retention:</strong> the filtered working copy of a day (Bronze) is deleted as soon as the runs of the day before, the day and the day after are verified, after 7 days at the latest (adjustable up to 30 days at most). Cleaned positions are kept 7 days (adjustable, never longer than 90 days), with no exception. The positions of a run that a newly published run of the same day has replaced are deleted as soon as the new run is published, and so are those of a failed or abandoned run once a later run of the same day is published. Derived flight and emission data (Gold) are kept without a fixed end.</li>
          <li><strong>Matching aircraft:</strong> the transponder address (ICAO 24-bit) and the registration are stored internally only, to give every aircraft its own key. This mapping is kept as long as published data exist, so that per-aircraft analysis stays possible; it is not part of the site. The derived data carry only the own key. Such a key together with times and airports could be matched to an aircraft through public trackers; this residual risk is accepted for airline aircraft.</li>
          <li><strong>What the site shows:</strong> estimates per route, per aircraft type and per airline, and day totals per region. A figure is shown only when it rests on at least 10 flights on 3 days by 2 different aircraft; there are no single flights, no aircraft keys, no flight numbers and no times of day.</li>
          <li><strong>Legal basis:</strong> Art. 6(1)(f) GDPR (informing the public about the emissions of air traffic).</li>
          <li><strong>Removal on request:</strong> owners of an aircraft can ask by email to <ContactEmail /> with the subject &ldquo;{removalSubject}&rdquo; that the mapping and the data derived from it are deleted. I handle such requests by hand.</li>
        </ul>

        <h2>6. Recipients</h2>
        <p>The recipient is Cloudflare as processor (section 3). There is no disclosure for advertising.</p>

        <h2>7. Your rights</h2>
        <p>
          You have the right of access (Art. 15), rectification (Art. 16), erasure (Art. 17), restriction of processing (Art. 18), notification (Art. 19), data portability (Art. 20) and objection (Art. 21 GDPR), in particular against processing based on Art. 6(1)(f) GDPR.
          Contact <ContactEmail />. You also have the right to lodge a complaint with a supervisory authority (Art. 77 GDPR). The competent one for me is <a href={authority.href}>{authority.name}</a>, {authority.address}. There is no automated decision-making.
        </p>

        <h2>8. Note on AI</h2>
        <p>Texts of this site were drafted with the help of AI (Art. 50 AI Act) and have not yet been reviewed by the operator.</p>
      </div>
    </main>
  )
}
