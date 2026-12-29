// Budget-App ↔ Google Sheets
// In der Tabelle: Erweiterungen → Apps Script → alles löschen, diesen Code einfügen, speichern,
// dann Bereitstellen → Neue Bereitstellung → Web-App (Ausführen als: Ich, Zugriff: Jeder).
// Die Tabelle darf man auch von Hand bearbeiten: Zeilen ändern, löschen oder neue hinzufügen.

const TOKEN = '__TOKEN__';
const HEAD_SHEET = 'Ausgaben';
const HEAD = ['Datum', 'Kategorie', 'Geschäft', 'Notiz', 'Betrag CHF', 'ID', 'Erfasst', 'Von'];

function doGet() {
  return ContentService.createTextOutput('Budget-Sync läuft ✓');
}

function doPost(e) {
  const lock = LockService.getScriptLock();
  lock.waitLock(30000);
  try {
    const req = JSON.parse(e.postData.contents);
    if (req.token !== TOKEN) return json({ ok: false, error: 'token' });
    const ss = SpreadsheetApp.getActiveSpreadsheet();
    const tz = ss.getSpreadsheetTimeZone();
    const sh = getSheet(ss, 'Ausgaben', HEAD);
    const st = getSheet(ss, 'Einstellungen', ['Schlüssel', 'Wert']);

    let rows = readRows(sh, tz);
    let changed = rows.some(r => r.fresh);
    const settings = readSettings(st);
    let settingsChanged = false;

    (req.ops || []).forEach(op => {
      if (op.op === 'put' && op.entry && op.entry.id) {
        const r = fromEntry(op.entry);
        const i = rows.findIndex(x => x.id === r.id);
        if (i >= 0) rows[i] = r; else rows.push(r);
        changed = true;
      } else if (op.op === 'del' && op.id) {
        const n = rows.length;
        rows = rows.filter(x => x.id !== op.id);
        if (rows.length !== n) changed = true;
      } else if (op.op === 'settings') {
        if (Array.isArray(op.stores)) settings.stores = op.stores;
        if (op.budgets && typeof op.budgets === 'object') settings.budgets = op.budgets;
        settingsChanged = true;
      }
    });

    if (changed) writeRows(sh, rows, tz);
    if (settingsChanged) writeSettings(st, settings);
    return json({ ok: true, entries: rows.map(toEntry), settings: settings, sheetUrl: ss.getUrl() });
  } catch (err) {
    return json({ ok: false, error: String(err) });
  } finally {
    lock.releaseLock();
  }
}

function json(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}

function getSheet(ss, name, head) {
  let sh = ss.getSheetByName(name);
  if (!sh) {
    const all = ss.getSheets();
    if (name === HEAD_SHEET && all.length === 1 && all[0].getLastRow() === 0) { sh = all[0]; sh.setName(name); }
    else sh = ss.insertSheet(name);
  }
  if (sh.getLastRow() === 0 || sh.getRange(1, head.length).getValue() !== head[head.length - 1]) {
    sh.getRange(1, 1, 1, head.length).setValues([head]).setFontWeight('bold');   // also adds new columns to old sheets
    sh.setFrozenRows(1);
  }
  return sh;
}

