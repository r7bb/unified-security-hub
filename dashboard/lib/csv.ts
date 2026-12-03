// Spreadsheet apps run cells that start with these characters as formulas, so mark them as text.
const FORMULA_START = /^[=+\-@\t\r]/;

export function csvCell(value: unknown) {
  let text = value === null || value === undefined ? "" : String(value);
  if (FORMULA_START.test(text)) text = `'${text}`;
  return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export function toCsv(header: string[], rows: unknown[][]) {
  return [header, ...rows].map((row) => row.map(csvCell).join(",")).join("\r\n");
}
