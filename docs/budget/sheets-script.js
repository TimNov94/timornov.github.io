// Budget-App ↔ Google Sheets
// In der Tabelle: Erweiterungen → Apps Script → alles löschen, diesen Code einfügen, speichern,
// dann Bereitstellen → Neue Bereitstellung → Web-App (Ausführen als: Ich, Zugriff: Jeder).
// Die Tabelle darf man auch von Hand bearbeiten: Zeilen ändern, löschen oder neue hinzufügen.

const TOKEN = '__TOKEN__';
const HEAD_SHEET = 'Ausgaben';
const HEAD = ['Datum', 'Kategorie', 'Geschäft', 'Notiz', 'Betrag CHF', 'ID', 'Erfasst'];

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
  if (sh.getLastRow() === 0) {
    sh.getRange(1, 1, 1, head.length).setValues([head]).setFontWeight('bold');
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
    r.created ? new Date(r.created) : '',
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
  };
}

function toEntry(r) {
  const e = { id: r.id, date: r.date, cat: r.cat, amount: r.amount, created: r.created };
  if (r.store) e.store = r.store;
  if (r.note) e.note = r.note;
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
