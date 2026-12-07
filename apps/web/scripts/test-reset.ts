// Empties every table of the TEST database before a Playwright run. Refuses any database not named *_test.
import { PrismaPg } from "@prisma/adapter-pg";
import { PrismaClient } from "../src/generated/prisma/client";

const url = process.env.DATABASE_URL ?? "";
if (!/\/[A-Za-z0-9_]*_test(\?|$)/.test(url)) throw new Error("test-reset only runs on a database whose name ends in _test");
const db = new PrismaClient({ adapter: new PrismaPg({ connectionString: url }) });
await db.$executeRawUnsafe('TRUNCATE "BuildJob","Trace","Layout","AuditLog","LoginAttempt","Session","HouseAccess","HouseVersion","House","User" RESTART IDENTITY CASCADE');
await db.$disconnect();
console.log("test database emptied");
