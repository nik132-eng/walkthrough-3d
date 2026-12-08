-- Auto-trace jobs (kind TRACE) share the BuildJob queue. Additive only: existing rows become kind BUILD (the default),
-- report stays NULL; no existing column or value changes.

-- CreateEnum
CREATE TYPE "JobKind" AS ENUM ('BUILD', 'TRACE');

-- AlterTable
ALTER TABLE "BuildJob" ADD COLUMN     "kind" "JobKind" NOT NULL DEFAULT 'BUILD',
ADD COLUMN     "report" JSONB;
