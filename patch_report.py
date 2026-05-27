import os

path = r'c:\Users\abhi7\OneDrive\Documents\Projects\UPI Fraud Pattern Analyzer\frontend\js\app.js'

with open(path, 'r', encoding='utf-8') as f:
    content = f.read()

marker = '// \u2500\u2500 Report Generator'
idx = content.index(marker)
before = content[:idx]

new_fn = r"""// ── Report Generator ──────────────────────────────────────────────────────
async function generateReport() {
  try {
    toast('Generating PDF report...', 'info');
    const r = await fetch(API + '/report-data');
    const d = await r.json();
    const s = d.stats;
    const now = new Date().toLocaleString('en-IN');
    const { jsPDF } = window.jspdf;
    const doc = new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'a4' });

    // Dark background
    doc.setFillColor(10, 15, 30);
    doc.rect(0, 0, 297, 210, 'F');

    // Title
    doc.setTextColor(99, 179, 237);
    doc.setFontSize(18);
    doc.setFont('helvetica', 'bold');
    doc.text('A.E.G.I.S - UPI Fraud Investigation Report', 14, 18);

    doc.setTextColor(148, 163, 184);
    doc.setFontSize(8);
    doc.setFont('helvetica', 'normal');
    doc.text('Generated: ' + now + '  |  Investigator Mode  |  Financial Forensics v2.0', 14, 25);

    // Summary stat boxes
    const statItems = [
      { label: 'Total Analyzed', val: s.total_transactions,  c: [59,130,246]  },
      { label: 'Flagged',        val: s.flagged_transactions, c: [245,158,11]  },
      { label: 'Critical',       val: s.critical_alerts,      c: [239,68,68]   },
      { label: 'High Risk',      val: s.high_alerts,          c: [249,115,22]  },
      { label: 'Medium',         val: s.medium_alerts,        c: [100,116,139] },
    ];
    statItems.forEach((st, i) => {
      const x = 14 + i * 54;
      doc.setFillColor(20, 30, 50);
      doc.roundedRect(x, 30, 50, 18, 2, 2, 'F');
      doc.setTextColor(st.c[0], st.c[1], st.c[2]);
      doc.setFontSize(14);
      doc.setFont('helvetica', 'bold');
      doc.text(String(st.val), x + 25, 41, { align: 'center' });
      doc.setTextColor(148, 163, 184);
      doc.setFontSize(7);
      doc.setFont('helvetica', 'normal');
      doc.text(st.label, x + 25, 46, { align: 'center' });
    });

    // Table data
    const rows = d.top_alerts.map((a, i) => [
      i + 1,
      a.transaction_id.substring(0, 14) + '...',
      a.timestamp,
      a.sender_id.split('@')[0],
      a.receiver_id.split('@')[0],
      'Rs.' + a.amount.toLocaleString('en-IN'),
      a.risk_score,
      a.risk_level,
      (a.explanation || []).join('; ').substring(0, 55),
    ]);

    doc.autoTable({
      startY: 54,
      head: [['#','TXN ID','Timestamp','Sender','Receiver','Amount','Score','Level','Flags']],
      body: rows,
      theme: 'grid',
      styles: { fontSize: 6.5, textColor: [203,213,225], fillColor: [15,23,42], lineColor: [30,41,59] },
      headStyles: { fillColor: [30,58,138], textColor: [147,197,253], fontStyle: 'bold' },
      alternateRowStyles: { fillColor: [20,30,50] },
      didParseCell: (data) => {
        if (data.column.index === 7 && data.section === 'body') {
          const v = data.cell.raw;
          if (v === 'CRITICAL')     data.cell.styles.textColor = [239, 68,  68];
          else if (v === 'HIGH')    data.cell.styles.textColor = [249, 115, 22];
          else if (v === 'MEDIUM')  data.cell.styles.textColor = [245, 158, 11];
        }
      },
    });

    // Footer
    const pageH = doc.internal.pageSize.getHeight();
    doc.setTextColor(71, 85, 105);
    doc.setFontSize(7);
    doc.text('CONFIDENTIAL - For internal investigation use only. A.E.G.I.S Financial Forensics v2.0', 14, pageH - 6);

    const fname = 'AEGIS_Fraud_Report_' + new Date().toISOString().slice(0, 10) + '.pdf';
    doc.save(fname);
    toast('PDF saved: ' + fname, 'success');
  } catch(e) {
    console.error(e);
    toast('PDF error: ' + e.message, 'error');
  }
}
"""

with open(path, 'w', encoding='utf-8') as f:
    f.write(before + new_fn)

print('app.js patched successfully!')
