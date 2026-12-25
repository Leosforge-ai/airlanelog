import { PRODUCT_NAME } from '../brand.ts'
import { ContactEmail, operator } from '../operator.tsx'

// No block "Verantwortlich nach § 18 Abs. 2 MStV": the site is informational (modelled data, no editorial articles or opinion), as on SeaLaneLog.
export default function Impressum() {
  return (
    <main className="doc" lang="de">
      <h1>Impressum</h1>
      <p className="muted" lang="en">Legal notice under § 5 DDG. The German text is binding; an English version follows below.</p>

      <h2>Angaben gemäß § 5 DDG</h2>
      <p>{operator.name}<br />{operator.careOf}<br />{operator.street}<br />{operator.city}<br />{operator.country}</p>

      <h2>Kontakt</h2>
      <p>E-Mail: <ContactEmail /></p>
      <p>Zusätzlich gibt es ein <a href="/contact">Kontaktformular</a>; es schickt Ihre Nachricht als E-Mail an dieselbe Adresse. Eine Telefonnummer gebe ich nicht an. E-Mail-Adresse und Kontaktformular sind der Weg für schnelle elektronische Kontaktaufnahme.</p>

      <h2>Haftung für Inhalte</h2>
      <p>
        {PRODUCT_NAME} zeigt Kraftstoff- und Emissionsschätzungen, die automatisch aus offenen Quellen berechnet werden. Ich bemühe mich um Richtigkeit, kann aber für Vollständigkeit, Aktualität und Richtigkeit
        keine Gewähr übernehmen. Die Werte sind Modellrechnungen, <strong>nicht gegen gemessenen Kraftstoffverbrauch geprüft</strong>, kein zertifizierter Emissionsbericht und nicht zur Navigation oder für
        sicherheitsrelevante Entscheidungen bestimmt. Auf Hinweise zu fehlerhaften Daten reagiere ich unter der oben genannten E-Mail-Adresse.
      </p>

      <h2>Haftung für Links</h2>
      <p>Diese Seite verlinkt auf Angebote Dritter (siehe <a href="/sources">Quellen und Nachweise</a>), auf deren Inhalte ich keinen Einfluss habe. Für diese fremden Inhalte ist stets der jeweilige Anbieter verantwortlich.</p>

      <h2>Urheberrecht und Datenlizenzen</h2>
      <p>
        Die verwendeten Daten stehen unter den Lizenzen ihrer Anbieter, etwa ODbL-1.0 (adsb.lol, OpenFlights), CC0 (VRS), CC BY 4.0 (Eurostat) und der Open Government Licence v3.0 (DESNZ). Die Nachweise stehen auf der Seite{' '}
        <a href="/sources">Quellen und Nachweise</a>. Der Quellcode von {PRODUCT_NAME} steht unter der PolyForm Noncommercial License 1.0.0; er ist einsehbar, aber kein Open Source. Veröffentlichte Flugdaten, die aus adsb.lol
        abgeleitet sind, bleiben unter ODbL-1.0.
      </p>

      <h2>Datenschutz</h2>
      <p>Informationen zur Verarbeitung personenbezogener Daten finden Sie in der <a href="/datenschutz">Datenschutzerklärung</a>.</p>

      <hr className="my-10 border-line" />

      <div lang="en">
        <h1>Impressum (legal notice), English version</h1>
        <h2>Information under § 5 DDG and contact</h2>
        <p>The name, address and email of the operator are those given above, in the German Impressum, which is the legally required text. The site also has a <a href="/contact">contact form</a>, which sends your message as an email to the same address. There is no phone number.</p>
        <h2>Liability for content</h2>
        <p>
          {PRODUCT_NAME} shows fuel and emission estimates that are calculated automatically from open sources. I strive for accuracy but cannot guarantee completeness, timeliness or correctness. The values are model calculations,{' '}
          <strong>not validated against measured fuel burn</strong>, not a certified emissions report and not for navigation or safety-critical decisions. I respond to reports of incorrect data at the email address above.
        </p>
        <h2>Liability for links</h2>
        <p>This site links to third-party offers (see <a href="/sources">Sources and credits</a>) whose content I do not control. The respective provider is always responsible for that content.</p>
        <h2>Copyright and data licences</h2>
        <p>
          The data used are under the licences of their providers, for example ODbL-1.0 (adsb.lol, OpenFlights), CC0 (VRS), CC BY 4.0 (Eurostat) and the Open Government Licence v3.0 (DESNZ). The credits are on the page{' '}
          <a href="/sources">Sources and credits</a>. The source code of {PRODUCT_NAME} is licensed under the PolyForm Noncommercial License 1.0.0: it can be read, but it is not open source. Published flight data derived from adsb.lol stays under ODbL-1.0.
        </p>
        <h2>Data protection</h2>
        <p>Information on the processing of personal data is in the <a href="/datenschutz">privacy notice</a>.</p>
      </div>
    </main>
  )
}