function readRows(sh, tz) {
  const n = sh.getLastRow() - 1;
  if (n < 1) return [];
  const v = sh.getRange(2, 1, n, HEAD.length).getValues();
  const out = [];
  v.forEach(r => {
    const amount = typeof r[4] === 'number' ? r[4] : parseFloat(String(r[4]).replace(/[’'\s]/g, '').replace(',', '.'));
    if (!r[0] || !(amount > 0)) return;                    // empty or unfinished row
    let date = r[0];
    if (date instanceof Date) date = Utilities.formatDate(date, tz, 'yyyy-MM-dd');
    else {
      const m = String(date).trim().match(/^(\d{1,2})\.(\d{1,2})\.(\d{4})$/);
      date = m ? m[3] + '-' + ('0' + m[2]).slice(-2) + '-' + ('0' + m[1]).slice(-2) : String(date).trim();
    }
    if (!/^\d{4}-\d\d-\d\d$/.test(date)) return;
    const row = {
      date: date, cat: String(r[1] || '').trim(), store: String(r[2] || '').trim(), note: String(r[3] || '').trim(),
      amount: Math.round(amount * 100) / 100, id: String(r[5] || '').trim(),
      created: r[6] instanceof Date ? r[6].getTime() : (Number(r[6]) || 0),
      by: String(r[7] || '').trim(),
    };
    if (!row.id) { row.id = 'sheet-' + Utilities.getUuid(); row.fresh = true; }  // added by hand
    out.push(row);
  });
  return out;
}

function writeRows(sh, rows, tz) {
  rows.sort((a, b) => a.date < b.date ? -1 : a.date > b.date ? 1 : a.created - b.created);
  const old = sh.getLastRow() - 1;
  if (old > 0) sh.getRange(2, 1, old, HEAD.length).clearContent();
  if (!rows.length) return;
  const values = rows.map(r => [
    Utilities.parseDate(r.date, tz, 'yyyy-MM-dd'), r.cat, r.store, r.note, r.amount, r.id,
    r.created ? new Date(r.created) : '', r.by || '',
  ]);
  sh.getRange(2, 1, rows.length, HEAD.length).setValues(values);
  sh.getRange(2, 1, rows.length, 1).setNumberFormat('dd.MM.yyyy');
  sh.getRange(2, 5, rows.length, 1).setNumberFormat('0.00');
  sh.getRange(2, 7, rows.length, 1).setNumberFormat('dd.MM.yyyy HH:mm');
}

function fromEntry(e) {
  return {
    date: String(e.date), cat: String(e.cat || ''), store: String(e.store || ''), note: String(e.note || ''),
    amount: Math.round(Number(e.amount) * 100) / 100, id: String(e.id), created: Number(e.created) || Date.now(),
    by: String(e.by || ''),
  };
}

function toEntry(r) {
  const e = { id: r.id, date: r.date, cat: r.cat, amount: r.amount, created: r.created };
  if (r.store) e.store = r.store;
  if (r.note) e.note = r.note;
  if (r.by) e.by = r.by;
  return e;
}

function readSettings(st) {
  const s = {};
  const n = st.getLastRow() - 1;
  if (n > 0) st.getRange(2, 1, n, 2).getValues().forEach(r => {
    try { if (r[0]) s[r[0]] = JSON.parse(r[1]); } catch (e) {}
  });
  return s;
}

function writeSettings(st, s) {
  const keys = Object.keys(s);
  const old = st.getLastRow() - 1;
  if (old > 0) st.getRange(2, 1, old, 2).clearContent();
  if (keys.length) st.getRange(2, 1, keys.length, 2).setValues(keys.map(k => [k, JSON.stringify(s[k])]));
}


// ---------------------------------------------------------------------------------------------
// Jahresübersicht: Menü «Budget → Jahresübersicht erstellen» baut eine Lasche im Stil des
// Jahresbudgets. Grüne Zeilen füllen sich automatisch aus der App, blaue Zeilen von Hand ausfüllen.

function onOpen() {
  SpreadsheetApp.getUi().createMenu('Budget')
    .addItem('Jahresübersicht erstellen', 'buildOverview')
    .addItem('Aktuelle Lasche aktualisieren', 'upgradeActive')
    .addItem('Formeln schützen (aktuelle Lasche)', 'protectActive')
    .addToUi();
}

const SUBS = 'Subscriptions (Spotify, Google, Claude …)';
const OVERVIEW = [
  ['section', 'INCOME', 'in'],
  ['row', 'Salary Magalie'], ['row', 'Salary Timor'], ['row', 'State Benefits'], ['row', 'Investment Income'], ['row', 'Other (gifts?)'],
  ['total', 'Total Income'],
  ['section', 'Household Expenses', 'out'],
  ['row', 'Rent'], ['row', 'Home / Contents Insurance'], ['row', 'Electricity'], ['row', 'Heating'], ['row', 'Mobile Phone'],
  ['row', 'TV Licence / Cable / Satellite'], ['row', SUBS], ['row', 'Management Fees'], ['row', 'Waste Disposal'], ['row', 'Furniture'],
  ['row', 'Repairs'], ['row', 'Other'],
  ['app', 'Other (from app)', 'Anderes'],
  ['app', 'Food (Migros, Coop, Lidl, Aldi)', 'Lebensmittel'],
  ['stores'],
  ['total', 'Total Household Expenses'],
  ['section', 'Financial', 'out'],
  ['row', 'Savings Products'], ['row', 'Investment Products'], ['row', 'Health Insurance Timor'], ['row', 'Health Insurance Magalie'],
  ['row', 'Credit Card'], ['row', 'Other'],
  ['total', 'Total Financial'],
  ['section', 'Transport', 'out'],
  ['row', 'Car Loan'], ['row', 'Motor Tax'], ['row', 'Petrol / Diesel'], ['row', 'Car Maintenance'],
  ['row', 'Public Transport - Magalie'], ['row', 'Public Transport - Timor'], ['row', 'Other'],
  ['total', 'Total Transport'],
  ['section', 'Leisure', 'out'],
  ['app', 'Going Out', 'Auswärts essen'], ['app', 'Gifts', 'Geschenke'], ['row', 'Holidays'], ['row', 'Other'],
  ['total', 'Total Leisure'],
];

function buildOverview() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let ui = null;
  try { ui = SpreadsheetApp.getUi(); } catch (e) {}
  let year = new Date().getFullYear();
  if (ui) {
    const r = ui.prompt('Jahresübersicht', 'Für welches Jahr?', ui.ButtonSet.OK_CANCEL);
    if (r.getSelectedButton() !== ui.Button.OK) return;
    if (r.getResponseText().trim()) year = parseInt(r.getResponseText(), 10);
    if (!(year > 2000 && year < 2100)) return ui.alert('Bitte ein Jahr wie ' + new Date().getFullYear() + ' eingeben.');
  }
  const name = String(year);
  if (ss.getSheetByName(name)) {
    const msg = 'Die Lasche «' + name + '» gibt es schon. Damit nichts überschrieben wird: zuerst umbenennen oder löschen.';
    if (ui) ui.alert(msg); else throw new Error(msg);
    return;
  }
  getSheet(ss, HEAD_SHEET, HEAD);
  const st = getSheet(ss, 'Einstellungen', ['Schlüssel', 'Wert']);
  const stores = readSettings(st).stores || ['Migros', 'Coop', 'Aldi', 'Lidl', 'Denner'];
  const sh = ss.insertSheet(name, 0);

  const COLS = 15;                                     // A label, B–M months, N total, O average
  const L = c => String.fromCharCode(64 + c);          // 1 → A
  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const BLUE = '#1f4fd6', MANUAL = '#cfe2f3', AUTO = '#d9ead3', GREY = '#bdbdbd';
  const A = 'Ausgaben!';
  const sumApp = (m, cat, store) => '=SUMIFS(' + A + '$E:$E,' + A + '$B:$B,"' + cat + '"' + (store ? ',' + A + '$C:$C,"' + store + '"' : '') +
    ',' + A + '$A:$A,">="&DATE(' + year + ',' + m + ',1),' + A + '$A:$A,"<"&DATE(' + year + ',' + (m + 1) + ',1))';

  const values = [], formats = [];                     // formats: [row, kind]
  const put = (label, cells, kind) => { values.push([label].concat(cells)); formats.push(kind); return values.length; };
  const blank = () => put('', new Array(COLS - 1).fill(''), 'blank');
  const rowTotals = r => ['=SUM(B' + r + ':M' + r + ')', '=N' + r + '/12'];

  put('Timor + Magalie ' + year, new Array(COLS - 1).fill(''), 'title');
  put('', MONTHS.concat(['Total', 'Monthly Average']), 'head');
  blank();

  let counted = [], sectionKind = null;
  const incomeTotals = [], expenseTotals = [];
  OVERVIEW.forEach(item => {
    const t = item[0];
    if (t === 'section') { sectionKind = item[2]; counted = []; put(item[1], new Array(COLS - 1).fill(''), 'section'); return; }
    if (t === 'row' || t === 'app') {
      const r = values.length + 1;
      const months = MONTHS.map((_, i) => t === 'app' ? sumApp(i + 1, item[2]) : '');
      put(item[1], months.concat(rowTotals(r)), t === 'app' ? 'auto' : 'manual');
      counted.push(r);
      return;
    }
    if (t === 'stores') {                              // breakdown of the food row above, not counted again
      const food = values.length;
      const first = values.length + 1;
      stores.forEach(s => {
        const r = values.length + 1;
        put('      ' + s, MONTHS.map((_, i) => sumApp(i + 1, 'Lebensmittel', s)).concat(rowTotals(r)), 'store');
      });
      const r = values.length + 1, last = r - 1;
      put('      other shops', MONTHS.map((_, i) => '=' + L(i + 2) + food + (stores.length ? '-SUM(' + L(i + 2) + first + ':' + L(i + 2) + last + ')' : ''))
        .concat(rowTotals(r)), 'store');
      return;
    }
    if (t === 'total') {
      const r = values.length + 1;
      const cells = [];
      for (let c = 2; c <= 14; c++) cells.push('=SUM(' + counted.map(x => L(c) + x).join(',') + ')');
      cells.push('=N' + r + '/12');
      put(item[1], cells, 'total');
      (sectionKind === 'in' ? incomeTotals : expenseTotals).push(r);
      blank();
    }
  });

  blank();
  const rIn = values.length + 1;
  const cols = c => L(c);
  const line = (label, f, kind) => { const r = values.length + 1; const cells = []; for (let c = 2; c <= 14; c++) cells.push(f(cols(c), r)); cells.push('=N' + r + '/12'); return put(label, cells, kind); };
  line('Total Income', c => '=' + incomeTotals.map(x => c + x).join('+'), 'sum');
  const rOut = line('Total Expenditure', c => '=' + expenseTotals.map(x => c + x).join('+'), 'sum');
  const rNet = line('Income after expenses', c => '=' + c + rIn + '-' + c + rOut, 'sum');
  const rBal = values.length + 1;
  const bal = [];
  for (let c = 2; c <= 13; c++) bal.push(c === 2 ? '=B' + rNet : '=' + L(c - 1) + rBal + '+' + L(c) + rNet);
  put('Balance', bal.concat(['=M' + rBal, '']), 'sum');
  blank();
  put('Grün = automatisch aus der App (Lasche «Ausgaben»).  Blau = von Hand ausfüllen.  Monate vor der App dürfen auch in grünen Feldern von Hand überschrieben werden.',
    new Array(COLS - 1).fill(''), 'legend');

  // write
  sh.getRange(1, 1, values.length, COLS).setValues(values);   // strings starting with = become formulas

  // format
  sh.getRange(1, 1, values.length, COLS).setFontFamily('Arial').setFontSize(9).setVerticalAlignment('middle');
  sh.getRange(1, 2, values.length, COLS - 1).setNumberFormat('#,##0.00 "CHF"').setHorizontalAlignment('right');
  sh.setColumnWidth(1, 230);
  for (let c = 2; c <= COLS; c++) sh.setColumnWidth(c, 100);
  formats.forEach((kind, i) => {
    const r = i + 1, row = sh.getRange(r, 1, 1, COLS), data = sh.getRange(r, 2, 1, 12);
    if (kind === 'title') { sh.getRange(r, 2, 1, COLS - 1).merge().setHorizontalAlignment('center'); row.setFontSize(16); sh.setRowHeight(r, 40); }
    if (kind === 'head') row.setFontWeight('bold').setHorizontalAlignment('center').setBorder(true, true, true, true, true, true);
    if (kind === 'section') row.setBackground(BLUE).setFontColor('#ffffff').setFontWeight('bold').setFontSize(10);
    if (kind === 'manual') data.setBackground(MANUAL);
    if (kind === 'auto') { data.setBackground(AUTO); row.setFontColor('#1b5e20'); }
    if (kind === 'store') row.setFontColor('#6b6b6b').setFontStyle('italic');
    if (kind === 'total' || kind === 'sum') row.setBackground(GREY).setFontWeight('bold');
    if (kind === 'sum') row.setFontSize(10);
    if (kind === 'legend') row.setFontColor('#6b6b6b').setFontStyle('italic');
  });
  sh.getRange(1, 1, values.length, 1).setHorizontalAlignment('left');
  sh.setFrozenRows(2);
  sh.setFrozenColumns(1);
  ss.setActiveSheet(sh);
  applyFormulas(sh, year);
  SpreadsheetApp.flush();
  protectOverview(sh);
  if (ui) ui.alert('Fertig ✓ Die Lasche «' + name + '» ist erstellt.');
}

// Bringt eine bestehende Jahres-Lasche auf den neuesten Stand, ohne Eingetragenes zu löschen:
// fehlende Zeilen (z. B. Abos) werden eingefügt, alle Formeln neu gesetzt, der Kontostand
// (Balance) startet mit dem Stand Ende Vorjahr, und der Schutz wird erneuert.
function upgradeActive() {
  const ui = SpreadsheetApp.getUi();
  const sh = SpreadsheetApp.getActiveSheet();
  if (!/^\d{4}$/.test(sh.getName())) return ui.alert('Bitte zuerst die Lasche des Jahres öffnen (z. B. «2027»).');
  upgradeOverview(sh);
  ui.alert('Fertig ✓ Die Lasche «' + sh.getName() + '» ist aktualisiert. Eure Einträge sind unverändert.');
}

function upgradeOverview(sh) {
  ensureRow(sh, SUBS, 'TV Licence / Cable / Satellite');
  applyFormulas(sh, parseInt(sh.getName(), 10));
  SpreadsheetApp.flush();
  protectOverview(sh);
}

function ensureRow(sh, label, after) {
  const labels = sh.getRange(1, 1, sh.getLastRow(), 1).getValues().map(r => String(r[0]).trim());
  if (labels.indexOf(label) >= 0) return;
  const r = labels.indexOf(after) + 1;
  if (!r) return;
  sh.insertRowAfter(r);
  sh.getRange(r, 1, 1, 15).copyFormatToRange(sh, 1, 15, r + 1, r + 1);
  sh.getRange(r + 1, 1).setValue(label);
}

// Sets every formula of a yearly tab from its labels in column A. Typed numbers stay as they are,
// also in green rows (months before the app). Rows added by hand inside a section count in its total.
function applyFormulas(sh, year) {
  const ss = sh.getParent();
  const last = sh.getLastRow();
  const rng = sh.getRange(1, 1, last, 15);
  const vals = rng.getValues(), forms = rng.getFormulas();
  const out = vals.map((row, i) => row.map((v, j) => forms[i][j] || v));
  const L = c => String.fromCharCode(64 + c);
  const A = 'Ausgaben!';
  const sumApp = (m, cat, store) => '=SUMIFS(' + A + '$E:$E,' + A + '$B:$B,"' + cat + '"' + (store ? ',' + A + '$C:$C,"' + store + '"' : '') +
    ',' + A + '$A:$A,">="&DATE(' + year + ',' + m + ',1),' + A + '$A:$A,"<"&DATE(' + year + ',' + (m + 1) + ',1))';
  const set = (r, c, f) => { out[r - 1][c - 1] = f; };
  const rowTotals = r => { set(r, 14, '=SUM(B' + r + ':M' + r + ')'); set(r, 15, '=N' + r + '/12'); };

  const sections = {}, items = {};
  let cur = null;
  OVERVIEW.forEach(it => {
    if (it[0] === 'section') { cur = it[1]; sections[cur] = it[2]; items[cur] = {}; }
    else if (it[1]) items[cur][it[1]] = it;
  });

  let sec = null, counted = [], food = 0, storeFirst = 0;
  const inT = [], outT = [];
  let rIn = 0, rOut = 0, rNet = 0, rBal = 0, rLegend = 0;
  for (let r = 3; r <= last; r++) {
    const raw = String(vals[r - 1][0]), label = raw.trim();
    if (!label) continue;
    if (sections[label] && sec === null && !rIn) { sec = label; counted = []; food = 0; continue; }
    if (label.indexOf('Grün =') === 0) { rLegend = r; continue; }
    if (sec === null) {                                // summary at the bottom
      if (label === 'Total Income') rIn = r;
      if (label === 'Total Expenditure') rOut = r;
      if (label === 'Income after expenses') rNet = r;
      if (label === 'Balance') rBal = r;
      continue;
    }
    const it = items[sec][label];
    if (it && it[0] === 'total') {
      for (let c = 2; c <= 14; c++) set(r, c, counted.length ? '=SUM(' + counted.map(x => L(c) + x).join(',') + ')' : '=0');
      set(r, 15, '=N' + r + '/12');
      (sections[sec] === 'in' ? inT : outT).push(r);
      sec = null;
      continue;
    }
    if (food && /^\s/.test(raw)) {                    // per-shop breakdown under Food, not counted
      for (let m = 1; m <= 12; m++) set(r, m + 1, label === 'other shops'
        ? '=' + L(m + 1) + food + (r > storeFirst ? '-SUM(' + L(m + 1) + storeFirst + ':' + L(m + 1) + (r - 1) + ')' : '')
        : sumApp(m, 'Lebensmittel', label));
      rowTotals(r);
      continue;
    }
    if (it && it[0] === 'app') {
      for (let m = 1; m <= 12; m++) if (forms[r - 1][m] || vals[r - 1][m] === '') set(r, m + 1, sumApp(m, it[2]));
    }
    food = it && it[0] === 'app' && it[2] === 'Lebensmittel' ? r : 0;
    storeFirst = r + 1;
    rowTotals(r);
    counted.push(r);
  }

  let prevRef = null;
  const prev = ss.getSheetByName(String(year - 1));
  if (prev) {
    const pl = prev.getRange(1, 1, prev.getLastRow(), 1).getValues().map(x => String(x[0]).trim());
    const pr = pl.lastIndexOf('Balance') + 1;
    if (pr) prevRef = "IFERROR('" + (year - 1) + "'!M" + pr + ',0)';
  }
  const line = (r, f) => { if (!r) return; for (let c = 2; c <= 14; c++) set(r, c, f(L(c))); set(r, 15, '=N' + r + '/12'); };
  line(rIn, c => inT.length ? '=' + inT.map(x => c + x).join('+') : '=0');
  line(rOut, c => outT.length ? '=' + outT.map(x => c + x).join('+') : '=0');
  if (rIn && rOut) line(rNet, c => '=' + c + rIn + '-' + c + rOut);
  if (rBal && rNet) {
    set(rBal, 2, '=' + (prevRef ? prevRef + '+' : '') + 'B' + rNet);
    for (let c = 3; c <= 13; c++) set(rBal, c, '=' + L(c - 1) + rBal + '+' + L(c) + rNet);
    set(rBal, 14, '=M' + rBal);
    set(rBal, 15, '');
  }
  if (rLegend) set(rLegend, 1, 'Grün = automatisch aus der App (Lasche «Ausgaben»).  Blau = von Hand ausfüllen.  ' +
    'Monate vor der App dürfen auch in grünen Feldern von Hand überschrieben werden.' +
    (prevRef ? '  Balance startet mit dem Stand Ende ' + (year - 1) + '.' : ''));
  sh.getRange(3, 1, last - 2, 15).setValues(out.slice(2));   // rows 1–2 (title, months) stay untouched
}

// Schützt alles ausser den blauen Feldern. Wer ein geschütztes Feld ändern will, bekommt zuerst
// eine Warnung und kann abbrechen (Monate vor der App lassen sich so trotzdem von Hand eintragen).
function protectActive() {
  const ui = SpreadsheetApp.getUi();
  const sh = SpreadsheetApp.getActiveSheet();
  if (!/^\d{4}$/.test(sh.getName())) return ui.alert('Bitte zuerst die Lasche des Jahres öffnen (z. B. «2026»).');
  const n = protectOverview(sh);
  ui.alert('Fertig ✓ Formeln und Summen sind geschützt. Frei bleiben ' + n + ' blaue Bereiche zum Ausfüllen.');
}

function protectOverview(sh) {
  sh.getProtections(SpreadsheetApp.ProtectionType.SHEET).forEach(p => p.remove());
  const last = sh.getLastRow();
  const formulas = sh.getRange(1, 1, last, 14).getFormulas();
  const free = [];
  let start = null;
  for (let r = 1; r <= last + 1; r++) {
    const f = formulas[r - 1];
    // a manual row: label, no formulas in the months, and a total formula =SUM(Br:Mr)
    const manual = f && f[13] === '=SUM(B' + r + ':M' + r + ')' && f.slice(1, 13).every(x => !x);
    if (manual && start === null) start = r;
    if (!manual && start !== null) { free.push(sh.getRange(start, 2, r - start, 12)); start = null; }
  }
  sh.protect().setDescription('Formeln (Budget-App)').setWarningOnly(true).setUnprotectedRanges(free);
  return free.length;
}
