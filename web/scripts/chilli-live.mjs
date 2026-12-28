// Run manually with an approved, non-identifying JPEG. Never part of CI.
import { readFile } from "node:fs/promises";
import sharp from "sharp";
import { assess } from "../app/chilli/inference.mjs";

if (process.argv[2] !== "--send-to-gemini" || !process.argv[3] || !process.env.GEMINI_API_KEY)
  throw Error("Provide GEMINI_API_KEY and --send-to-gemini path-to-approved-photo.jpg");
const jpg = await sharp(await readFile(process.argv[3]),{limitInputPixels:16000000})
  .rotate().resize(1280,1280,{fit:"inside",withoutEnlargement:true}).jpeg().toBuffer();
const response = await assess({ photos:[{view:"leaf",data:jpg.toString("base64")}],context:{},answers:{},conditions:null });
console.log(JSON.stringify(response,null,2));
