import { PRODUCT_NAME } from '../brand.ts'
import { ContactEmail, addressLine, operator } from '../operator.tsx'

/** Every host the browser contacts directly (not the origin of this site): Cloudflare's spam check on the contact page only, and Cloudflare Web Analytics once it is switched on for the project. tests/privacy.test.mjs keeps this list, the CSP and the built files in step. */
export const thirdPartyHosts: string[] = ['challenges.cloudflare.com', 'static.cloudflareinsights.com', 'cloudflareinsights.com']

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
      <p className="muted">Stand: 25. Dezember 2026. Diese deutsche Fassung ist verbindlich; eine englische Fassung folgt unten.</p>
      <p className="banner" role="note">
        <strong>Mit KI-Unterstützung entworfen, noch nicht geprüft.</strong> Die Seite ist öffentlich. Dieser Text wurde mit KI-Unterstützung entworfen und ist weder vom Betreiber noch anwaltlich geprüft (siehe docs/COMPLIANCE_GERMANY.md).
      </p>

      <h2>1. Verantwortlicher</h2>
      <p>{operator.name}, {addressLine}, {operator.country}. E-Mail: <ContactEmail />. Diese Adresse ist auch die Anlaufstelle für alle Datenschutzanfragen. Siehe auch das <a href="/impressum">Impressum</a>.</p>

      <h2>2. Kurzfassung</h2>
      <ul>
        <li>Es gibt keine Benutzerkonten und keine Anmeldung. Die Seite ist öffentlich (Abschnitt 3).</li>
        <li>Die Seite setzt <strong>keine Cookies</strong>, keine Tracking- und keine Werbe-Technik und lädt <strong>keine Schriften, Karten oder Bilder von Dritten</strong>. Cloudflare misst die Reichweite mit <strong>Cloudflare Web Analytics, ohne Cookies</strong> (Abschnitt 4). Nur die Kontaktseite lädt zusätzlich <strong>Cloudflare Turnstile</strong> als Spam-Schutz (Abschnitt 6). Im lokalen Speicher Ihres Browsers legt sie nur Ihre Wahl der Darstellung ab (hell, dunkel oder Systemeinstellung), wenn Sie diese ändern (Abschnitt 4).</li>
        <li>Alle Dateien der Seite, auch die Daten, kommen von derselben Adresse. Außer Cloudflare Web Analytics (Abschnitt 4) und, nur auf der Kontaktseite, Cloudflare Turnstile (Abschnitt 6) kontaktiert Ihr Browser keinen anderen Server.</li>
        <li>Das <a href="/contact">Kontaktformular</a> leitet Ihre Nachricht als E-Mail weiter und speichert sie nicht (Abschnitt 6).</li>
        <li>Die gezeigten Daten sind aus offenen Flugdaten errechnete Schätzungen. Sie enthalten keine Kennzeichen, Registrierungen, Transponderadressen, Flugnummern oder genauen Zeiten einzelner Flugzeuge (Abschnitt 5).</li>
      </ul>

      <h2>3. Hosting</h2>
      <p>
        Die Seite wird über Cloudflare Pages ausgeliefert (Anbieter: Cloudflare, Inc., 101 Townsend St, San Francisco, CA 94107, USA) und ist ohne Anmeldung erreichbar. Cloudflare verarbeitet dabei technisch notwendige Daten:
        IP-Adresse, Datum und Uhrzeit, aufgerufene Adresse, Browser- und Gerätekennung und Statuscode. Das dient der Auslieferung und der Sicherheit. Rechtsgrundlage ist Art. 6 Abs. 1 lit. f DSGVO (berechtigtes Interesse an einem sicheren Betrieb).
        Cloudflare handelt als Auftragsverarbeiter auf Grundlage eines Auftragsverarbeitungsvertrags. Eine Übermittlung in die USA ist möglich; sie stützt sich auf den EU-US Data Privacy Framework, soweit Cloudflare zertifiziert ist,
        im Übrigen auf Standardvertragsklauseln. Cloudflare speichert diese Daten nach den eigenen Aufbewahrungsfristen; ich selbst sehe keine Besucher-Logdaten ein und speichere keine. Die Adressen unter <code>pages.dev</code> sind für den Betreiber durch eine Anmeldung bei Cloudflare Access geschützt; sie
        sind nicht für Besucher bestimmt, und nur dort setzt Cloudflare für die Anmeldung ein erforderliches Cookie (<code>CF_Authorization</code>).
      </p>

      <h2>4. Was die Seite im Browser tut</h2>
      <p>
        Die Seite lädt ihre eigenen Programm- und Datendateien (JSON) von der eigenen Adresse. Sie legt keine Cookies, keinen Session Storage und keine Datenbank im Browser an. Es werden keine Schriftarten-Dienste, CDNs oder Kartenanbieter eingebunden. Eine Karte mit Live-Positionen gibt es nicht.
      </p>
      <p>
        <strong>Cloudflare Web Analytics.</strong> Cloudflare misst die Reichweite der Seite mit Cloudflare Web Analytics (Skript <code>static.cloudflareinsights.com</code>, Meldungen an <code>cloudflareinsights.com</code>). Es erzeugt aggregierte Statistiken über
        Seitenaufrufe, Ladezeiten (Web Vitals) und grobe Angaben wie Land, Browser und Betriebssystem. Cloudflare verarbeitet dafür Ihre IP-Adresse, um Seitenaufrufe zu zählen. Nach Angaben von Cloudflare arbeitet Web Analytics ohne Cookies und ohne lokalen Speicher und
        verfolgt Besucher nicht seitenübergreifend. Rechtsgrundlage ist Art. 6 Abs. 1 lit. f DSGVO (Interesse, Leistung und Nutzung der Seite zu verstehen). Dem können Sie jederzeit widersprechen (Art. 21 DSGVO, Abschnitt 8). Anbieter ist Cloudflare, Inc. (USA) als Auftragsverarbeiter; eine Übermittlung in die USA stützt sich wie in Abschnitt 3 auf den EU-US Data Privacy Framework, soweit Cloudflare zertifiziert ist, im Übrigen auf Standardvertragsklauseln.
        Ich sehe nur die aggregierten Zahlen, keine einzelnen Besucher und keine IP-Adressen. Cloudflare speichert die Messdaten nach den eigenen Aufbewahrungsfristen.
      </p>
      <p>
        <strong>Gespeicherte Einstellung:</strong> Mit dem Schalter in der Kopfzeile (System, Hell, Dunkel) wählen Sie die Darstellung. Wählen Sie Hell oder Dunkel, speichert Ihr Browser dafür einen Wert im lokalen Speicher (<code>localStorage</code>,
        Schlüssel <code>airlanelog-theme</code>, Wert <code>light</code> oder <code>dark</code>). Der Wert bleibt auf Ihrem Gerät, wird nie an einen Server gesendet und dient nur dazu, die Seite beim nächsten Besuch in dieser Darstellung zu zeigen.
        Bei „System“ wird nichts gespeichert. Sie können den Wert jederzeit löschen, indem Sie „System“ wählen oder die Website-Daten Ihres Browsers löschen. Das Speichern ist eine vom Nutzer ausdrücklich gewünschte Funktion und unbedingt
        erforderlich, damit die Seite Ihre Wahl umsetzt (§ 25 Abs. 2 Nr. 2 TDDDG).
      </p>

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

      <h2 id="kontaktformular">6. Kontaktformular und E-Mail</h2>
      <p>
        Wenn Sie mir an <ContactEmail /> schreiben, verarbeite ich Ihre E-Mail-Adresse, Ihre Nachricht und, wenn Sie ihn nennen, Ihren Namen, um Ihre Anfrage zu beantworten (Art. 6 Abs. 1 lit. b bzw. lit. f DSGVO). Die Angaben sind freiwillig.
        Der E-Mail-Verkehr läuft über den E-Mail-Dienst, der die Adresse bedient, und über die Server Ihres eigenen Anbieters.
      </p>
      <p>
        <strong>Kontaktformular.</strong> Im <a href="/contact">Kontaktformular</a> geben Sie eine Nachricht ein, freiwillig einen Namen und freiwillig eine Antwortadresse. Beim Absenden geht das an eine Cloudflare-Funktion dieser Seite, die es prüft und als eine E-Mail von <code>noreply@leosforge.xyz</code> an
        meine Adresse schickt. Die Seite speichert nichts: keine Datenbank, keine Datei, kein Cookie, und die Nachricht wird nicht protokolliert. Der Versand läuft über Cloudflare Email Service (Cloudflare, Inc., USA). Cloudflare hält nach den eigenen Angaben für die Zustellung bis zu 31 Tage lang Absender
        und Empfänger (beides meine eigenen Adressen), den Betreff (immer derselbe Text) und den Zustellstatus fest, nicht den Inhalt, wenn die E-Mail-Vorschau abgeschaltet ist. Die E-Mail in meinem Postfach lösche ich, sobald die Anfrage erledigt ist, spätestens drei Monate nach dem letzten Kontakt, soweit keine Aufbewahrungspflicht besteht.
        Rechtsgrundlage ist Art. 6 Abs. 1 lit. b bzw. lit. f DSGVO. Cloudflare handelt als Auftragsverarbeiter; eine Übermittlung in die USA stützt sich wie in Abschnitt 3 auf den EU-US Data Privacy Framework, soweit Cloudflare zertifiziert ist, im Übrigen auf Standardvertragsklauseln. Das Formular ist freiwillig; Sie können mir jederzeit direkt per E-Mail schreiben.
      </p>
      <p>
        <strong>Spam-Schutz (Cloudflare Turnstile).</strong> Nur die Kontaktseite lädt Cloudflare Turnstile von <code>challenges.cloudflare.com</code>. Cloudflare verarbeitet dabei Ihre IP-Adresse und Merkmale Ihres Browsers, um Menschen von Programmen zu unterscheiden (Art. 6 Abs. 1 lit. f DSGVO, Schutz vor automatisiertem Missbrauch).
        Die Funktion der Seite prüft das Ergebnis bei Cloudflare, ohne Ihre IP-Adresse weiterzugeben. Anbieter ist Cloudflare, Inc. (USA) als Auftragsverarbeiter; für die Übermittlung in die USA gilt dasselbe wie in Abschnitt 3.
        Cloudflare speichert diese Daten nach den eigenen Aufbewahrungsfristen; ich erhalte von Turnstile nur das Ergebnis der Prüfung. Dazu kommt ein verstecktes Feld, das nur Programme ausfüllen. Dem können Sie nach Art. 21 DSGVO widersprechen, indem Sie das Formular nicht nutzen.
      </p>

      <h2>7. Empfänger</h2>
      <p>Empfänger ist Cloudflare als Auftragsverarbeiter (Hosting, Reichweitenmessung, Turnstile und Cloudflare Email Service; Abschnitte 3, 4 und 6) und der Dienst, der meine E-Mails zustellt (Abschnitt 6). Eine Weitergabe zu Werbezwecken findet nicht statt.</p>

      <h2>8. Ihre Rechte</h2>
      <p>
        Sie haben das Recht auf Auskunft (Art. 15), Berichtigung (Art. 16), Löschung (Art. 17), Einschränkung der Verarbeitung (Art. 18), Mitteilung (Art. 19), Datenübertragbarkeit (Art. 20) und Widerspruch (Art. 21 DSGVO), insbesondere gegen
        Verarbeitungen auf Grundlage von Art. 6 Abs. 1 lit. f DSGVO. Wenden Sie sich dazu an <ContactEmail />. Sie haben außerdem das Recht, sich bei einer Aufsichtsbehörde zu beschweren (Art. 77 DSGVO). Zuständig ist für mich:{' '}
        <a href={authority.href}>{authority.name}</a>, {authority.address}. Eine automatisierte Entscheidungsfindung findet nicht statt.
      </p>

      <h2>9. Hinweis zu KI</h2>
      <p>Texte dieser Seite wurden mit Unterstützung von KI entworfen (Art. 50 KI-Verordnung) und sind noch nicht vom Betreiber geprüft.</p>

      <hr className="my-10 border-line" />

      <div lang="en">
        <h1>Privacy notice, English version</h1>
        <p className="muted">As of 25 December 2026. The German text is binding.</p>
        <p className="banner" role="note"><strong>Drafted with AI support, not yet reviewed.</strong> The site is public. This text was drafted with AI support and has been reviewed neither by the operator nor by counsel (docs/COMPLIANCE_GERMANY.md).</p>

        <h2>1. Controller</h2>
        <p>{operator.name}, {addressLine}, {operator.countryEn}. Email: <ContactEmail />. This address is also the contact for all privacy requests. See the <a href="/impressum">Impressum</a>.</p>

        <h2>2. In short</h2>
        <ul>
          <li>There are no user accounts and no login. The site is public (section 3).</li>
          <li>The site sets <strong>no cookies</strong>, uses no tracking or advertising technology and loads <strong>no fonts, maps or images from third parties</strong>. Cloudflare measures reach with <strong>Cloudflare Web Analytics, without cookies</strong> (section 4). Only the contact page also loads <strong>Cloudflare Turnstile</strong> as spam protection (section 6). In your browser&rsquo;s local storage it keeps only your choice of appearance (light, dark or system setting), when you change it (section 4).</li>
          <li>All files of the site, the data included, come from the same address. Apart from Cloudflare Web Analytics (section 4) and, on the contact page only, Cloudflare Turnstile (section 6), your browser contacts no other server.</li>
          <li>The <a href="/contact">contact form</a> forwards your message as an email and does not store it (section 6).</li>
          <li>The data shown are estimates calculated from open flight data. They contain no tail numbers, registrations, transponder addresses, flight numbers or exact times of single aircraft (section 5).</li>
        </ul>

        <h2>3. Hosting</h2>
        <p>
          The site is delivered by Cloudflare Pages (provider: Cloudflare, Inc., 101 Townsend St, San Francisco, CA 94107, USA) and can be reached without a login. Cloudflare processes technically necessary data: IP address, date and time, requested address,
          browser and device identifier and status code. This serves delivery and security. The legal basis is Art. 6(1)(f) GDPR (legitimate interest in secure operation). Cloudflare acts as a processor under a data processing agreement. A transfer to the USA is possible,
          based on the EU-US Data Privacy Framework where Cloudflare is certified and otherwise on standard contractual clauses. Cloudflare keeps this data for its own retention periods; I do not see visitor logs and do not store any. The addresses under <code>pages.dev</code> are protected for the operator by a Cloudflare Access login;
          they are not meant for visitors, and only there Cloudflare sets a necessary cookie (<code>CF_Authorization</code>) for the login.
        </p>

        <h2>4. What the site does in your browser</h2>
        <p>
          The site loads its own program and data files (JSON) from its own address. It creates no cookies, no session storage and no database in your browser. No font services, CDNs or map providers are included. There is no live position map.
        </p>
        <p>
          <strong>Cloudflare Web Analytics.</strong> Cloudflare measures the site&rsquo;s reach with Cloudflare Web Analytics (script <code>static.cloudflareinsights.com</code>, reporting to <code>cloudflareinsights.com</code>). It produces aggregated statistics on page views, load performance (web vitals)
          and coarse details such as country, browser and operating system. Cloudflare processes your IP address to count page views. According to Cloudflare, it uses no cookies or local storage and does not track visitors across sites. Legal basis: Art. 6(1)(f) GDPR (understanding performance and usage).
          You may object at any time (Art. 21 GDPR, section 8). The provider is Cloudflare, Inc. (USA) as processor; a transfer to the USA relies, as in section 3, on the EU-US Data Privacy Framework where Cloudflare is certified, and otherwise on standard contractual clauses.
          I see only the aggregated figures, no individual visitors and no IP addresses. Cloudflare keeps the measurement data for its own retention periods.
        </p>
        <p>
          <strong>Stored setting:</strong> the switch in the header (System, Light, Dark) sets the appearance. If you choose Light or Dark, your browser keeps one value in local storage (<code>localStorage</code>, key <code>airlanelog-theme</code>, value <code>light</code> or <code>dark</code>).
          The value stays on your device, is never sent to a server and only serves to show the site in that appearance on your next visit. With &ldquo;System&rdquo; nothing is stored. You can remove the value at any time by choosing &ldquo;System&rdquo; or by clearing the site data of your browser.
          Storing it is a function you ask for and is strictly necessary for the site to carry out your choice (§ 25(2) no. 2 TDDDG).
        </p>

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

        <h2 id="contact-form">6. Contact form and email</h2>
        <p>
          If you write to <ContactEmail />, I process your email address, your message and, if you give it, your name, to answer your request (Art. 6(1)(b) or (f) GDPR). Giving these details is voluntary. Email travels through the email service that serves the address and through your own provider&rsquo;s servers.
        </p>
        <p>
          <strong>Contact form.</strong> In the <a href="/contact">contact form</a> you enter a message, optionally a name and optionally a reply address. When you send it, it goes to a Cloudflare function of this site, which checks it and sends it as one email from <code>noreply@leosforge.xyz</code> to my address.
          The site stores nothing: no database, no file, no cookie, and the message is not logged. Sending runs through Cloudflare Email Service (Cloudflare, Inc., USA). According to Cloudflare, it keeps for up to 31 days the sender and recipient (both my own addresses), the subject (always the same text) and the delivery status
          for delivery purposes, but not the content when email preview is switched off. I delete the email in my mailbox once the request is dealt with, at the latest three months after the last contact, unless a retention duty applies. Legal basis: Art. 6(1)(b) or (f) GDPR. Cloudflare acts as a processor;
          a transfer to the USA relies, as in section 3, on the EU-US Data Privacy Framework where Cloudflare is certified, and otherwise on standard contractual clauses. The form is voluntary; you can always write to me by email directly.
        </p>
        <p>
          <strong>Spam protection (Cloudflare Turnstile).</strong> Only the contact page loads Cloudflare Turnstile from <code>challenges.cloudflare.com</code>. Cloudflare then processes your IP address and characteristics of your browser to tell people from programs (Art. 6(1)(f) GDPR, protection against automated abuse).
          The site&rsquo;s function verifies the result with Cloudflare without passing on your IP address. The provider is Cloudflare, Inc. (USA) as processor; the transfer to the USA rests on the same basis as in section 3.
          Cloudflare keeps this data for its own retention periods; from Turnstile I receive only the result of the check. There is also a hidden field that only programs fill in. You can object under Art. 21 GDPR by not using the form.
        </p>

        <h2>7. Recipients</h2>
        <p>The recipient is Cloudflare as processor (hosting, reach measurement, Turnstile and Cloudflare Email Service; sections 3, 4 and 6) and the service that delivers my email (section 6). There is no disclosure for advertising.</p>

        <h2>8. Your rights</h2>
        <p>
          You have the right of access (Art. 15), rectification (Art. 16), erasure (Art. 17), restriction of processing (Art. 18), notification (Art. 19), data portability (Art. 20) and objection (Art. 21 GDPR), in particular against processing based on Art. 6(1)(f) GDPR.
          Contact <ContactEmail />. You also have the right to lodge a complaint with a supervisory authority (Art. 77 GDPR). The competent one for me is <a href={authority.href}>{authority.name}</a>, {authority.address}. There is no automated decision-making.
        </p>

        <h2>9. Note on AI</h2>
        <p>Texts of this site were drafted with the help of AI (Art. 50 AI Act) and have not yet been reviewed by the operator.</p>
      </div>
    </main>
  )
}
