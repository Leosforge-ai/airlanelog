/**
 * Operator details for the Impressum and the privacy notice. The personal fields come from the build environment
 * (`VITE_OPERATOR_*`, set in the untracked `site/.env.production.local`), so they never live in git: the same rule as
 * Sealanelog. The build fails without them unless VITE_ALLOW_PLACEHOLDER_OPERATOR=1 (a local preview, which shows a marker instead).
 */
const env = import.meta.env
const field = (value: string | undefined, marker: string) => value?.trim() || marker

export const operator = {
  name: field(env.VITE_OPERATOR_NAME, '[Name of the operator, set VITE_OPERATOR_NAME]'),
  careOf: field(env.VITE_OPERATOR_CARE_OF, '[c/o, set VITE_OPERATOR_CARE_OF]'),
  street: field(env.VITE_OPERATOR_STREET, '[Street, set VITE_OPERATOR_STREET]'),
  city: field(env.VITE_OPERATOR_CITY, '[Postcode and city, set VITE_OPERATOR_CITY]'),
  country: 'Deutschland',
  countryEn: 'Germany',
  // The contact address of the operator, as on the Sealanelog site (tracked in its source).
  email: 'contact@leosforge.xyz',
}

export function ContactEmail() {
  return <a href={`mailto:${operator.email}`}>{operator.email}</a>
}

export const addressLine = [operator.careOf, operator.street, operator.city].filter(Boolean).join(', ')
