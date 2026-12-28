import { Problem } from "../inference.mjs";
import { run } from "../store.mjs";

export const runtime = "nodejs";
const reply = (data, status=200) => Response.json(data, { status, headers: { "Cache-Control":"private, no-store" } });

export async function POST(request) {
  const api = process.env.LOCAL_API_URL;
  if (!api || !process.env.CHILLI_DB) return reply({error:"Chilli check is available in the local pilot only."},503);
  if (request.headers.get("content-type") !== "application/json" ||
      !request.headers.has("x-csrf-token") || !request.headers.has("cookie")) return reply({error:"Sign in again."},403);
  try {
    const response = await fetch(new URL("/api/v1/me",api), {
      headers:{ cookie:request.headers.get("cookie") }, redirect:"error", cache:"no-store", signal:AbortSignal.timeout(10000)
    });
    if (!response.ok) return reply({error:"Session unavailable. Sign in again."},response.status);
    const me = await response.json();
    if (!me.username || !me.csrf_token || me.csrf_token !== request.headers.get("x-csrf-token")) return reply({error:"Session expired."},403);
    const limit = 9500000;
    const reader = request.body?.getReader();
    if (!reader || Number(request.headers.get("content-length")) > limit) throw new Problem("Select fewer photos.",413);
    const chunks = [];
    let size = 0;
    while (true) {
      const {done,value} = await reader.read();
      if (done) break;
      size += value.length;
      if (size>limit) { await reader.cancel(); throw new Problem("Select fewer photos.",413); }
      chunks.push(value);
    }
    let input;
    try { input = JSON.parse(Buffer.concat(chunks).toString()); }
    catch { throw new Problem("Invalid request."); }
    if (!input?.action) throw new Problem("Missing action.");
    return reply(await run(me,input));
  } catch (error) {
    if (error instanceof Problem) return reply({error:error.message},error.status);
    return reply({error:"Unable to complete the check. Check your connection and server settings."},503);
  }
}
