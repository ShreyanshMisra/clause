/** Strip redaction tokens like `[PERSON_1]` so they never show up in the UI. */
export function cleanPlaceholder(value: string | null | undefined): string {
  return (value ?? "").replace(/\[[A-Z_]+_\d+\]/g, "").replace(/\s{2,}/g, " ").replace(/^[\s,;]+|[\s,;]+$/g, "");
}

const ENTITY_LABELS: Record<string, [string, string]> = {
  PERSON: ["name", "names"], ADDRESS: ["address", "addresses"], LOCATION: ["location", "locations"],
  EMAIL: ["email", "emails"], PHONE: ["phone number", "phone numbers"], SSN: ["SSN", "SSNs"],
  CREDIT_CARD: ["card number", "card numbers"], PO_BOX: ["PO box", "PO boxes"],
};

/** "3 names, 2 addresses, 1 email" for the PII audit line. */
export function describeRedactions(entities: Record<string, number>): string {
  return Object.entries(entities)
    .filter(([, n]) => n > 0)
    .sort((a, b) => b[1] - a[1])
    .map(([k, n]) => {
      const fallback = k.toLowerCase().replace(/_/g, " ");
      const [one, many] = ENTITY_LABELS[k] ?? [fallback, fallback];
      return `${n} ${n === 1 ? one : many}`;
    })
    .join(", ");
}
