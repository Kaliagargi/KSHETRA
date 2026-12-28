import { createHash, randomUUID } from "node:crypto";
import sharp from "sharp";
import { causes, fields, questions, views, answers } from "./words.mjs";
import { Problem, assess, weather } from "./inference.mjs";

function requireThat(condition, message = "Invalid report.", status = 400) {
  if (!condition) throw new Problem(message, status);
}

const hash = value => createHash("sha256").update(value).digest("hex");
const staff = me => ["centre", "admin"].includes(me.role);
const active = new Set();

function open() {
  const { DatabaseSync } = process.getBuiltinModule("node:sqlite");
  const db = new DatabaseSync(process.env.CHILLI_DB);
  db.exec(`PRAGMA busy_timeout=3000;
    PRAGMA secure_delete=ON;
    CREATE TABLE IF NOT EXISTS reports(
      id TEXT PRIMARY KEY, owner TEXT, revision INTEGER, changed TEXT,
      shared INTEGER, research INTEGER, reviewed INTEGER, body TEXT
    );
    CREATE TABLE IF NOT EXISTS limits(owner TEXT PRIMARY KEY, minute INTEGER, calls INTEGER);
    CREATE TABLE IF NOT EXISTS config(salt TEXT);`);
  db.prepare("INSERT INTO config SELECT ? WHERE NOT EXISTS (SELECT 1 FROM config)").run(randomUUID());
  return db;
}

async function photo(input) {
  requireThat(views.includes(input?.view) && typeof input.data === "string" &&
    input.data.length < 2200000 && /^[a-zA-Z0-9+/]+=*$/.test(input.data), "Check the image size and format.");
  try {
    const original = Buffer.from(input.data, "base64");
    const image = sharp(original, { limitInputPixels: 16000000, failOn: "warning" });
    const info = await image.metadata();
    if (!["jpeg","png","webp"].includes(info.format) || Math.min(info.width, info.height) < 80) throw new Error();
    const jpeg = await image.rotate().resize(1280,1280,{fit:"inside",withoutEnlargement:true}).jpeg({quality:86}).toBuffer();
    return { view:input.view, hash:hash(jpeg), data:jpeg.toString("base64") };
  } catch { throw new Problem("Invalid photo. Choose a clear JPEG, PNG or WebP image."); }
}

function values(data, allowed, valid) {
  requireThat(data && typeof data === "object" && !Array.isArray(data));
  const entries = Object.entries(data);
  requireThat(entries.every(([k,v]) => allowed.includes(k) && valid(v)));
  return Object.fromEntries(entries);
}

function summary(item, own) {
  return { id:item.id, changed:item.changed, own, shared:!!item.shared, reviewed:!!item.reviewed };
}

function researchRows(db) {
  // Export only structured, consented observations. No personal text, media or coordinates.
  const rows = [];
  for (const item of db.prepare("SELECT body FROM reports WHERE research=1 AND reviewed=1").iterate()) {
    const report = JSON.parse(item.body);
    const first = report.rounds[0], last = report.rounds.at(-1);
    rows.push({ id:report.id, group:report.group, images:report.photos.map(p=>p.hash),
      initial:first.result.possibilities.map(p=>p.cause), final:last.result.possibilities.map(p=>p.cause),
      signs:last.result.signs, review:report.review.causes, method:report.review.method,
      rounds:report.rounds.length, model:last.model, prompt:last.prompt,
      latency:last.ms, tokens:last.tokens });
  }
  return rows;
}

