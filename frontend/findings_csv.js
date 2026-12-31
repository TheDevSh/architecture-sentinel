const CSV_COLUMNS = [
  ["Severity", (finding) => finding.severity],
  ["Category", (finding) => finding.category],
  ["Finding", (finding) => finding.issue],
  ["Impact", (finding) => finding.impact],
  ["Recommendation", (finding) => finding.recommendation],
  ["Standards", (finding) => (finding.standards || []).join("; ")],
];

function csvCell(value) {
  let text = String(value ?? "");
  // Spreadsheets run cells that start like a formula, so make them plain text.
  if (/^\s*[=+\-@]/.test(text)) text = `'${text}`;
  return `"${text.replaceAll('"', '""')}"`;
}

function findingsToCsv(findings) {
  const rows = [
    CSV_COLUMNS.map(([name]) => name),
    ...findings.map((finding) => CSV_COLUMNS.map(([, read]) => read(finding))),
  ];
  return rows.map((row) => `${row.map(csvCell).join(",")}\r\n`).join("");
}

function downloadFindings(findings) {
  // The byte order mark makes Excel read the file as UTF-8.
  const blob = new Blob(["\ufeff", findingsToCsv(findings)], {
    type: "text/csv;charset=utf-8",
  });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = "architecture-findings.csv";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
