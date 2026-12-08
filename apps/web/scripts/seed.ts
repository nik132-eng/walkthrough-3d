// Local and CI setup: admin user from env, optional house.   ADMIN_USERNAME=... ADMIN_PASSWORD=... [HOUSE_SLUG=... HOUSE_NAME=...] npm run seed
import { PrismaPg } from "@prisma/adapter-pg";
import { hash } from "@node-rs/argon2";
import { PrismaClient } from "../src/generated/prisma/client";

const db = new PrismaClient({ adapter: new PrismaPg({ connectionString: process.env.DATABASE_URL }) });
// trimmed: a pasted trailing space or line break in an env var must not make the login impossible
const u = process.env.ADMIN_USERNAME?.trim(), p = process.env.ADMIN_PASSWORD?.trim();
if (!u || !p || p.length < 10) throw new Error("Set ADMIN_USERNAME and ADMIN_PASSWORD (10+ characters)");
const passwordHash = await hash(p, { algorithm: 2, memoryCost: 19456, timeCost: 2, parallelism: 1 });
await db.user.upsert({ where: { username: u.toLowerCase() }, create: { username: u.toLowerCase(), passwordHash, role: "ADMIN" }, update: { passwordHash, role: "ADMIN" } });
if (process.env.HOUSE_SLUG) {
  const slug = process.env.HOUSE_SLUG;
  await db.house.upsert({ where: { slug }, create: { slug, name: process.env.HOUSE_NAME ?? slug }, update: {} });
}
await db.$disconnect();
console.log("seeded");
