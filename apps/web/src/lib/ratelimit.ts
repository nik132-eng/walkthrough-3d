import { db } from "./db";

const MAX = 5;
const WINDOW_MS = 15 * 60 * 1000;
export const attemptKey = (username: string, ip: string) => `${username.toLowerCase()}|${ip}`;

export async function tooMany(key: string) {
  return (await db.loginAttempt.count({ where: { key, at: { gt: new Date(Date.now() - WINDOW_MS) } } })) >= MAX;
}
export const recordFailure = (key: string) => db.loginAttempt.create({ data: { key } });
export const clearFailures = (key: string) => db.loginAttempt.deleteMany({ where: { key } });