export async function run(me, input) {
  requireThat(process.env.CHILLI_DB, "Chilli storage is not configured.", 503);
  const db = open();
  try {
    const owner = hash(db.prepare("SELECT salt FROM config").get().salt + me.username);
    const { action, id } = input;
    if (action === "list") {
      const rows = db.prepare("SELECT id,owner,changed,shared,reviewed FROM reports WHERE owner=? OR (shared=1 AND ?=1) ORDER BY changed DESC").all(owner,+staff(me));
      return { rows:rows.map(r => summary(r, r.owner === owner)), ready:!!process.env.GEMINI_API_KEY };
    }
    if (action === "research") {
      requireThat(staff(me), "Restricted.",403);
      return { rows:researchRows(db) };
    }
    requireThat(typeof id === "string" && /^[a-f0-9-]{36}$/.test(id));
    const row = db.prepare("SELECT * FROM reports WHERE id=?").get(id);
    const own = row?.owner === owner;
    const reviewer = row && !own && staff(me) && row.shared;
    requireThat(own || reviewer || (!row && action === "analyse" && input.revision === 0), "Report unavailable.",404);
    const report = row ? JSON.parse(row.body) : { id, photos:[], rounds:[], shared:false, research:false, group:owner, created:new Date().toISOString() };
    const show = () => {
      if (reviewer && !report.review) {
        const { context, answers, conditions } = report.rounds.at(-1);
        return { id, revision:report.revision, photos:report.photos, context, answers, conditions, blind:true };
      }
      return { ...report, own:!reviewer };
    };
    if (action === "get") return show();
    requireThat(input.revision === (row?.revision ?? 0), "This report changed. Reopen it from history.",409);
    if (action === "delete" && own) {
      db.prepare("DELETE FROM reports WHERE id=? AND owner=?").run(id,owner);
      return { removed:true };
    }
    if (action === "review" && reviewer && !report.review) {
      const { method, labels, note } = input;
      requireThat(["photo","field","lab","unresolved","more"].includes(method) &&
        Array.isArray(labels) && labels.length <= causes.length && labels.every(k=>causes.includes(k)) &&
        typeof note === "string" && note.trim() && note.length <= 600, "Record an independent assessment first.");
      report.review = { method, causes:[...new Set(labels)], note:note.trim(), at:new Date().toISOString() };
      report.reviewer = owner;
    } else if (action === "permissions" && own) {
      report.shared = input.shared === true;
      report.research = input.research === true;
    } else if (action === "analyse" && !reviewer) {
      requireThat(!report.review || report.review.method === "more", "This report has been reviewed. Start a new case.");
      requireThat(input.process === true && input.gemini === true, "Both permissions are required.",403);
      requireThat(process.env.GEMINI_API_KEY,"Set GEMINI_API_KEY in the web server environment.",503);
      requireThat(!active.has(owner), "A check is already running.",409);
      const minute = Math.floor(Date.now()/60000);
      const limit = db.prepare(`INSERT INTO limits VALUES(?,?,1) ON CONFLICT(owner) DO UPDATE SET
        calls=CASE WHEN minute=excluded.minute THEN calls+1 ELSE 1 END, minute=excluded.minute RETURNING calls`).get(owner,minute);
      requireThat(limit.calls<=6,"Too many checks. Wait a minute.",429);
      active.add(owner);
      try {
        const context = values(input.context,fields,v=>typeof v==="string" && v.length<=350);
        const replies = values(input.answers,questions,v=>answers.includes(v));
        const previous = report.rounds.at(-1);
        requireThat(Object.keys(replies).every(q=>previous?.result.questions.includes(q)));
        const allAnswers = { ...previous?.answers, ...replies };
        requireThat(Array.isArray(input.photos) && input.photos.length+report.photos.length<=6 && report.rounds.length<10);
        for (const raw of input.photos) {
          const next = await photo(raw);
          requireThat(!report.photos.some(p=>p.hash===next.hash), "Remove duplicate photographs.");
          report.photos.push(next);
        }
        requireThat(report.photos.length, "Add a photograph first.");
        let location = null;
        if (input.location) {
          const { latitude, longitude } = input.location;
          requireThat(input.weather === true && Number.isFinite(latitude) && Number.isFinite(longitude) &&
            Math.abs(latitude)<=90 && Math.abs(longitude)<=180);
          location = { latitude:latitude.toFixed(1), longitude:longitude.toFixed(1) };
        }
        const evidence = { context, answers:allAnswers, hashes:report.photos.map(p=>p.hash) };
        requireThat(!previous || JSON.stringify(evidence)!==previous.signature || !!location!==previous.weatherConsent,
          "Add a new photo, answer or field detail before checking again.");
        const conditions = await weather(location);
        const outcome = await assess({ photos:report.photos, context, answers:allAnswers, conditions });
        report.rounds.push({ ...outcome, context, answers:allAnswers, conditions, weatherConsent:!!location,
          count:report.photos.length, at:new Date().toISOString(), signature:JSON.stringify(evidence),
          consent:{process:true,gemini:true}, previousReview:report.review });
        delete report.review;
        delete report.reviewer;
      } finally { active.delete(owner); }
    } else throw new Problem("Action unavailable.",403);

    report.revision = input.revision+1;
    const params = [report.revision,new Date().toISOString(),+report.shared,+report.research,+!!report.review,JSON.stringify(report)];
    // Optimistic lock prevents a delayed inference from restoring a withdrawn case.
    const saved = row ? db.prepare("UPDATE reports SET revision=?, changed=?, shared=?, research=?, reviewed=?, body=? WHERE id=? AND revision=?").run(...params,id,input.revision)
      : db.prepare("INSERT OR IGNORE INTO reports VALUES(?,?,?,?,?,?,?,?)").run(id,owner,...params);
    requireThat(saved.changes===1,"Report changed. Refresh the list.",409);
    return show();
  } finally { db.close(); }
}
